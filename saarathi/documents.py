"""Reads a customer's document on this computer and says exactly where each figure was found: page, line and the words.
PDF, Word, Excel, CSV, JSON, text, photos and scans. No AI model and nothing leaves this computer. Photos and scans need Tesseract.
Only the figures listed in FACTS are kept, with their line; ID, phone and account numbers in that line are hidden first."""
from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from datetime import date

from ingestion.okf_pipeline import ingest_bytes

PHOTOS = (".png", ".jpg", ".jpeg", ".tif", ".tiff")
KINDS = (".pdf", ".csv", ".json", ".xlsx", ".docx", ".txt") + PHOTOS
MAX_PAGES, MAX_SCANS = 40, 12


class Unreadable(ValueError):
    """The text is shown to the person."""


# ---------------------------------------------------------------- what a document is
TYPES = {  # key: (name, words that give it away)
    "salary_slip": ("Salary slip", r"(?:salary|pay) ?slip|net (?:pay|salary)|employee (?:id|code|name)|provident fund"),
    "bank_statement": ("Bank statement", r"(?:bank|account) statement|statement of account|closing balance|opening balance|avg_monthly_balance|average (?:monthly )?balance|\bneft\b"),
    "credit_report": ("Credit report", r"credit (?:information )?report|cibil|credit score|bureau"),
    "valuation": ("Valuation report", r"valuation report|(?:registered|approved|panel) valuer|market value|distress(?:ed)? (?:sale )?value"),
    "encumbrance": ("Encumbrance certificate", r"encumbrance"),
    "title_report": ("Legal search report", r"(?:legal|title) search|title (?:report|investigation|opinion)|legal opinion"),
    "sale_agreement": ("Sale agreement", r"(?:agreement (?:for|of|to) (?:sale|sell))|sale (?:deed|consideration)"),
    "tax_return": ("Income tax return", r"income.tax return|\bitr\b|assessment year|assessee"),
    "gst_return": ("GST return", r"\bgstr?\b.{0,12}return|gstr-?\d|aggregate turnover"),
    "accounts": ("Business accounts", r"profit (?:and|&) loss|balance sheet|annual turnover|yearly sales"),
    "rc": ("Registration certificate", r"certificate of registration|chassis (?:no|number)|registration certificate"),
    "invoice": ("Vehicle quotation or invoice", r"(?:proforma|tax) invoice|quotation|ex.?showroom|on.?road price"),
    "loan_statement": ("Loan statement", r"loan (?:account )?statement|principal outstanding|emis? paid|foreclosure (?:letter|statement)"),
    "estimate": ("Cost estimate", r"estimate(?:d cost)?\b.{0,30}(?:work|construction|repair|renovation)|cost estimate|bill of quantities"),
    "plan": ("Approved building plan", r"(?:approved|sanctioned) (?:building )?plan|building permit|plan approval"),
    "address_proof": ("Address proof", r"electricity bill|water bill|gas bill|telephone bill|utility bill|bill date"),
    "identity": ("Identity paper", r"permanent account number|aadhaar|passport|driving licen[cs]e|election commission|date of birth"),
}


def kind_of(text: str, name: str = "") -> str:
    head, best, top = text[:400].lower(), "other", 0.0
    text = text.lower()
    for key, (_, rx) in TYPES.items():
        score = len(set(m.group(0) for m in re.finditer(rx, text))) + 2 * bool(re.search(rx, head)) + bool(re.search(rx, name.lower().replace("_", " ")))
        if score > top:
            best, top = key, score
    return best


# ---------------------------------------------------------------- the lines of a document
@dataclass
class Line:
    text: str
    page: int
    no: int
    sure: float = 1.0  # below 1 when it was read from a photo


def _printed(texts: list[str], page: int, before: int = 0) -> list[Line]:
    """Only lines with something on them count, which is how a person counts them on paper."""
    return [Line(t, page, before + i) for i, t in enumerate((t for t in texts if t.strip()), 1)]


def tesseract() -> str | None:
    return shutil.which("tesseract") or next((p for p in ("/opt/homebrew/bin/tesseract", "/usr/local/bin/tesseract") if os.path.exists(p)), None)


