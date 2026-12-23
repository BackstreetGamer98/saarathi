"""Multi-format ingestion -> Canonical Open Knowledge Format (OKF) with exact provenance pointers.

Supported: PDF, DOCX, XLSX/XLS(x), CSV, JSON, plain text, OCR payloads (JSON {"ocr_text"|"pages"} / *.ocr.txt).
Scanned images need an on-prem Tesseract (pytesseract); when absent the doc is returned with needs_ocr=True.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import time
import uuid
from typing import Any, Optional

from pydantic import BaseModel, Field

OKF_VERSION = "1.0"

ALIASES = {
    "cibil": "cibil_score", "cibil_score": "cibil_score", "credit_score": "cibil_score", "bureau_score": "cibil_score", "cibil_score_": "cibil_score",
    "foir": "foir", "foir_pct": "foir", "foir_%": "foir", "ltv": "ltv", "ltv_pct": "ltv", "ltv_%": "ltv", "loan_to_value": "ltv",
    "loan_amount": "loan_amount", "amount_requested": "loan_amount", "requested_amount": "loan_amount", "loan_amt": "loan_amount",
    "tenure_years": "tenure_years", "tenure_yrs": "tenure_years", "tenure": "tenure_years", "asset_value": "asset_value", "vehicle_value": "asset_value",
    "property_value": "property_value", "market_value": "property_value", "applicant": "applicant_name", "applicant_name": "applicant_name", "borrower_name": "applicant_name",
    "name": "applicant_name", "customer_name": "applicant_name", "vehicle_age": "vehicle_age_years", "vehicle_age_years": "vehicle_age_years", "age_of_vehicle": "vehicle_age_years",
    "borrower_id": "borrower_id", "customer_id": "borrower_id", "cust_id": "borrower_id", "property_ref": "property_ref", "survey_no": "survey_number", "survey_number": "survey_number",
    "experience_years": "experience_years", "experience": "experience_years", "dpd_24m_max": "dpd_24m_max", "max_dpd_24m": "dpd_24m_max",
    "property_type": "property_type", "pan": "pan", "chain_of_title_years": "chain_of_title_years", "ec_clean": "ec_clean",
}
_KV = re.compile(r"^\s*([A-Za-z][A-Za-z0-9 _%/().\-]{1,48}?)\s*[:=\-–]\s*(.+?)\s*$")
_NUM = re.compile(r"^[\s₹$Rs.\-+]*([0-9][0-9,]*\.?[0-9]*)\s*(%|yrs?|years?|months?|lakhs?|cr|crore)?\s*$", re.I)


def norm_key(k: str) -> str:
    s = re.sub(r"[^a-z0-9%]+", "_", k.strip().lower()).strip("_")
    return ALIASES.get(s, s.replace("%", "pct"))


def coerce(v: Any) -> Any:
    if not isinstance(v, str):
        return v
    s = v.strip()
    if s.lower() in ("true", "yes", "y", "clear", "verified"):
        return True if s.lower() in ("true", "yes", "y") else s
    if s.lower() in ("false", "no", "n"):
        return False
    m = _NUM.match(s)
    if m:
        n = float(m.group(1).replace(",", "")) if m.group(1).replace(",", "") not in ("", ".") else None
        if n is not None:
            unit = (m.group(2) or "").lower()
            if unit.startswith("lakh"):
                n *= 100000
            elif unit in ("cr", "crore"):
                n *= 10_000_000
            elif unit.startswith("month"):
                n = round(n / 12, 2)
            return int(n) if n == int(n) else n
    return s


# ----------------------------------------------------------------------------- schema
class Provenance(BaseModel):
    document_id: str
    page: Optional[int] = None
    sheet: Optional[str] = None
    cell: Optional[str] = None
    row: Optional[int] = None
    line: Optional[int] = None
    paragraph: Optional[int] = None
    json_path: Optional[str] = None
    snippet: str = ""


class Entity(BaseModel):
    key: str
    value: Any
    raw: str = ""
    confidence: float = 0.9
    provenance: Provenance


class Table(BaseModel):
    name: str
    headers: list[str]
    rows: list[list[Any]]
    provenance: Provenance


class Chunk(BaseModel):
    chunk_id: str
    text: str
    provenance: Provenance


class OKFDocument(BaseModel):
    okf_version: str = OKF_VERSION
    document_id: str
    source_type: str
    filename: str
    sha256_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    size_bytes: int
    ingested_at: float
    entities: list[Entity] = []
    tables: list[Table] = []
    chunks: list[Chunk] = []
    needs_ocr: bool = False
    warnings: list[str] = []
    validation: dict = {}


# ----------------------------------------------------------------------------- extraction helpers
def _kv_from_text(text: str, mk_prov) -> list[Entity]:
    out: list[Entity] = []
    for i, line in enumerate(text.splitlines(), 1):
        m = _KV.match(line)
        if not m:
            continue
        k, v = norm_key(m.group(1)), m.group(2)
        if len(v) > 120:
            continue
        out.append(Entity(key=k, value=coerce(v), raw=v, provenance=mk_prov(line=i, snippet=line.strip()[:160])))
    return out


def _chunk_text(text: str, mk_prov, size: int = 600) -> list[Chunk]:
    chunks, buf, start_line, n = [], "", 1, 0
    for i, line in enumerate(text.splitlines(), 1):
        if not buf:
            start_line = i
        buf += line + "\n"
        if len(buf) >= size:
            chunks.append(Chunk(chunk_id=f"c{n}", text=buf.strip(), provenance=mk_prov(line=start_line, snippet=buf[:100].strip())))
            buf, n = "", n + 1
    if buf.strip():
        chunks.append(Chunk(chunk_id=f"c{n}", text=buf.strip(), provenance=mk_prov(line=start_line, snippet=buf[:100].strip())))
    return chunks


def _col(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def _entities_from_grid(grid: list[list[Any]], doc_id: str, sheet: Optional[str], name: str):
    """Detect key/value sheets (2 cols) or header+single-row sheets. Returns (entities, table|None)."""
    grid = [[("" if c is None else c) for c in r] for r in grid if any(c not in (None, "") for c in r)]
    if not grid:
        return [], None
    ents: list[Entity] = []
    P = lambda cell, row, snip: Provenance(document_id=doc_id, sheet=sheet, cell=cell, row=row, snippet=snip)
    hdr = [str(h).strip().lower() for h in grid[0]]
    is_kv = len(grid[0]) == 2 and (hdr in (["key", "value"], ["field", "value"], ["attribute", "value"], ["parameter", "value"]) or len(grid) > 2 and all(len(r) >= 2 for r in grid) and not _numlike(grid[0][0]))
    if is_kv and hdr[0] in ("key", "field", "attribute", "parameter", "name") or (len(grid[0]) == 2 and hdr[1] == "value"):
        for ri, r in enumerate(grid[1:], 2):
            if len(r) >= 2 and str(r[0]).strip():
                ents.append(Entity(key=norm_key(str(r[0])), value=coerce(r[1]), raw=str(r[1]), provenance=P(f"B{ri}", ri, f"{r[0]}: {r[1]}")))
        return ents, Table(name=name, headers=[str(h) for h in grid[0]], rows=[list(r) for r in grid[1:]], provenance=P("A1", 1, "table"))
    if len(grid) == 2:  # header + exactly one record
        for ci, (h, v) in enumerate(zip(grid[0], grid[1])):
            if str(h).strip():
                ents.append(Entity(key=norm_key(str(h)), value=coerce(v), raw=str(v), provenance=P(f"{_col(ci)}2", 2, f"{h}: {v}")))
    tbl = Table(name=name, headers=[str(h) for h in grid[0]], rows=[list(r) for r in grid[1:]], provenance=P("A1", 1, "table"))
    return ents, tbl


def _numlike(x) -> bool:
    return isinstance(x, (int, float)) or bool(_NUM.match(str(x)))


def _flatten(obj: Any, path: str = "$"):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _flatten(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _flatten(v, f"{path}[{i}]")
    else:
        yield path, obj


# ----------------------------------------------------------------------------- main entry
def detect_type(filename: str, data: bytes) -> str:
    f = filename.lower()
    if f.endswith(".pdf") or data[:5] == b"%PDF-":
        return "pdf"
    if f.endswith(".docx"):
        return "docx"
    if f.endswith((".xlsx", ".xlsm")):
        return "xlsx"
    if f.endswith(".csv"):
        return "csv"
    if f.endswith(".json"):
        return "json"
    if f.endswith((".png", ".jpg", ".jpeg", ".tif", ".tiff")):
        return "image_ocr"
    if f.endswith(".ocr.txt"):
        return "ocr_text"
    return "text"


def ingest_bytes(filename: str, data: bytes, required_entities: list[str] | None = None) -> dict:
    sha = hashlib.sha256(data).hexdigest()
    doc_id = "OKF-" + str(uuid.uuid5(uuid.NAMESPACE_URL, sha))[:18]
    stype = detect_type(filename, data)
    P = lambda **kw: Provenance(document_id=doc_id, **kw)
    ents: list[Entity] = []
    tables: list[Table] = []
    chunks: list[Chunk] = []
    warnings: list[str] = []
    needs_ocr = False

    try:
        if stype == "csv":
            text = data.decode("utf-8-sig", errors="replace")
            grid = list(csv.reader(io.StringIO(text)))
            e, t = _entities_from_grid(grid, doc_id, None, filename)
            ents += e
            tables += [t] if t else []
            chunks += _chunk_text(text, lambda **kw: P(**kw))
        elif stype == "json":
            obj = json.loads(data.decode("utf-8-sig"))
            if isinstance(obj, dict) and ("ocr_text" in obj or "pages" in obj):
                stype = "ocr_text"
                pages = obj.get("pages") or [{"page": 1, "text": obj.get("ocr_text", "")}]
                for pg in pages:
                    pn = int(pg.get("page", 1))
                    txt = pg.get("text", "")
                    ents += _kv_from_text(txt, lambda line, snippet, pn=pn: P(page=pn, line=line, snippet=snippet))
                    chunks += _chunk_text(txt, lambda line, snippet, pn=pn: P(page=pn, line=line, snippet=snippet))
                for e in ents:
                    e.confidence = 0.75
            else:
                for path, v in _flatten(obj):
                    if v is None or isinstance(v, (dict, list)):
                        continue
                    key = norm_key(path.split(".")[-1].split("[")[0])
                    ents.append(Entity(key=key, value=coerce(v), raw=str(v), provenance=P(json_path=path, snippet=f"{path}={v}"[:160])))
                chunks.append(Chunk(chunk_id="c0", text=json.dumps(obj)[:2000], provenance=P(json_path="$", snippet="root")))
        elif stype == "xlsx":
            import openpyxl
            wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
            for ws in wb.worksheets:
                grid = [[c for c in row] for row in ws.iter_rows(values_only=True)]
                e, t = _entities_from_grid(grid, doc_id, ws.title, ws.title)
                ents += e
                tables += [t] if t else []
        elif stype == "docx":
            import docx
            d = docx.Document(io.BytesIO(data))
            for pi, p in enumerate(d.paragraphs, 1):
                if not p.text.strip():
                    continue
                m = _KV.match(p.text)
                if m and len(m.group(2)) <= 120:
                    ents.append(Entity(key=norm_key(m.group(1)), value=coerce(m.group(2)), raw=m.group(2), provenance=P(paragraph=pi, snippet=p.text[:160])))
                chunks.append(Chunk(chunk_id=f"p{pi}", text=p.text, provenance=P(paragraph=pi, snippet=p.text[:100])))
            for ti, t in enumerate(d.tables, 1):
                grid = [[c.text for c in r.cells] for r in t.rows]
                e, tb = _entities_from_grid(grid, doc_id, f"table{ti}", f"table{ti}")
                ents += e
                tables += [tb] if tb else []
        elif stype == "pdf":
            from pypdf import PdfReader
            rd = PdfReader(io.BytesIO(data))
            total = 0
            for pn, page in enumerate(rd.pages, 1):
                txt = page.extract_text() or ""
                total += len(txt.strip())
                ents += _kv_from_text(txt, lambda line, snippet, pn=pn: P(page=pn, line=line, snippet=snippet))
                chunks += _chunk_text(txt, lambda line, snippet, pn=pn: P(page=pn, line=line, snippet=snippet))
            if total == 0:
                needs_ocr = True
                warnings.append("PDF has no text layer (scanned); route through on-prem OCR and re-ingest the OCR JSON payload")
        elif stype == "image_ocr":
            try:
                import pytesseract
                from PIL import Image
                txt = pytesseract.image_to_string(Image.open(io.BytesIO(data)))
                ents += _kv_from_text(txt, lambda line, snippet: P(page=1, line=line, snippet=snippet))
                chunks += _chunk_text(txt, lambda line, snippet: P(page=1, line=line, snippet=snippet))
                for e in ents:
                    e.confidence = 0.7
            except Exception:
                needs_ocr = True
                warnings.append("Image requires on-prem OCR (pytesseract/Tesseract not installed); submit OCR text as .ocr.txt or JSON {ocr_text}")
        else:  # text / ocr_text
            text = data.decode("utf-8", errors="replace")
            ents += _kv_from_text(text, lambda line, snippet: P(page=1, line=line, snippet=snippet))
            chunks += _chunk_text(text, lambda line, snippet: P(page=1, line=line, snippet=snippet))
            if stype == "ocr_text":
                for e in ents:
                    e.confidence = 0.75
    except Exception as exc:  # malformed file must not crash the pipeline
        warnings.append(f"parse error: {type(exc).__name__}: {exc}")

    present = {e.key for e in ents}
    missing = [k for k in (required_entities or []) if k not in present]
    doc = OKFDocument(document_id=doc_id, source_type=stype, filename=filename, sha256_hash=sha, size_bytes=len(data), ingested_at=time.time(),
                      entities=ents, tables=tables, chunks=chunks, needs_ocr=needs_ocr, warnings=warnings,
                      validation={"valid": not warnings or not any(w.startswith("parse error") for w in warnings), "entity_count": len(ents), "missing_required": missing})
    return doc.model_dump()


def okf_to_attributes(docs: list[dict]) -> tuple[dict, dict, list[dict]]:
    """Merge entities of many OKF docs -> (attributes, provenance_by_key, conflicts). Higher confidence wins; ties -> later doc."""
    attrs: dict[str, Any] = {}
    prov: dict[str, dict] = {}
    conf: dict[str, float] = {}
    conflicts: list[dict] = []
    for d in docs:
        for e in d.get("entities", []):
            k, v = e["key"], e["value"]
            if k in attrs and attrs[k] != v:
                conflicts.append({"key": k, "kept": attrs[k] if conf[k] > e["confidence"] else v, "values": [attrs[k], v],
                                  "sources": [prov[k]["filename"], d["filename"]]})
            if k not in attrs or e["confidence"] >= conf[k]:
                attrs[k], conf[k] = v, e["confidence"]
                prov[k] = {**e["provenance"], "filename": d["filename"], "sha256_hash": d["sha256_hash"]}
    return attrs, prov, conflicts
