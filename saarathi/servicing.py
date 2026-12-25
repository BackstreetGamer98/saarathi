"""What a customer can ask for after the loan is paid out, from Decision Command's Servicing apps: the questions, the sums and the rules.
Who does it, and what happens next, is in service_desk.py. The limits come from circulars. All figures are practice figures."""
from __future__ import annotations

import math
from datetime import date, timedelta

from saarathi.property import HOLD, YN, Check, read_fields
from saarathi.recovery import caught_up, months_passed, new_fields

GST = 18  # percent, on charges
QUOTE_DAYS = 15
_RISK = ("Low", "Medium", "High")
KINDS = {k.key: k for k in [
    Check("close", "Close the loan early", "service", "FORECLOSURE_QUOTE", "foreclosure",
          (("why", "Why the customer is closing it", "choice", ("Own money", "Selling the property or vehicle", "Moving to another lender")), ("waiver", "Waiver asked for (% of the charge)", "decimal", ())),
          ("max_close_charge_floating_pct", "max_close_charge_fixed_pct", "min_close_months", "max_overdue_emis", "max_waiver_pct", "max_return_papers_days"), (), (),
          (("ISSUE_QUOTE_STANDARD", "Give the closing amount, no waiver", "approve"), ("ISSUE_QUOTE_WITH_WAIVER", "Give it with a waiver", "value"), ("DECLINE_QUOTE", "Decline", "reject"))),
    Check("emi", "Lower the EMI for a customer in difficulty", "credit", "EMI_RESCHEDULE", "reschedule",
          (("why", "What happened", "choice", ("Illness", "Lost job or work", "Business is slow", "Flood or other disaster", "Death in the family")), ("proof", "Papers show the difficulty", "choice", YN), ("extra", "Extra months asked for", "number", ())),
          ("max_days_past_due", "max_prior_reschedules"), (("Papers show the difficulty", "hardship_documented"), ("The new EMI is lower than now", "lower"), ("The customer's KYC is not blocked", "kyc_ok")), (),
          (("APPROVE_RESCHEDULE", "Approve the months asked for", "approve"), ("APPROVE_PARTIAL_RESCHEDULE", "Approve fewer months", "value"), ("REJECT_RESCHEDULE", "Decline", "reject"))),
    Check("rate", "Lower the interest rate", "credit", "ROI_RESET_REQUEST", "rate_reset",
          (("cut", "Cut asked for (percentage points)", "decimal", ()), ("score", "Credit score now (practice)", "score", ()), ("wants", "The customer would like", "choice", ("A lower EMI", "To finish sooner"))),
          ("min_credit_score", "min_clean_months", "max_rate_cut"), (("The customer's KYC is not blocked", "kyc_ok"), ("No paper is late", "papers_ok")), (),
          (("APPROVE_ROI_RESET", "Approve the cut asked for", "approve"), ("APPROVE_PARTIAL_RESET", "Approve a smaller cut", "value"), ("REJECT", "Decline", "reject"))),
    Check("review", "Yearly review", "credit", "WORKING_CAPITAL_REVIEW", "line_review",
          (("sales", "Sales in the last year", "money", ()), ("cash", "Cash earned in the year, before loan payments", "money", ()), ("payments", "All loan payments due in the year", "money", ()), ("debts", "Everything the business owes", "money0", ()), ("own", "Owners' own money in the business", "money", ()),
           ("assets", "Cash, stock and bills due within a year", "money", ()), ("soon", "Debts due within a year", "money", ())),
          ("min_dscr", "max_debt_times", "min_current_ratio", "max_review_months"), (), (),
          (("APPROVE_AS_APPLIED", "Keep the loan as it is", "approve"), ("REJECT", "No more money until the next review", "reject"))),
    Check("increase", "Lend more on this loan", "credit", "CREDIT_LINE_ENHANCEMENT", "line_increase",
          (("extra", "Extra money asked for", "money", ()), ("sales", "Yearly sales now", "money", ()), ("profit", "Monthly profit now", "money", ()), ("other", "Other EMIs paid each month", "money0", ()), ("score", "Credit score now (practice)", "score", ())),
          ("min_clean_months", "min_credit_score", "max_foir"), (("Nothing is overdue", "no_overdue"), ("New money is not stopped on this account", "not_frozen"), ("The customer's KYC is not blocked", "kyc_ok"), ("No paper is late", "papers_ok")), (),
          (("APPROVE_AS_APPLIED", "Approve the amount asked for", "approve"), ("APPROVE_WITH_CONDITIONS", "Approve a smaller amount", "value"), ("REJECT", "Decline", "reject"))),
    Check("recheck", "Check the credit score again", "credit", "BUREAU_REFRESH_REVIEW", "score_recheck",
          (("consent", "The customer agreed to credit checks during the loan", "choice", YN), ("score", "Credit score now (practice)", "score", ()), ("enquiries", "Loans asked for elsewhere in three months", "number", ()), ("overdue", "Loans overdue with other lenders", "number", ())),
          ("max_score_drop", "max_new_enquiries", "max_external_overdue"), (("The customer agreed to credit checks during the loan", "consent_ok"),), (),
          (("MAINTAIN_LIMIT", "Nothing changes", "approve"), ("BLOCK_NEW_DISBURSAL", "No new money until the next check", "reject"))),
    Check("complaint", "Complaint", "service", "GRIEVANCE_RESOLUTION", "grievance",
          (("about", "What it is about", "choice", ("Charges", "EMI or balance", "Staff behaviour", "Papers", "Something else")), ("what", "What the customer said", "note", ()), ("since", "Date it was received", "date", ()),
           ("regulator", "It came through a regulator or the ombudsman", "choice", YN), ("asked", "Payment asked for (₹)", "money0", ())),
          ("max_complaint_days", "max_goodwill_rupees"), (), (),
          (("RESOLVE_AS_PER_POLICY", "Settled, no payment", "approve"), ("RESOLVE_WITH_GOODWILL", "Settled, with a goodwill payment", "value"), ("REJECT_COMPLAINT", "The complaint is not accepted", "reject"))),
    Check("kyc", "Update the KYC", "service", "ADDRESS_KYC_REFRESH", "kyc_aml",
          (("paper", "Identity paper seen", "choice", ("Aadhaar", "Passport", "Voter ID", "Driving licence")), ("valid", "The paper is valid and matches the customer", "choice", YN), ("moved", "The address has changed", "choice", YN), ("risk", "Risk group", "choice", _RISK)),
          ("max_kyc_years_low", "max_kyc_years_medium", "max_kyc_years_high", "max_kyc_overdue_days"), (("The paper is valid and matches the customer", "ovd_valid"),), (),
          (("ACCEPT_REFRESH", "The KYC is up to date", "approve"), ("REQUEST_DOCUMENTS", "Ask for another paper", HOLD), ("BLOCK_ACCOUNT", "Block changes to this account", "reject"))),
]}
ONLY_FOR = {"review": ("wc",), "increase": ("wc", "business")}  # the other requests are for every loan
REVIEW_NEEDS = ("max_review_months",)
TALKS = ("close", "emi", "rate", "increase")  # these change what the customer pays, so they are read out and need a yes
VALUE = {"increase": "extra", "close": "waiver", "emi": "extra", "rate": "cut", "complaint": "asked"}  # the field a different figure replaces
VALUE_LABEL = {"increase": "Extra money (₹)", "close": "Waiver (% of the charge)", "emi": "Extra months", "rate": "Cut (percentage points)", "complaint": "Goodwill payment (₹)"}
CLOSING = {"Sundaram Home Finance": ("Original title deeds returned", "Mortgage released and CERSAI updated", "NOC given to the customer"),
           "Vehicles and equipment": ("NOC given to the customer", "Loan removed from the RC or machine papers", "Insurance no longer names Sundaram Finance"),
           "Business": ("NOC given to the customer", "Guarantor released", "e-NACH mandate cancelled")}


