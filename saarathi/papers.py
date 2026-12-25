"""The final check: do the papers describe the same vehicle, property or business as the form, and is any old loan closed?
Which papers, numbers and checks a loan needs is in loans.py."""
from __future__ import annotations

import io
import re
import time

from saarathi.loans import LOANS, Papers

_NO = r"\s*(?:number|no\.?|mark)?"
_READ = {"registration": rf"regi?st(?:ration|n)?\.?{_NO}", "chassis": rf"chassis{_NO}", "engine": rf"engine{_NO}", "serial": rf"(?:machine )?serial{_NO}",
         "survey": rf"survey{_NO}", "document": rf"(?:registered )?document{_NO}", "pan": rf"pan{_NO}"}


def wanted(session: dict) -> Papers:
    return LOANS[session["loan"]].variant({k: f["value"] for k, f in session["fields"].items()}).papers


def _form(session: dict) -> dict:
    form = {k: f["value"] for k, f in session["fields"].items()}
    if session.get("valued") and form.get("asset_value"):
        form["asset_value"] = min(form["asset_value"], session["valued"])  # the loan was approved on the accepted value
    return form


def _id(v) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(v or "").upper())[:30]


def _amount(v) -> int:
    return int(re.sub(r"\D", "", str(v or "").split(".")[0])[:12] or 0)


def _income(form: dict) -> int:
    """What the EMI check counted, so all of it needs proof."""
    return (form.get("monthly_income") or 0) + (form.get("joint_income") or 0)


def _name(v) -> str:
    return " ".join(sorted(re.sub(r"[^a-z ]", " ", str(v or "").lower()).split()))


def tidy(data: dict, session: dict) -> dict:
    need = wanted(session)
    out: dict = {p: {i: _id((data.get(p) or {}).get(i)) for i in need.ids_on(p)} for p in need.papers}
    for paper, key, _, _, check in need.extra:
        v = " ".join(str((data.get(paper) or {}).get(key) or "").split())[:80]
        out[paper][key] = (v if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v) else "") if check == "not_past" else _id(v)[:4] if check == "same_year" else (str(_amount(v)) if re.search(r"\d", v) else "") if check.endswith(("_enough", "_within", "_13")) else v
    out["old_loan"] = data.get("old_loan") if data.get("old_loan") in ("none", "closed", "open") else ""
    return out


def _extra(check: str, seen: str, form: dict, inr) -> tuple[bool, str]:
    if not seen:
        return False, "Missing"
    if check == "same_year":
        return seen == str(form.get("vehicle_year")), f"Paper: {seen}, form: {form.get('vehicle_year')}"
    if check == "not_past":
        return seen >= time.strftime("%Y-%m-%d"), f"Valid until {seen}"
    if check == "same_name":
        return _name(seen) == _name(form.get("applicant_name")), f"Paper: {seen}, form: {form.get('applicant_name')}"
    if check == "years_13":
        return _amount(seen) >= 13, f"Covers {seen} years, 13 needed"
    if check == "months_enough":
        return _amount(seen) >= form.get("months_paid", 0), f"Paper: {seen}, form: {form.get('months_paid')}"
    if check == "balance_within":  # a bigger balance than we were told means more debt on the same home
        return _amount(seen) <= form.get("old_balance", 0), f"Paper: {inr(_amount(seen))}, form: {inr(form.get('old_balance', 0))}"
    said, share = {"value_enough": (form.get("asset_value"), 1), "cost_enough": (form.get("work_cost"), 1), "income_enough": (_income(form), 1), "sales_enough": (form.get("yearly_sales"), 0.9)}[check]
    return _amount(seen) >= said * share, f"Paper: {inr(_amount(seen))}, form: {inr(said)}"


def check(data: dict | None, session: dict) -> dict:
    from saarathi.service import inr
    if not data:
        return {"passed": False, "started": False, "checks": [], "data": None}
    need, form, checks = wanted(session), _form(session), []
    for i, label in need.ids.items():
        seen = {name: (data.get(p) or {}).get(i, "") for p, name in need.papers.items() if i in need.ids_on(p)}
        blank = [p for p, v in seen.items() if not v]
        ok = not blank and len(set(seen.values())) == 1
        checks.append({"what": label, "ok": ok, "detail": f"Same on all {len(seen)} papers" if ok else f"Missing on: {', '.join(blank)}" if blank else "; ".join(f"{p}: {v}" for p, v in seen.items())})
    for paper, key, label, _, rule in need.extra:
        ok, detail = _extra(rule, (data.get(paper) or {}).get(key, ""), form, inr)
        checks.append({"what": f"{need.papers[paper]}: {label.lower()}", "ok": ok, "detail": detail})
    if need.old_loan:
        checks.append({"what": need.old_loan, "ok": data.get("old_loan") in ("none", "closed"),
                       "detail": {"none": "No earlier loan", "closed": "Closed, with the lender's NOC", "open": "Still open with another lender"}.get(data.get("old_loan"), "Not answered")})
    return {"passed": all(c["ok"] for c in checks), "started": True, "checks": checks, "data": data}


def shape(session: dict) -> dict:
    """What the final check screen asks for."""
    need = wanted(session)
    return {"papers": need.papers, "ids": {p: need.ids_on(p) for p in need.papers}, "extra": [{"paper": p, "key": k, "label": label, "type": kind} for p, k, label, kind, _ in need.extra], "old_loan": need.old_loan}


def read(filename: str, data: bytes) -> dict:
    """Finds the numbers in a PDF or text file. Photos need a text reader that is not part of this version."""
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
        m = re.search(rf"\b{rx}\s*[:\-]?\s*([A-Z0-9][A-Z0-9 /\-]{{2,24}})(?=\s*$|\s*[\n,;])", text, re.I | re.M)
        if m and re.search(r"\d", m.group(1)):
            out[key] = _id(m.group(1))
    if not out:
        raise ValueError("None of the numbers were found. The file may be a scan; type them in.")
    return out


_PRACTICE = {"registration": "TN09BX4521", "chassis": "MAT448206M7P13579", "engine": "B591803211M63847", "serial": "HAR3DXSSK02145637", "survey": "1182A", "document": "48172021", "pan": "ABCFR4521K"}


def practice(session: dict, matching: bool) -> dict:
    need, form = wanted(session), _form(session)
    out: dict = {p: {i: _PRACTICE[i] for i in need.ids_on(p)} for p in need.papers}
    if not matching:  # two characters swapped on one paper, easy to miss by eye
        key = next(i for i in ("chassis", "serial", "document", "pan") if i in need.ids)
        v = _PRACTICE[key]
        out[list(need.papers)[1]][key] = {"chassis": v[:-2] + v[-1] + v[-2], "serial": v[:-2] + v[-1] + v[-2], "document": "48172012", "pan": "ABCFR4251K"}[key]
    fill = {"same_year": form.get("vehicle_year"), "not_past": f"{time.localtime().tm_year + 1}-06-30", "same_name": form.get("applicant_name"), "value_enough": form.get("asset_value"), "sales_enough": form.get("yearly_sales"),
            "cost_enough": form.get("work_cost"), "income_enough": _income(form), "balance_within": form.get("old_balance"), "months_enough": form.get("months_paid"), "years_13": 13}
    for paper, key, _, _, rule in need.extra:
        out[paper][key] = str(fill[rule])
    out["old_loan"] = "closed" if need.old_loan else ""
    return out