def _photo(img, page: int) -> list[Line]:
    """Reads one picture. Each line carries how sure the reader was of its weakest word that matters."""
    from PIL import ImageOps
    tool = tesseract()
    if not tool:
        raise Unreadable("This is a photo or a scan. Reading those needs Tesseract, which is not on this computer. Type the figures in.")
    img = ImageOps.autocontrast(ImageOps.exif_transpose(img).convert("L"))
    if max(img.size) < 1800:
        k = 1800 / max(img.size)
        img = img.resize((round(img.width * k), round(img.height * k)))
    elif max(img.size) > 3500:
        img.thumbnail((3500, 3500))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    try:
        run = subprocess.run([tool, "-", "-", "--psm", "6", "--dpi", "200", "tsv"], input=buf.getvalue(), capture_output=True, timeout=60, env={**os.environ, "OMP_THREAD_LIMIT": "2"})
    except subprocess.TimeoutExpired:
        raise Unreadable("This picture took too long to read. Take a closer, sharper photo, or type the figures in.") from None
    rows: dict[tuple, list] = {}
    for r in run.stdout.decode("utf-8", "replace").splitlines()[1:]:
        c = r.split("\t")
        if len(c) == 12 and c[11].strip():
            rows.setdefault((c[2], c[3], c[4]), []).append((int(c[6]), int(c[8]), float(c[10]), c[11]))
    out = []
    for words in rows.values():
        text, end, wide = "", None, max(1.0, sum(w[1] for w in words) / max(1, sum(len(w[3]) for w in words)))
        for left, width, _, word in words:  # a wide gap is a new column
            text += ("" if end is None else "   " if left - end > 3 * wide else " ") + word
            end = left + width
        out.append(Line(text, page, len(out) + 1, round(min(w[2] for w in words) / 100, 2)))
    return out


def lines_of(filename: str, data: bytes) -> list[Line]:
    """Every line with its page. Raises Unreadable, never anything else."""
    name = filename.lower()
    try:
        if name.endswith(PHOTOS):
            from PIL import Image
            Image.MAX_IMAGE_PIXELS = 80_000_000
            return _photo(Image.open(io.BytesIO(data)), 1)
        if name.endswith(".pdf"):
            return _pdf(data)
        if name.endswith(".docx"):
            import docx
            from docx.table import Table
            out: list[Line] = []
            for block in docx.Document(io.BytesIO(data)).iter_inner_content():
                texts = ["   ".join(dict.fromkeys(c.text.replace("\n", " ") for c in r.cells)) for r in block.rows] if isinstance(block, Table) else block.text.split("\n")
                out += _printed(texts, 1, len(out))
            return out
        return _printed(data.decode("utf-8-sig", "replace").splitlines(), 1)
    except Unreadable:
        raise
    except Exception as e:  # noqa: BLE001  a damaged file can fail in any way inside these libraries
        raise Unreadable("This file could not be opened. Ask for it again, or type the figures in.") from e


def _pdf(data: bytes) -> list[Line]:
    from pypdf import PdfReader
    rd = PdfReader(io.BytesIO(data))
    if rd.is_encrypted and not rd.decrypt(""):
        raise Unreadable("This PDF has a password. Ask the customer for a copy without one.")
    if len(rd.pages) > MAX_PAGES:
        raise Unreadable(f"This file has {len(rd.pages)} pages. Send the pages that matter, up to {MAX_PAGES}.")
    out, scans = [], []
    for n, page in enumerate(rd.pages, 1):
        text = page.extract_text(extraction_mode="layout") or ""
        if len(re.sub(r"\s", "", text)) < 20:
            text = page.extract_text() or ""
        if len(re.sub(r"\s", "", text)) < 20:
            scans.append(n)
        else:
            out += _printed(text.splitlines(), n)
    if len(scans) > MAX_SCANS:
        raise Unreadable(f"This scan has {len(scans)} pages. Send the pages that matter, up to {MAX_SCANS}.")
    if scans:
        import pypdfium2
        doc = pypdfium2.PdfDocument(data)
        try:
            for n in scans:
                out += _photo(doc[n - 1].render(scale=200 / 72).to_pil(), n)
        finally:
            doc.close()
    return sorted(out, key=lambda x: (x.page, x.no))


# ---------------------------------------------------------------- the figures
_GAP = r"(?:^|\s{2,}|[|\t]\s*)"
_UNIT = r"(?:\s*\(?\s*(?:in )?(?:rs\.?|inr|₹|rupees|per month|p\.?m\.?|monthly|years?|a|b)\s*\)?)*"
_MONEY = re.compile(r"(?:rs\.?|inr|₹)?\s*(\d{1,3}(?:,\d{2,3})+|\d+)(\.\d{1,2})?(?:\s*(lakhs?|lacs?|crores?|cr)\b)?(?:\s*/-)?(?![\d,]*\d|\s*%|[-/]\d|\.\d)", re.I)
_MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
_DATE = re.compile(r"\b(?:(\d{4})-(\d{2})-(\d{2})|(\d{1,2})[-/. ](\d{1,2}|[A-Za-z]{3,9})[-/. ,]+(\d{4}))\b")

