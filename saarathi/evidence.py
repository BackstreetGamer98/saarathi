"""What the customer's papers and the officer's visit note say, compared with the form. The reading itself is in documents.py, the check against policy in match.py.
Nothing here overwrites a confirmed value: it fills empty boxes for the officer to check, and points out differences.
Files are read and then forgotten; only the figures found are kept."""
from __future__ import annotations

import asyncio
import hashlib
import re
import time
from datetime import date

from brain import field_note
from saarathi import documents
from saarathi import service as sv
from saarathi import store
from saarathi import match
from saarathi.extract import clean
from saarathi.loans import PROPERTY
from workflow import ledger
from workflow import state_machine as sm

MOST = 20  # documents on one loan
TO_FORM = ("applicant_name", "monthly_income", "existing_emi", "asset_value", "yearly_sales", "work_cost", "old_balance", "months_paid", "vehicle_year")
FACTS = {"cibil_score": ("Credit score", ""), "avg_monthly_balance": ("Average bank balance", "money"), "monthly_credits": ("Money coming in each month", "money"), "emi_bounces_6m": ("Failed EMIs in six months", ""), "kyc_status": ("KYC", "")}


def _differs(key: str, seen, form) -> bool:
    if isinstance(seen, str):
        return sorted(seen.lower().replace(",", " ").split()) != sorted(str(form).lower().split())
    room = {"cibil": 20, "ltv": 2, "foir": 2}.get(key)  # points; for money, a tenth either way is normal
    return abs(seen - form) > (0.1 * max(abs(form), 1) if room is None else room)


async def read_paper(user: dict, s: dict, filename: str, data: bytes) -> dict:
    """Reads one document and keeps only the figures found, each with its page and line. The file itself is forgotten."""
    if s["status"] == "new":
        raise sv.Problem("Ask the customer for consent first.")
    if len(s.get("papers_read", [])) >= MOST:
        raise sv.Problem(f"This loan already has {MOST} documents. Remove one that is not needed first.")
    if not filename.lower().endswith(documents.KINDS):
        raise sv.Problem("Saarathi can read PDF, Word, Excel, CSV, JSON and text files, and photos in PNG, JPG or TIFF.", 415)
    try:
        doc = await asyncio.to_thread(documents.read, filename, data)
    except documents.Unreadable as e:
        raise sv.Problem(str(e), 422) from None
    if not doc["found"] and doc["kind"] == "other":
        raise sv.Problem("Nothing useful was found in this file. Check that it is the right one, or type the figures in.", 422)
    s = store.load(s["id"])  # it may have changed while the file was being read
    loan, form, facts, filled = sv.loan_of(s), {}, {}, []
    sha, name = hashlib.sha256(data).hexdigest(), documents.hide(filename)[:80]
    new = {"name": name, "sha": sha, "kind": doc["kind"], "label": doc["label"], "photo": doc["photo"], "found": doc["found"], "at": time.time(), "by": user["id"]}
    mine = match._whose(new, s) == "customer"  # figures from somebody else's paper never fill this customer's form
    for f in doc["found"]:
        key = f["key"]
        if key in FACTS and mine:
            facts[key] = f["value"]
        if key in TO_FORM and key in loan.fields and mine:
            try:
                form[key] = clean(key, f["value"], loan)
            except ValueError:
                continue
    if not s["case_id"]:
        for key, v in form.items():
            if key in sv.wanted(s) and key not in s["fields"]:
                s["fields"][key] = {"value": v, "state": "amber", "source": "paper"}
                filled.append(loan.label_of(key))
    s["papers_read"] = [p for p in s.get("papers_read", []) if p["sha"] != sha] + [new | {"form": form, "facts": facts}]
    sv._move_on(s)
    store.save(s)
    ledger.append(s["case_id"] or s["id"], "CUSTOMER_PAPER_READ", {"sha256": sha, "kind": doc["kind"], "found": sorted(f["key"] for f in doc["found"]), "filled": filled}, actor=user["id"])
    return {"filled": filled, "kind": doc["label"]}


def for_case(user: dict, case_id: str) -> dict:
    """The loan a document is being added to. After the money is paid, or the loan is turned down, nothing is added."""
    c, s = sv._case(case_id)
    if user["role"] == "officer" and user["id"] != s["officer"]:
        raise sv.Problem("The officer who met the customer adds the documents.", 403)
    if sv.stage(c) in ("released", "rejected", "building"):
        raise sv.Problem("This loan is finished, so its documents can't be changed.")
    return s