# ---------------------------------------------------------------- papers still due after the money is paid
_RC, _DEED = ("rc", "RC showing Sundaram Finance", "max_rc_days"), lambda key, label: (key, label, "max_after_papers_days")
AFTER_NEEDS = ("max_rc_days", "max_after_papers_days")


def after_papers(loan: str, home_use: str = "") -> list[tuple]:
    if loan in ("cv", "car", "tractor"):
        return [_RC]
    if loan == "ce":
        return [_DEED("invoice", "Machine invoice showing Sundaram Finance")]
    if loan in ("wc", "business"):
        return [_DEED("use", "Proof of how the money was used")]
    if loan == "extend" or home_use == "Build a home":
        return [_DEED("completion", "Completion certificate")]
    return {"home": [_DEED("deed", "Registered sale deed")], "affordable": [_DEED("deed", "Registered sale deed")], "plot": [_DEED("deed", "Registered sale deed")], "improve": [_DEED("bills", "Bills for the work")],
            "takeover": [_DEED("titles", "Original title deeds from the earlier lender")]}.get(loan, [])


def days_since_paid(acc: dict) -> int:
    """Practice months count as 30 days each."""
    return 30 * acc["run"] + (date.today() - date.fromisoformat(acc["opened"])).days


def papers_due(acc: dict) -> list[dict]:
    out = []
    for p in acc["after"]:
        limit = (acc.get("after_limits") or {}).get(p["limit"])
        left = None if limit is None else limit - days_since_paid(acc)
        out.append(p | {"days_left": left, "late": not p["got"] and left is not None and left < 0})
    return out


