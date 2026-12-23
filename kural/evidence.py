"""What the customer's papers and the officer's visit note say, compared with the form. Uses Decision Command's own readers.
Nothing here overwrites a confirmed value: it fills empty boxes for the officer to check, and points out differences.
Files are read and then forgotten; only the figures found are kept."""
from __future__ import annotations

import hashlib
import re
import time

from brain import field_note
from ingestion.okf_pipeline import ingest_bytes
from kural import service as sv
from kural import store
from kural.extract import clean
from workflow import ledger
from workflow import state_machine as sm

KINDS = (".pdf", ".csv", ".json", ".xlsx", ".docx", ".txt")
TO_FORM = {"applicant_name": "applicant_name", "monthly_income": "monthly_income", "net_monthly_income": "monthly_income", "net_salary": "monthly_income", "monthly_salary": "monthly_income", "existing_emi": "existing_emi", "total_emi": "existing_emi",
           "asset_value": "asset_value", "property_value": "asset_value", "yearly_sales": "yearly_sales", "annual_turnover": "yearly_sales", "turnover": "yearly_sales"}
FACTS = {"cibil_score": ("Credit score", ""), "avg_monthly_balance": ("Average bank balance", "money"), "monthly_credits": ("Money coming in each month", "money"), "emi_bounces_6m": ("Failed EMIs in six months", ""), "kyc_status": ("KYC", "")}


def _plain(key: str, v) -> object | None:
    kind = FACTS[key][1]
    if key == "kyc_status":
        return str(v)[:20] if isinstance(v, str) and v.replace(" ", "").isalpha() else None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0 or key == "cibil_score" and not 300 <= v <= 900:
        return None
    return round(v) if kind == "money" else int(v)


def _differs(key: str, seen, form) -> bool:
    if isinstance(seen, str):
        return sorted(seen.lower().replace(",", " ").split()) != sorted(str(form).lower().split())
    room = {"cibil": 20, "ltv": 2, "foir": 2}.get(key)  # points; for money, a tenth either way is normal
    return abs(seen - form) > (0.1 * max(abs(form), 1) if room is None else room)


async def read_paper(user: dict, s: dict, filename: str, data: bytes) -> dict:
    if not filename.lower().endswith(KINDS):
        raise sv.Problem("Saarathi can read PDF, Excel, Word, CSV, JSON and text files. For a photo, type the figures in.", 415)
    if s["status"] == "new":
        raise sv.Problem("Ask the customer for consent first.")
    doc = ingest_bytes(filename, data)
    if doc["needs_ocr"]:
        raise sv.Problem("This is a scan, so its text can't be read. Type the figures in.", 422)
    loan, form, facts, filled = sv.loan_of(s), {}, {}, []
    for e in doc["entities"]:
        key = e["key"]
        if key in FACTS and _plain(key, e["value"]) is not None:
            facts[key] = _plain(key, e["value"])
        target = TO_FORM.get(key)
        if target and target in loan.fields:
            try:
                form[target] = clean(target, e["value"], loan)
            except ValueError:
                continue
    if not form and not facts:
        raise sv.Problem("Nothing useful was found in this file.", 422)
    for key, v in form.items():
        if key in sv.wanted(s) and key not in s["fields"]:
            s["fields"][key] = {"value": v, "state": "amber", "source": "paper"}
            filled.append(loan.label_of(key))
    sha = hashlib.sha256(data).hexdigest()
    s["papers_read"] = [p for p in s.get("papers_read", []) if p["sha"] != sha] + [{"name": filename[:80], "sha": sha, "form": form, "facts": facts, "at": time.time()}]
    sv._move_on(s)
    store.save(s)
    ledger.append(s["id"], "CUSTOMER_PAPER_READ", {"sha256": sha, "found": sorted([*form, *facts]), "filled": filled}, actor=user["id"])
    return {"filled": filled}