async def remove_paper(user: dict, s: dict, sha: str) -> None:
    """After the loan was sent, a removed document leaves a note, and one that was against policy keeps the second signature."""
    gone = next((p for p in s.get("papers_read", []) if p["sha"] == sha), None)
    if not gone:
        raise sv.Problem("That document was not found.", 404)
    left = [p for p in s["papers_read"] if p["sha"] != sha]
    lost = sorted(set((await match.match(s))["outside"]) - set((await match.match({**s, "papers_read": left}))["outside"])) if s["case_id"] else []
    s = store.load(s["id"])  # it may have changed meanwhile
    s["papers_read"] = [p for p in s.get("papers_read", []) if p["sha"] != sha]
    if s["case_id"]:
        s["papers_removed"] = s.get("papers_removed", []) + [{"sha": sha, "name": gone["name"], "label": gone.get("label", "Paper"), "by": user["id"], "at": time.time(), "against": lost}]
    store.save(s)
    ledger.append(s["case_id"] or s["id"], "CUSTOMER_PAPER_REMOVED", {"sha256": sha, "against_policy": lost}, actor=user["id"])


def practice_set(s: dict, good: bool) -> list[tuple[str, bytes]]:
    """Made-up documents for this customer, as real PDFs and one photo, so the reader does its real work.
    The bad set has a lower salary in the bank, one failed EMI and an encumbrance certificate that is too short."""
    v, loan, pdf = sv.values(s), sv.loan_of(s), documents.make_pdf
    name, day = v.get("applicant_name", "Practice Customer"), lambda ago: date.fromtimestamp(time.time() - 86400 * ago).strftime("%d-%m-%Y")
    n = lambda x: sv.inr(x)[1:] + ".00"
    income, emi = int(v.get("monthly_income") or 90_000), int(v.get("existing_emi") or 0)
    banked, year = income if good else income * 2 // 3, time.localtime().tm_year
    out = []
    if "yearly_sales" in loan.fields:
        sales = int(v.get("yearly_sales") or 9_000_000)
        out.append(("business accounts.pdf", pdf([["PRACTICE DOCUMENT, NOT REAL", "", f"Name: {name}", f"Profit and Loss Account, {year - 1}-{year % 100}", "", f"Revenue from operations      {n(sales if good else sales * 6 // 10)}", f"Average monthly profit       {n(income)}", f"Business since: 01-04-{year - int(v.get('experience_years') or 5) - 1}"]])))
    else:
        out.append(("salary slip.pdf", pdf([["PRACTICE DOCUMENT, NOT REAL", "", "Salary Slip", f"Employee Name : {name}", "", "Earnings              Amount        Deductions          Amount", f"Basic and allowances  {n(income * 112 // 100)}   Provident fund    {n(income * 112 // 100 - income)}", f"Net Pay : Rs. {n(income)}"]])))
    rows, left = [], 40_000
    for back in (5, 4, 3, 2, 1, 0):
        left += banked
        rows.append(f"{day(30 * back + 20)}   NEFT SALARY CREDIT                      {n(banked):>14}  {n(left):>14}")
        if emi:
            left -= emi
            rows.append(f"{day(30 * back + 16)}   ACH EMI OTHER LENDER   {n(emi):>14}                  {n(left):>14}")
        if not good and back == 2:
            rows.append(f"{day(30 * back + 14)}   ACH EMI RETURNED INSUFFICIENT FUNDS   500.00           {n(left):>14}")
    out.append(("bank statement.pdf", pdf([["PRACTICE DOCUMENT, NOT REAL", "", "BANK STATEMENT", f"Account Holder: {name}", ""] + ["Date         Description            Debit            Credit          Balance"] + rows])))
    credit = ["PRACTICE DOCUMENT, NOT REAL", "", "CREDIT INFORMATION REPORT", f"Consumer Name: {name}", *([f"Date of Birth: 01-01-{year - v['age_years']}"] if v.get("age_years") else []), f"CIBIL Score: {(s['bureau'] or {}).get('score', 760)}", f"Total EMI: Rs. {n(emi)}"]
    out.append(("credit report photo.jpg", documents.as_photo(pdf([credit]))))
    if v.get("asset_value"):
        if loan.group == PROPERTY:
            out.append(("valuation report.pdf", pdf([["PRACTICE DOCUMENT, NOT REAL", "", "VALUATION REPORT", "Panel valuer: practice", f"Owner Name: {name}" if loan.key not in ("home", "affordable", "plot") else f"Customer Name: {name}", f"Market Value: Rs. {n(v['asset_value'])}"]])))
        else:
            out.append(("vehicle quotation.pdf", pdf([["PRACTICE DOCUMENT, NOT REAL", "", "PROFORMA INVOICE", f"Customer Name: {name}", f"On-road price: Rs. {n(v['asset_value'])}"]])))
    if loan.group == PROPERTY:
        out.append(("encumbrance certificate.pdf", pdf([["PRACTICE DOCUMENT, NOT REAL", "", "ENCUMBRANCE CERTIFICATE", f"Period of search: 01-01-{year - (16 if good else 9)} to 31-12-{year - 1}", "Nil encumbrance found"]])))
        out.append(("legal search report.pdf", pdf([["PRACTICE DOCUMENT, NOT REAL", "", "LEGAL SEARCH REPORT", "Title traced for 32 years"]])))
    if v.get("work_cost"):
        out.append(("estimate.pdf", pdf([["PRACTICE DOCUMENT, NOT REAL", "", "Estimate for construction work", f"Total Estimated Cost: Rs. {n(v['work_cost'])}"]])))
    if v.get("old_balance"):
        out.append(("loan statement.pdf", pdf([["PRACTICE DOCUMENT, NOT REAL", "", "LOAN ACCOUNT STATEMENT", f"Borrower Name: {name}", f"Principal Outstanding: Rs. {n(v['old_balance'])}", f"EMIs paid: {v.get('months_paid', 0)}"]])))
    if v.get("joint_income"):
        out.append(("co-applicant salary slip.pdf", pdf([["PRACTICE DOCUMENT, NOT REAL", "", "Salary Slip", "Employee Name : Practice Coapplicant", f"Net Pay : Rs. {n(v['joint_income'])}"]])))
    if v.get("vehicle_year"):
        out.append(("registration certificate.pdf", pdf([["PRACTICE DOCUMENT, NOT REAL", "", "CERTIFICATE OF REGISTRATION", f"Year of manufacture: {v['vehicle_year']}"]])))
    out.append(("electricity bill.pdf", pdf([["PRACTICE DOCUMENT, NOT REAL", "", "ELECTRICITY BILL", f"Consumer Name: {name}", f"Bill Date: {day(20)}"]])))
    if loan.key == "extend":
        out.append(("approved plan.pdf", pdf([["PRACTICE DOCUMENT, NOT REAL", "", "APPROVED BUILDING PLAN", "Plan approval for the added space"]])))
    return out