def papers_late(acc: dict) -> bool:
    return any(p["late"] for p in papers_due(acc))


# ---------------------------------------------------------------- the account
WATCH = {"reviewed_at": 0, "frozen": [], "score": None}  # for reviews and score checks


def review_due(acc: dict, loan: str) -> bool:
    limit = (acc.get("after_limits") or {}).get("max_review_months")
    return loan in ONLY_FOR["review"] and acc["state"] == "open" and limit is not None and acc["run"] - acc["reviewed_at"] >= limit


def emi(balance: float, rate: float, months: int) -> int:
    r = rate / 1200
    return math.ceil(balance * r / (1 - (1 + r) ** -months) if r else balance / months)


def open_account(case_id: str, amount: float, rate: float, months: int, floating: bool) -> dict:
    return {"case_id": case_id, "amount": int(amount), "rate": rate, "floating": floating, "months": months, "left": months, "emi": emi(amount, rate, months), "balance": float(amount), "run": 0, "clean": 0, "overdue": 0,
            "changes": 0, "kyc_at": 0, "blocked": False, "state": "open", "rev": 1, "papers": {}} | WATCH | new_fields()


def advance(acc: dict, paid: int, missed: int) -> None:
    """Practice: the customer catches up and pays for some months, then misses some."""
    owed = acc["overdue"] * acc["emi"] - acc["part_paid"]
    months_passed(acc, paid, missed)
    r = acc["rate"] / 1200
    if paid and acc["overdue"]:
        acc["balance"] -= owed
        acc["overdue"] = 0
    for _ in range(paid):
        acc["balance"] = acc["balance"] * (1 + r) - acc["emi"]
    acc["balance"] = max(0.0, acc["balance"])
    for _ in range(missed):
        acc["balance"] *= 1 + r
    acc["overdue"] += missed
    acc["clean"] = 0 if missed else acc["clean"] + paid
    acc["run"] += paid + missed
    acc["left"] -= paid + missed
    if not acc["left"] and not acc["overdue"]:
        acc["balance"], acc["state"] = 0.0, "finished"
    acc["rev"] += 1


# ---------------------------------------------------------------- the requests
def tidy(kind: Check, data: dict, acc: dict | None = None) -> dict:
    """Checks what was typed. Raises ValueError with a sentence to show."""
    fields = [(k, text, "number" if t == "score" else t, given) for k, text, t, given in kind.fields if t != "score"]
    out = read_fields(fields, data)
    if any(t == "score" for _, _, t, _ in kind.fields):
        score = str(data.get("score") or "").strip()
        if not score.isdigit() or not 300 <= int(score) <= 900:
            raise ValueError("A credit score is between 300 and 900.")
        out["score"] = int(score)
    if kind.key == "rate":
        if not 0 < out["cut"] <= 5:
            raise ValueError("The cut must be more than 0 and at most 5 percentage points.")
    if kind.key == "emi" and not out["extra"]:
        raise ValueError("Enter how many extra months the customer needs.")
    return out