def practice_paper(s: dict, good: bool) -> tuple[str, bytes]:
    """A made-up bank statement that agrees with the form, or one that shows a third less income."""
    v = sv.values(s)
    income = int(v.get("monthly_income") or 90_000)
    seen = income if good else income * 2 // 3
    rows = {"customer_name": v.get("applicant_name", "Practice Customer"), "monthly_income": seen, "avg_monthly_balance": seen // 3, "monthly_credits": seen + seen // 20, "emi_bounces_6m": 0 if good else 2, "cibil_score": (s.get("bureau") or {}).get("score", 760)}
    return "practice bank statement.csv", ("key,value\n" + "\n".join(f"{k},{x}" for k, x in rows.items())).encode()


def compare(s: dict) -> dict:
    """What the papers say next to the form, for the officer and the manager."""
    loan, v, out, facts = sv.loan_of(s), sv.values(s), [], {}
    for p in s.get("papers_read", []):
        for key, seen in p["form"].items():
            if key in v:
                out.append({"what": loan.label_of(key), "paper": sv.show(loan, key, seen), "form": sv.show(loan, key, v[key]), "file": p["name"], "ok": not _differs(key, seen, v[key])})
        for key, seen in p["facts"].items():
            facts[key] = {"what": FACTS[key][0], "value": sv.inr(seen) if FACTS[key][1] else str(seen), "file": p["name"], "ok": not (key == "emi_bounces_6m" and seen > 0)}
            if key == "cibil_score" and s.get("bureau") and abs(seen - s["bureau"]["score"]) > 20:
                facts[key] |= {"ok": False, "value": f"{seen}, form: {s['bureau']['score']}"}
    return {"files": [p["name"] for p in s.get("papers_read", [])], "rows": out, "facts": list(facts.values())}


# ---------------------------------------------------------------- the visit note
_NOTE = {"loan_amount": ("Loan amount", "loan_amount"), "ltv": ("Loan to value", "ltv"), "foir": ("Share of income going to EMIs", "foir"), "cibil": ("Credit score", "cibil_score")}


def visit_note(user: dict, case_id: str, note: str) -> None:
    c, s = sv._case(case_id)
    if c["committed"]:
        raise sv.Problem("This case is already decided.")
    if user["role"] == "officer" and user["id"] != s["officer"]:
        raise sv.Problem("The officer who met the customer adds the note.", 403)
    if len(note.strip()) < 10:
        raise sv.Problem("Write or paste the note first.", 422)
    plain = re.sub(r"\b(?:no|never|without)\b[^.,;]{0,30}?(?:bounce\w*|court case|litigation)", "", note, flags=re.I)  # "no cheque bounce" is not a warning
    got = field_note.extract(plain, use_model=False)  # read on this computer, with no AI model
    a, rows = sv.attributes(s), []
    for key, (label, fig) in _NOTE.items():
        seen, form = got["figures"].get(key), a.get(fig)
        if seen is not None:
            say = (lambda x: sv.inr(x)) if key == "loan_amount" else (lambda x: f"{x:g}{'%' if key in ('ltv', 'foir') else ''}")
            rows.append({"what": label, "note": say(seen), "form": "" if form is None else say(form), "ok": form is None or not _differs(key, seen, form)})
    flags = [f for f in got["risk_flags"] if not f.startswith(("POLICY", "MISSING"))]  # limits come from circulars, not from the note reader
    sm.set_meta(case_id, {"visit_note": {"text": note.strip()[:3000], "rows": rows, "flags": [{"text": f, "good": f.startswith(("Positive", "Support"))} for f in flags], "by": user["id"], "at": time.time()}})
    ledger.append(case_id, "VISIT_NOTE_READ", {"figures": [r["what"] for r in rows], "different": [r["what"] for r in rows if not r["ok"]], "flags": len(flags)}, actor=user["id"])


def practice_note(case_id: str) -> str:
    c, s = sv._case(case_id)
    a = sv.attributes(s)
    return (f"Met Mr. {c['applicant_name']} at home. Seeking {sv.inr(a['loan_amount']).replace('₹', 'Rs ')}. FOIR {a.get('foir', 40):g}%, CIBIL {a.get('cibil_score', 740) - 40}. "
            "Has two running loans and one cheque bounce last year. Income is partly cash. Brother is ready to be guarantor.")
