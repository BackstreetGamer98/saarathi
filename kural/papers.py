"""The final check: do the truck's papers describe the same truck, and is the old loan closed?"""
from __future__ import annotations

import io
import re
import time

PAPERS = {"rc": "RC", "invoice": "Sale invoice", "insurance": "Insurance"}
IDS = {"registration": "Registration number", "chassis": "Chassis number", "engine": "Engine number"}
_READ = {"registration": r"regi?st(?:ration|n)?\.?\s*(?:number|no\.?|mark)?", "chassis": r"chassis\s*(?:number|no\.?)?", "engine": r"engine\s*(?:number|no\.?)?"}


def _id(v) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(v or "").upper())[:30]


def tidy(data: dict) -> dict:
    out = {p: {i: _id((data.get(p) or {}).get(i)) for i in IDS} for p in PAPERS}
    out["rc"]["year"] = _id((data.get("rc") or {}).get("year"))[:4]
    till = str((data.get("insurance") or {}).get("valid_till") or "")
    out["insurance"]["valid_till"] = till if re.fullmatch(r"\d{4}-\d{2}-\d{2}", till) else ""
    out["old_loan"] = data.get("old_loan") if data.get("old_loan") in ("none", "closed", "open") else ""
    return out


def check(data: dict | None, session: dict) -> dict:
    if not data:
        return {"passed": False, "started": False, "checks": [], "data": None}
    checks = []
    for i, label in IDS.items():
        seen = {PAPERS[p]: data[p][i] for p in PAPERS}
        blank = [p for p, v in seen.items() if not v]
        ok = not blank and len(set(seen.values())) == 1
        checks.append({"what": label, "ok": ok, "detail": "Same on all three papers" if ok else f"Missing on: {', '.join(blank)}" if blank else "; ".join(f"{p}: {v}" for p, v in seen.items())})
    year = str(session["fields"]["vehicle_year"]["value"])
    checks.append({"what": "Model year", "ok": data["rc"]["year"] == year, "detail": f"RC: {data['rc']['year'] or 'missing'}, form: {year}"})
    till = data["insurance"]["valid_till"]
    checks.append({"what": "Insurance", "ok": bool(till) and till >= time.strftime("%Y-%m-%d"), "detail": f"Valid until {till}" if till else "Expiry date missing"})
    checks.append({"what": "Old loan on the vehicle", "ok": data["old_loan"] in ("none", "closed"),
                   "detail": {"none": "No earlier loan", "closed": "Closed, with the lender's NOC", "open": "Still open with another lender"}.get(data["old_loan"], "Not answered")})
    return {"passed": all(c["ok"] for c in checks), "started": True, "checks": checks, "data": data}


def read(filename: str, data: bytes) -> dict:
    """Finds the three numbers in a PDF or text file. Photos need a text reader that is not part of this version."""
    name = filename.lower()
    if name.endswith(".pdf"):
        from pypdf import PdfReader
        from pypdf.errors import PyPdfError
        try:
            text = "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(data)).pages[:5])
        except (PyPdfError, ValueError, KeyError) as e:
            raise ValueError("That PDF could not be opened.") from e
    elif name.endswith(".txt"):
        text = data.decode("utf-8", "replace")
    else:
        raise ValueError("Saarathi can read PDF and text files for now. For a photo, type the numbers in.")
    out = {}
    for key, rx in _READ.items():
        m = re.search(rf"\b{rx}\s*[:\-]?\s*([A-Z0-9][A-Z0-9 \-]{{4,24}})(?=\s*$|\s*[\n,;])", text, re.I | re.M)
        if m and re.search(r"\d", m.group(1)):
            out[key] = _id(m.group(1))
    if not out:
        raise ValueError("No registration, chassis or engine number was found. The file may be a scan; type the numbers in.")
    return out


def practice(session: dict, matching: bool) -> dict:
    ids = {"registration": "TN09BX4521", "chassis": "MAT448206M7P13579", "engine": "B591803211M63847"}
    out = {p: dict(ids) for p in PAPERS}
    if not matching:
        out["invoice"]["chassis"] = "MAT448206M7P13597"  # two digits swapped, easy to miss by eye
    out["rc"]["year"] = str(session["fields"]["vehicle_year"]["value"])
    out["insurance"]["valid_till"] = f"{time.localtime().tm_year + 1}-06-30"
    out["old_loan"] = "closed"
    return out