FACTS = {  # key: (label, kind, low, high, the ways it is written, documents it may come from; empty means any)
    "applicant_name": ("Name", "name", 0, 0, r"(?:(?:customer|applicant|borrower|employee|account holder|a/c holder|assessee|owner|purchaser|buyer|consumer)(?:'s)?(?: full)? name|account holder|name(?: of (?:the )?(?:customer|applicant|borrower|employee|account holder|owner|assessee|purchaser|buyer|consumer))?|purchaser|owner)", ()),
    "monthly_income": ("Monthly income", "money", 1000, 10_000_000, r"(?:net (?:monthly )?(?:pay(?:able)?|salary|income)(?: for the month)?|(?:net )?take[- ]home(?: pay| salary)?|monthly (?:net )?(?:income|salary|profit)|average monthly profit)", ()),
    "existing_emi": ("EMIs paid now", "money", 0, 5_000_000, r"(?:total (?:monthly )?emis?|existing emis?|current emis?|total monthly obligations?|monthly obligations?)", ()),
    "cibil_score": ("Credit score", "score", 300, 900, r"(?:(?:your )?cibil(?: transunion)?(?: credit)? score|(?:your )?credit score|bureau score|cibil)", ()),
    "asset_value": ("Value", "money", 50_000, 1_000_000_000, r"(?:(?:present |fair |current )?market value|(?:property|vehicle|asset|agreement) value|(?:total )?sale consideration|on[- ]?road price|total invoice value|assessed value)", ()),
    "work_cost": ("Cost of the work", "money", 10_000, 100_000_000, r"(?:total estimated cost|estimated cost(?: of (?:the )?(?:work|construction))?|total cost of (?:the )?(?:work|construction))", ()),
    "old_balance": ("Loan balance now", "money", 0, 200_000_000, r"(?:principal outstanding|outstanding (?:principal|balance)|loan balance|balance outstanding)", ()),
    "months_paid": ("Months repaid so far", "count", 0, 360, r"(?:(?:no\.? of |number of )?(?:emis?|instal?ments?) paid)", ()),
    "yearly_sales": ("Yearly sales", "money", 100_000, 1_000_000_000, r"(?:(?:annual|aggregate|total|gross) turnover|turnover(?: for the year)?|yearly sales|revenue from operations|gross receipts)", ()),
    "birth": ("Date of birth", "date", 0, 0, r"(?:date of birth|d\.?o\.?b\.?|birth date)", ()),
    "vehicle_year": ("Year made", "year", 1995, 2100, r"(?:year of (?:manufacture|mfg)|(?:manufacturing|mfg\.?|model) year|(?:month (?:and|&) year|date) of (?:manufacture|mfg))", ()),
    "business_since": ("In business since", "date", 0, 0, r"(?:date of (?:incorporation|commencement(?: of business)?)|(?:in )?business since|established(?: in| on)?)", ()),
    "bill_date": ("Date on the paper", "date", 0, 0, r"(?:bill date|date of (?:the )?bill|issue date|date of issue)", ("address_proof",)),
    "avg_monthly_balance": ("Average bank balance", "money", 0, 1_000_000_000, r"(?:average (?:monthly )?balance|avg\.? (?:monthly )?balance)", ()),
    "monthly_credits": ("Money coming in each month", "money", 0, 1_000_000_000, r"(?:average monthly credits?|monthly credits?)", ()),
    "emi_bounces_6m": ("Failed EMIs in six months", "count", 0, 100, r"(?:emi bounces(?: 6m| in (?:six|6) months)?|(?:cheque|emi|ecs|nach) (?:returns?|bounces?))", ()),
    "kyc_status": ("KYC", "word", 0, 0, r"(?:kyc status)", ()),
    "covers_years": ("Years covered", "span", 0, 100, r"(?:period (?:of search|covered)|search period|encumbrance period|period|(?:years|title) (?:covered|traced)(?: for)?|for the period(?: from)?)", ("encumbrance", "title_report")),
}
_RX = {k: re.compile(rf"{_GAP}({v[4]}){_UNIT}\s*(?:[:=|\-–]+\s*|\s+|$)", re.I) for k, v in FACTS.items()}
_SHEET = {"net_monthly_income": "monthly_income", "net_salary": "monthly_income", "net_pay": "monthly_income", "monthly_salary": "monthly_income", "total_emi": "existing_emi", "property_value": "asset_value", "vehicle_value": "asset_value", "market_value": "asset_value",
          "annual_turnover": "yearly_sales", "turnover": "yearly_sales", "outstanding_principal": "old_balance", "principal_outstanding": "old_balance", "emis_paid": "months_paid", "date_of_birth": "birth", "dob": "birth", "account_holder": "applicant_name", "employee_name": "applicant_name"}