def practice_paper(s: dict, good: bool) -> tuple[str, bytes]:
    """A made-up bank statement that agrees with the form, or one that shows a third less income."""
    v = sv.values(s)
    income = int(v.get("monthly_income") or 90_000)
    seen = income if good else income * 2 // 3
    rows = {"customer_name": v.get("applicant_name", "Practice Customer"), "monthly_income": seen, "avg_monthly_balance": seen // 3, "monthly_credits": seen + seen // 20, "emi_bounces_6m": 0 if good else 2, "cibil_score": (s.get("bureau") or {}).get("score", 760)}
    return "practice bank statement.csv", ("key,value\n" + "\n".join(f"{k},{x}" for k, x in rows.items())).encode()


def compare(s: dict) -> dict:
    """What the papers say next to the form, and where each figure was found."""
    loan, v, out, facts = sv.loan_of(s), sv.values(s), [], {}
    for p in s.get("papers_read", []):
        for key, seen in p["form"].items():
            if key in v:
                out.append({"what": loan.label_of(key), "paper": sv.show(loan, key, seen), "form": sv.show(loan, key, v[key]), "file": p["name"], "ok": not _differs(key, seen, v[key])})
        for key, seen in p["facts"].items():
            facts[key] = {"what": FACTS[key][0], "value": sv.inr(seen) if FACTS[key][1] else str(seen), "file": p["name"], "ok": not (key == "emi_bounces_6m" and seen > 0)}
            if key == "cibil_score" and s.get("bureau") and abs(seen - s["bureau"]["score"]) > 20:
                facts[key] |= {"ok": False, "value": f"{seen}, form: {s['bureau']['score']}"}
    docs = [{"id": p["sha"], "name": p["name"], "label": p.get("label", "Paper"), "photo": p.get("photo", False), "by": p.get("by", ""), "whose": match._whose(p, s) if p.get("found") else "customer",
             "found": [{"what": documents.FACTS[f["key"]][0], "value": _say(f["key"], f["value"]), "page": f.get("page"), "line": f.get("line"), "where": f.get("where", ""), "words": f["words"], "note": f.get("note", ""), "unsure": f.get("sure", 1) < 0.7} for f in p.get("found", [])]} for p in s.get("papers_read", [])]
    return {"files": [p["name"] for p in s.get("papers_read", [])], "rows": out, "facts": list(facts.values()), "documents": docs, "removed": [{k: p[k] for k in ("name", "by", "against")} for p in s.get("papers_removed", [])]}


def _say(key: str, v) -> str:
    kind = documents.FACTS[key][1]
    return sv.inr(v) if kind == "money" else date.fromisoformat(v).strftime("%-d %b %Y") if kind == "date" else f"{v} years" if kind == "span" else str(v)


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