def settle_on(kind: Check, action: str, data: dict, value: float | None, acc: dict | None = None) -> dict:
    """The details as decided: with the smaller figure, or with nothing extra when that was not granted."""
    field = VALUE.get(kind.key)
    how = next(k for name, _, k in kind.actions if name == action)
    if how == "value":
        if value is None or not 0 < value <= data[field] or value == data[field] and kind.key in ("emi", "rate", "increase") or kind.key in ("emi", "complaint", "increase") and value != int(value):
            raise ValueError(f"{VALUE_LABEL[kind.key]}: enter a figure above 0 and {'below' if kind.key in ('emi', 'rate', 'increase') else 'up to'} the {data[field]:g} asked for.")
        return data | {field: int(value) if kind.key in ("emi", "complaint", "increase") else round(value, 2)}
    return data | {field: 0} if kind.key in ("close", "complaint") else data


def figures(kind: Check, d: dict, acc: dict):
    """The numbers the rules look at. Names follow Decision Command where it has the same figure."""
    if kind.key == "close":  # a floating-rate loan can be closed at any time, so the waiting time is not compared
        return {"overdue_emis": acc["overdue"], "waiver_pct": d["waiver"]} | ({} if acc["floating"] else {"months_run": acc["run"]})
    if kind.key == "emi":
        return {"current_dpd": 30 * acc["overdue"], "prior_reschedules": acc["changes"], "hardship_documented": d["proof"] == "Yes", "lower": emi(acc["balance"], acc["rate"], acc["left"] + d["extra"]) < acc["emi"], "kyc_ok": not acc["blocked"]}
    if kind.key == "rate":
        return {"cibil_score": d["score"], "clean_track_months": acc["clean"], "rate_cut": d["cut"], "kyc_ok": not acc["blocked"], "papers_ok": not papers_late(acc)}
    if kind.key == "review":
        return {"dscr": round(d["cash"] / d["payments"], 2), "debt_times": round(d["debts"] / d["own"], 2), "current_ratio": round(d["assets"] / d["soon"], 2), "review_months": acc["run"] - acc["reviewed_at"]}
    if kind.key == "increase":
        new = emi(acc["balance"] + d["extra"], acc["rate"], acc["left"])
        return {"clean_track_months": acc["clean"], "cibil_score": d["score"], "foir": round(100 * (new + d["other"]) / d["profit"], 1), "no_overdue": not acc["overdue"], "not_frozen": not acc["frozen"], "kyc_ok": not acc["blocked"], "papers_ok": not papers_late(acc)}
    if kind.key == "recheck":
        return {"score_drop": max(0, (acc["score"] or d["score"]) - d["score"]), "enquiries_3m": d["enquiries"], "external_overdue": d["overdue"], "consent_ok": d["consent"] == "Yes"}
    if kind.key == "complaint":
        return {"open_days": (date.today() - date.fromisoformat(d["since"])).days, "goodwill": d["asked"]}

    def kyc(caps: dict) -> dict:
        years = caps.get(f"max_kyc_years_{d['risk'].lower()}")
        late = {} if years is None else {"kyc_overdue_days": max(0, round((acc["run"] - acc["kyc_at"]) * 365 / 12 - years * 365))}
        return late | {"ovd_valid": d["valid"] == "Yes"}
    return kyc


def always_two(kind: Check, action: str, d: dict) -> str:
    """Why the senior head must sign even when every limit is met."""
    if kind.key == "complaint" and d["regulator"] == "Yes":
        return "It came through a regulator or the ombudsman"
    if action == "REJECT_COMPLAINT":
        return "A complaint is being turned down"
    if action == "BLOCK_ACCOUNT":
        return "The account is being blocked"
    if kind.key == "kyc" and d["risk"] == "High" and action == "ACCEPT_REFRESH":
        return "The customer is in the high-risk group"
    return ""