def read_date(text: str) -> date | None:
    m = _DATE.search(text)
    if not m:
        return None
    try:
        if m.group(1):
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        month = m.group(5)
        return date(int(m.group(6)), int(month) if month.isdigit() else _MONTHS[month[:3].lower()], int(m.group(4)))  # day first, as in India
    except (KeyError, ValueError):
        return None


def money(text: str) -> int | None:
    m = _MONEY.match(text.strip())
    if not m:
        return None
    n = float(m.group(1).replace(",", "") + (m.group(2) or ""))
    unit = (m.group(3) or "").lower()
    return round(n * (100_000 if unit.startswith("la") else 10_000_000 if unit.startswith("cr") else 1))


def _value(kind: str, text: str, low: float, high: float):
    text = text.strip()
    if kind == "name":
        t = re.split(r"\s{2,}|[|\t,;]|\bS/O\b|\bD/O\b|\bW/O\b", re.sub(r"^(?:mr|mrs|ms|shri|smt|sri|dr|m/s)\.?\s+", "", text, flags=re.I), flags=re.I)[0].strip(" .:-")
        return " ".join(t.split()).title() if re.fullmatch(r"[^\W\d_][^\W\d_ .'&-]*(?:[ .'&-]+[^\W\d_]+)*\.?", t) and 3 <= len(t) <= 60 else None
    if kind == "word":
        return text[:20] if re.fullmatch(r"[A-Za-z ]{2,20}", text) else None
    if kind == "date":
        d = read_date(text[:24])
        return d.isoformat() if d and date(1920, 1, 1) <= d <= date.today() else None
    if kind == "year":
        m = re.match(r"(?:\d{1,2}[-/ ]|[A-Za-z]{3,9}[-/ ,]+)?(?:\d{1,2}[-/ ])?((?:19|20)\d{2})\b", text)
        return int(m.group(1)) if m and low <= int(m.group(1)) <= date.today().year + 1 else None
    if kind == "span":
        days = [read_date(m.group(0)) for m in _DATE.finditer(text)]
        if len(days) >= 2 and days[0] and days[1] and days[1] > days[0]:
            return int((days[1] - days[0]).days / 365.25 + 0.02)  # full years only; a day short of a year still counts
        m = re.match(r"(?:the )?(?:last |past )?(\d{1,2}) years?\b", text, re.I) or re.match(r"((?:19|20)\d{2})\s*(?:to|-|–)\s*((?:19|20)\d{2})\b", text)
        return None if not m else int(m.group(1)) if m.lastindex == 1 else int(m.group(2)) - int(m.group(1))
    if kind in ("score", "count"):
        m = re.match(r"(\d{1,3})(?![\d,.%-]*\d|\s*%)", text) or (kind == "count" and re.match(r"(nil|none|no)\b", text, re.I))
        n = None if not m else int(m.group(1)) if m.group(1).isdigit() else 0
    else:
        n = money(text)
    return n if n is not None and low <= n <= high else None


_HIDE = [(re.compile(r"\b[A-Z]{5}\s?\d{4}\s?[A-Z]\b", re.I), "[PAN hidden]"), (re.compile(r"[\w.+-]+@[\w.-]+\.\w+"), "[email hidden]"), (re.compile(r"(?<![\d,.])\+?\d(?:[ \-]?\d){8,}(?!\d|,\d)"), "[number hidden]"), (re.compile(r"\b[xX*]{3,}[ \-]?\d{3,}\b"), "[number hidden]")]


def hide(text: str) -> str:
    dates: list[str] = []

    def keep(m):
        dates.append(m.group(0))
        return f"\x00{chr(97 + len(dates) - 1)}\x00"
    text = _DATE.sub(keep, " ".join(text.split())) if len(_DATE.findall(text)) < 26 else " ".join(text.split())
    for rx, to in _HIDE:
        text = rx.sub(to, text)
    return re.sub("\x00([a-z])\x00", lambda m: dates[ord(m.group(1)) - 97], text)[:160]


def _found(key: str, value, line: Line, note: str = "") -> dict:
    """`words` is what the document says. `note` is ours: how a figure was worked out from several lines."""
    return {"key": key, "value": value, "page": line.page, "line": line.no, "words": hide(line.text), "note": note, "sure": line.sure}


def _facts(lines: list[Line], kind: str) -> list[dict]:
    out: dict[str, dict] = {}
    for i, ln in enumerate(lines):
        for key, (_, what, low, high, _, only) in FACTS.items():
            if key in out and out[key]["sure"] >= ln.sure or only and kind not in only:
                continue
            for m in _RX[key].finditer(ln.text):
                v = _value(what, ln.text[m.end():], low, high)
                if key == "applicant_name" and kind == "sale_agreement" and m.group(1).lower().startswith(("owner", "name of the owner")):
                    continue  # that is the seller
                if key == "applicant_name" and v and re.search(r"\b(?:bank|branch|limited|ltd|number|address|date)\b", v, re.I) and kind not in ("gst_return", "accounts", "tax_return"):
                    v = None
                if v is None:  # the value may be below its heading, as in a table
                    v2 = _below(ln, m, lines[i + 1:i + 4], what, low, high)
                    if v2:
                        out[key] = v2 | {"key": key}
                        break
                    continue
                out[key] = _found(key, v, ln)
                break
    return list(out.values())


def _below(ln: Line, m: re.Match, after: list[Line], what: str, low: float, high: float) -> dict | None:
    nxt = next((x for x in after if x.text.strip()), None)
    if not nxt or nxt.page != ln.page or re.search(r"[:=]", ln.text) or what == "name":
        return None
    here = re.split(r"\s{2,}|[|\t]", ln.text[m.end():].strip())[0]
    if here and re.search(r"\d", here):
        return None
    a, b = m.start(1), m.end(1)
    for cell in re.finditer(r"[^\s|]+(?: [^\s|]+)*", nxt.text):  # the cell must sit under this heading, and nowhere else
        if cell.start() < b + 2 and cell.end() > a - 2:
            v = _value(what, cell.group(0), low, high)
            if v is not None:
                return {"value": v, "page": nxt.page, "line": nxt.no, "words": hide(f"{m.group(1)}: {cell.group(0)}"), "sure": min(ln.sure, nxt.sure)}
    return None


_ROW = re.compile(r"^\s*(\d{1,2}[-/ .](?:\d{1,2}|[A-Za-z]{3,9})[-/ .]\d{2,4}|\d{4}-\d{2}-\d{2})\s+(.*)$")


def _statement(lines: list[Line]) -> list[dict]:
    """A bank statement often has no summary, so the salary, the EMIs and the failed payments come from its rows."""
    pay, emis, failed, months = {}, {}, [], set()
    for ln in lines:
        m = _ROW.match(ln.text)
        if not m:
            continue
        day = read_date(m.group(1) if re.search(r"\d{4}", m.group(1)) else re.sub(r"(\d{2})$", r"20\1", m.group(1)))
        amounts = [money(x.group(0)) for x in re.finditer(r"(?<![\w/.-])\d{1,3}(?:,\d{2,3})+(?:\.\d{2})?(?![\w/-])|(?<![\w/.-])\d+\.\d{2}(?![\w/-])", m.group(2))]
        if not day or not amounts:
            continue
        month, what = day.strftime("%Y-%m"), m.group(2).lower()
        months.add(month)
        if re.search(r"\b(?:return(?:ed)?|bounced?|insufficient|rtn|dishonou?red)\b", what):
            failed.append(ln)
        elif re.search(r"\bsalary\b|\bsal\b", what) and not re.search(r"advance|\bto\b", what):
            pay.setdefault(month, []).append((amounts[0], ln))
        elif re.search(r"\bemi\b", what) and not re.search(r"refund|revers", what):
            emis.setdefault(month, []).append((amounts[0], ln))
    out = []
    if pay:
        each, first = [sum(a for a, _ in v) for v in pay.values()], next(iter(pay.values()))[0][1]
        out.append(_found("monthly_income", round(sum(each) / len(each)), first, f"The average salary paid in over {len(each)} months. This is the first line." if len(each) > 1 else ""))
    if emis:
        each, first = [sum(a for a, _ in v) for v in emis.values()], next(iter(emis.values()))[0][1]
        out.append(_found("existing_emi", max(each), first, "The highest total of EMIs in any month. This is the first EMI line."))
    if len(months) >= 3:
        out.append(_found("emi_bounces_6m", len(failed), failed[0], "This is the first of them." if len(failed) > 1 else "") if failed
                   else {"key": "emi_bounces_6m", "value": 0, "page": None, "line": None, "words": "", "note": f"No failed payment in {len(months)} months of entries.", "sure": 1.0})
    return out