def offer(kind: Check, d: dict, acc: dict, caps: dict) -> dict | None:
    """What the customer would pay. None when a circular we need for the sum is missing."""
    left, r = acc["left"], acc["rate"] / 1200
    if kind.key == "close":
        pct = caps.get(f"max_close_charge_{'floating' if acc['floating'] else 'fixed'}_pct")
        if pct is None:
            return None
        charge = round(acc["balance"] * pct / 100 * (1 - d["waiver"] / 100))
        tax = round(charge * GST / 100)
        return {"balance": round(acc["balance"]), "charge_pct": pct, "charge": charge, "tax": tax, "total": round(acc["balance"]) + charge + tax, "until": (date.today() + timedelta(days=QUOTE_DAYS)).isoformat()}
    if kind.key == "emi":
        n = left + d["extra"]
        new = emi(acc["balance"], acc["rate"], n)
        return {"old_emi": acc["emi"], "emi": new, "left": n, "more": max(0, new * n - acc["emi"] * (left + acc["overdue"]) + acc["part_paid"])}
    if kind.key == "increase":
        new = emi(acc["balance"] + d["extra"], acc["rate"], left)
        return {"extra": d["extra"], "balance": round(acc["balance"]) + d["extra"], "old_emi": acc["emi"], "emi": new, "left": left}
    if kind.key == "rate":
        rate = round(acc["rate"] - d["cut"], 2)
        if rate <= 0 or not left:
            return None
        new, n = emi(acc["balance"], rate, left), left
        if d["wants"] == "To finish sooner":
            r, new = rate / 1200, acc["emi"]
            n = min(left, math.ceil(-math.log(1 - acc["balance"] * r / new) / math.log(1 + r)))
        return {"old_rate": acc["rate"], "rate": rate, "old_emi": acc["emi"], "emi": new, "left": n, "less": max(0, round(acc["emi"] * left - _paid_in_all(acc["balance"], rate, new, n)))}
    return None


def _paid_in_all(balance: float, rate: float, pay: int, months: int) -> float:
    """The last EMI is usually smaller, so this is not simply EMI times months."""
    total = 0.0
    for _ in range(months):
        balance *= 1 + rate / 1200
        now = min(pay, balance)
        balance, total = balance - now, total + now
    return total


def apply(kind: Check, acc: dict, d: dict, deal: dict | None) -> None:
    if kind.key in ("emi", "rate"):
        acc["months"] += deal["left"] - acc["left"]
        acc["left"], acc["emi"] = deal["left"], deal["emi"]
        if kind.key == "rate":
            acc["rate"] = deal["rate"]
        else:
            acc["overdue"], acc["clean"], acc["changes"] = 0, 0, acc["changes"] + 1  # what was overdue is now part of the balance
            caught_up(acc)
    if kind.key == "increase":
        acc["balance"] += d["extra"]
        acc["amount"], acc["emi"], acc["score"] = acc["amount"] + d["extra"], deal["emi"], d["score"]
    if kind.key in ("review", "recheck"):  # a good result lifts the stop that the same kind of check put on
        acc["frozen"] = [x for x in acc["frozen"] if x != kind.key]
        if kind.key == "review":
            acc["reviewed_at"] = acc["run"]
        else:
            acc["score"] = d["score"]
    if kind.key == "kyc":
        acc["kyc_at"], acc["blocked"] = acc["run"], False
    acc["rev"] += 1


def practice(kind: Check, acc: dict, good: bool) -> dict:
    ago = lambda n: (date.today() - timedelta(days=n)).isoformat()
    year = max(100_000, round(acc["balance"]) * 8)
    if kind.key == "review":
        return {"sales": year, "cash": 14 * acc["emi"] * (2 if good else 1), "payments": 12 * acc["emi"] * (1 if good else 2), "debts": round(acc["balance"]) * 2, "own": round(acc["balance"]) * (2 if good else 1) // (1 if good else 3), "assets": year // 3, "soon": year // 5}
    if kind.key == "increase":
        extra = max(10_000, round(acc["balance"]) // 4)
        return {"extra": extra, "sales": year, "profit": acc["emi"] * (5 if good else 2), "other": acc["emi"] // 5, "score": 780 if good else 690}
    if kind.key == "recheck":
        return {"consent": "Yes", "score": (acc["score"] or 760) - (5 if good else 70), "enquiries": 1 if good else 6, "overdue": 0}
    return {"close": {"why": "Own money", "waiver": 0 if good else 40},
            "emi": {"why": "Illness", "proof": "Yes" if good else "No", "extra": 12},
            "rate": {"cut": 0.5 if good else 1.5, "score": 785 if good else 720, "wants": "A lower EMI"},
            "complaint": {"about": "Charges", "what": "I was charged twice for one bounced payment", "since": ago(3 if good else 12), "regulator": "No", "asked": 590 if good else 9000},
            "kyc": {"paper": "Passport", "valid": "Yes" if good else "No", "moved": "No", "risk": "Low"}}[kind.key]