def _sheet(filename: str, data: bytes) -> tuple[str, list[dict]]:
    """Excel, CSV and JSON, with Decision Command's own reader: it gives the sheet and cell."""
    doc, out = ingest_bytes(filename, data), {}
    for e in doc["entities"]:
        key = _SHEET.get(e["key"], e["key"])
        if key not in FACTS or key in out:
            continue
        _, kind, low, high, _, only = FACTS[key]
        v, p = _value(kind, str(e["raw"] if kind != "money" else e["value"]).removesuffix(".0"), low, high), e["provenance"]
        if v is None and kind == "money" and isinstance(e["value"], (int, float)) and not isinstance(e["value"], bool) and low <= e["value"] <= high:
            v = round(e["value"])
        if v is not None:
            where = ", ".join(filter(None, [f"sheet {p['sheet']}" if p.get("sheet") and filename.lower().endswith(".xlsx") else "", f"cell {p['cell']}" if p.get("cell") else ""]))
            out[key] = {"key": key, "value": v, "page": p.get("page"), "line": p.get("row") or p.get("line"), "where": where, "words": hide(f"{e['key'].replace('_', ' ')}: {e['raw']}"), "sure": 1.0}
    text = "\n".join(c["text"] for c in doc["chunks"]) + "\n" + "\n".join(e["key"].replace("_", " ") for e in doc["entities"])
    return text, list(out.values())


def read(filename: str, data: bytes) -> dict:
    """{kind, label, photo, found: [{key, value, page, line, words, sure}]}"""
    low = filename.lower()
    if not low.endswith(KINDS):
        raise Unreadable("Saarathi can read PDF, Word, Excel, CSV, JSON and text files, and photos in PNG, JPG or TIFF.")
    if low.endswith((".xlsx", ".csv", ".json")):
        text, found = _sheet(filename, data)
        kind = kind_of(text, filename)
    else:
        lines = lines_of(filename, data)
        kind = kind_of("\n".join(x.text for x in lines), filename)
        found = _facts(lines, kind)
        if kind == "bank_statement":
            have = {f["key"] for f in found}
            found += [f for f in _statement(lines) if f["key"] not in have]
    return {"kind": kind, "label": TYPES[kind][0] if kind in TYPES else "Other paper", "photo": any(f["sure"] < 1 for f in found) or low.endswith(PHOTOS), "found": found}


# ---------------------------------------------------------------- made-up documents, to try it
def make_pdf(pages: list[list[str]]) -> bytes:
    """A small, plain PDF from lines of text. For practice documents and tests only."""
    esc = lambda t: t.encode("latin-1", "replace").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
    objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[" + b" ".join(b"%d 0 R" % (4 + 2 * i) for i in range(len(pages))) + b"]/Count %d>>" % len(pages), b"<</Type/Font/Subtype/Type1/BaseFont/Courier>>"]
    for i, rows in enumerate(pages):
        body = b"BT /F1 10 Tf 50 790 Td 15 TL\n" + b"".join(b"(" + esc(r) + b") Tj T*\n" for r in rows) + b"ET"
        objs += [b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Resources<</Font<</F1 3 0 R>>>>/Contents %d 0 R>>" % (5 + 2 * i), b"<</Length %d>>stream\n" % len(body) + body + b"\nendstream"]
    out, at = b"%PDF-1.4\n", []
    for n, o in enumerate(objs, 1):
        at.append(len(out))
        out += b"%d 0 obj" % n + o + b"endobj\n"
    x = len(out)
    return out + b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % a for a in at) + b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (len(objs) + 1, x)


def as_photo(pdf: bytes, turn: float = 0.0, blur: float = 0.0) -> bytes:
    """The first page as a photo."""
    import pypdfium2
    from PIL import ImageFilter
    img = pypdfium2.PdfDocument(pdf)[0].render(scale=2.2).to_pil().convert("L")
    if turn:
        img = img.rotate(turn, expand=True, fillcolor=255)
    if blur:
        img = img.filter(ImageFilter.GaussianBlur(blur))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=80)
    return buf.getvalue()
