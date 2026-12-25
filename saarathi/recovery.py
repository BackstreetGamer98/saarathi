"""What happens when EMIs are missed, from Decision Command's Collections apps, with the fair-treatment rules built in.
The accounts and who decides are in service_desk.py. The limits come from circulars; the basic rules here can't be signed away."""
from __future__ import annotations

from datetime import date, timedelta

from saarathi.loans import BUSINESS, PROPERTY
from saarathi.property import HOLD, YN, Check, read_fields

STEPS = {k.key: k for k in [
    Check("debit", "Try the failed EMI again", "collector", "ENACH_RECOVERY", "enach",
          (("why", "Why it failed", "choice", ("Not enough money", "Mandate not active", "Account closed", "Bank problem")), ("mandate", "The e-NACH mandate is active", "choice", YN), ("amount", "Amount to collect", "money", ())),
          ("max_debit_pct_of_emi", "max_bounces_6m", "max_days_past_due", "max_broken_promises"), (("The e-NACH mandate is active", "mandate_active"),), (),
          (("REPRESENT_ENACH_T2", "Collect this amount in two days", "approve"), ("REPRESENT_REDUCED_AMOUNT", "Collect a smaller amount", "value"), ("SCHEDULE_FIELD_VISIT", "Don't try again; visit instead", "reject"))),
    Check("visit", "Visit the customer", "collector", "FIELD_VISIT_ALLOCATION", "contact",
          (("hour", "Hour of the visit (24-hour clock)", "number", ()), ("place", "Where", "choice", ("The customer's home", "A place the customer chose")), ("card", "The agent carries an ID card and a letter from us", "choice", YN)),
          ("min_contact_hour", "max_contact_hour", "max_contacts_week", "max_standard_visit_dpd"), (("The customer was called first", "called"), ("The agent carries an ID card and a letter from us", "card")), (),
          (("ALLOCATE_STANDARD_AGENT", "Send an agent", "approve"), ("ALLOCATE_SENIOR_AGENT", "Send a senior agent", "senior_agent"), ("HOLD_VISIT", "Hold the visit", HOLD))),
    Check("settle", "Settle for less than the balance", "collhead", "SETTLEMENT_OTS", "settlement",
          (("why", "Why the customer can't pay it all", "choice", ("Illness", "Lost job or work", "Business failed", "Death in the family", "Something else")), ("amount", "Amount the customer offers", "money", ())),
          ("min_settlement_pct", "min_settlement_dpd", "max_prior_settlements"), (), (),
          (("APPROVE_OTS", "Accept the offer", "approve"), ("COUNTER_OFFER", "Ask for a higher amount", "value"), ("REJECT_OTS", "Decline", "reject"))),
    Check("notice", "Legal notice", "collhead", "LEGAL_NOTICE_SARFAESI", "recovery",
          (("tried", "What has been tried so far", "note", ()), ("options", "The customer was told about a lower EMI and a settlement", "choice", YN)),
          ("min_recovery_dpd", "min_notice_balance_lakh"),
          (("The customer was spoken to, or tried three times and visited", "tried"), ("The customer was told about a lower EMI and a settlement", "options"), ("No request for help is open", "no_hardship"), ("No complaint is open", "no_complaint"), ("No promise to pay is still running", "no_promise")), (),
          (("ISSUE_NOTICE_13_2", "SARFAESI notice, for a loan on a property", "sarfaesi"), ("ISSUE_DEMAND_NOTICE", "Demand notice", "demand"), ("HOLD_NOTICE", "Hold the notice", HOLD))),
    Check("possession", "Take the property or vehicle", "collhead", "REPO_APPROVAL", "recovery",
          (("why", "Why nothing else will work", "note", ()), ("visited", "The customer was visited and every other way was explained", "choice", YN)),
          ("min_recovery_dpd", "min_repossession_notice_days"),
          (("There is something to take back", "secured"), ("A legal notice was delivered", "notice_served"), ("The customer was visited and every other way was explained", "options"), ("No request for help is open", "no_hardship"), ("No complaint is open", "no_complaint"),
           ("No promise to pay is still running", "no_promise")), (),
          (("APPROVE_REPO", "Approve taking it", "approve"), ("DEFER_REPO_30D", "Wait another 30 days", HOLD), ("REJECT_REPO", "Don't take it", "reject"))),
]}
TOUGH = ("settle", "notice", "possession")  # always two people
STOPPABLE = ("notice", "possession")  # checked again at the moment they are carried out
WHY_STOPPED = {"No request for help is open": "The customer asked for help, and that has to be answered first.", "No complaint is open": "The customer has complained, and that has to be settled first.", "No promise to pay is still running": "The customer promised to pay. Wait until next month."}
VALUE_LABEL = {"debit": "Smaller amount (₹)", "settle": "Amount to ask for (₹)"}
ANSWERS = {"debit": ("The money came in", "It failed again"), "settle": ("The customer agreed", "The customer said no"), "notice": ("The notice was delivered", "It could not be delivered"), "possession": ("It was taken", "It was not taken")}
OUTCOMES = {"Promised to pay": True, "In difficulty": True, "Refused to pay": True, "No answer": False, "Someone else answered": False}  # was the customer reached?
CONTACT_NEEDS = ("min_contact_hour", "max_contact_hour", "max_contacts_week")
DAYS_TO_PAY = 15


def new_fields() -> dict:
    """What collections adds to an account."""
    return {"bounces": [], "contacts": [], "promise": None, "broken": 0, "hardship": False, "notice_at": None, "possession": False, "part_paid": 0, "settlements": 0}


def due(acc: dict) -> int:
    return max(0, acc["overdue"] * acc["emi"] - acc["part_paid"])


def _now(acc: dict) -> list[dict]:
    """Contacts since this spell of missed EMIs began."""
    return [x for x in acc["contacts"] if x["run"] > acc["run"] - acc["overdue"]]


def this_week(acc: dict) -> int:
    after = (date.today() - timedelta(days=7)).isoformat()
    return sum(x["run"] == acc["run"] and x["on"] > after for x in acc["contacts"])


def months_passed(acc: dict, paid: int, missed: int) -> None:
    """Called before the balance moves on: keeps or breaks a promise, and clears the slate when the dues are paid."""
    if paid and acc["overdue"]:
        caught_up(acc)
    elif missed and acc["promise"] is not None:
        acc["promise"], acc["broken"] = None, acc["broken"] + 1
    acc["bounces"] = [m for m in acc["bounces"] + list(range(acc["run"] + paid + 1, acc["run"] + paid + missed + 1)) if m > acc["run"] + paid + missed - 6]


def caught_up(acc: dict) -> None:
    acc |= {"promise": None, "hardship": False, "notice_at": None, "possession": False, "part_paid": 0}  # an old notice does not carry over, and anything taken goes back


def tidy(step: Check, data: dict, acc: dict) -> dict:
    out = read_fields(step.fields, data)
    if step.key == "visit" and out["hour"] > 23:
        raise ValueError("The hour is between 0 and 23.")
    if step.key == "debit" and out["amount"] > due(acc):
        raise ValueError("That is more than the customer owes now.")
    if step.key == "settle" and out["amount"] >= round(acc["balance"]):
        raise ValueError("A settlement is for less than the balance. To pay it all, use Close the loan early.")
    return out


def settle_on(step: Check, action: str, data: dict, value: float | None, acc: dict) -> dict:
    how = next(k for name, _, k in step.actions if name == action)
    if how == "value":
        low, high = (0, data["amount"]) if step.key == "debit" else (data["amount"], round(acc["balance"]))
        if value is None or value != int(value) or not low < value < high:
            raise ValueError(f"{VALUE_LABEL[step.key]}: enter a whole amount above {low:,} and below {high:,}.")
        return data | {"amount": int(value)}
    if how == "sarfaesi" and acc["group"] != PROPERTY:
        raise ValueError("A SARFAESI notice is only for a loan on a property. Choose the demand notice.")
    return data | {"senior_agent": how == "senior_agent"} if step.key == "visit" else data


def figures(step: Check, d: dict, acc: dict) -> dict:
    """The numbers the rules look at. Names follow Decision Command where it has the same figure."""
    dpd, now = 30 * acc["overdue"], _now(acc)
    if step.key == "debit":
        return {"current_dpd": dpd, "debit_pct_of_emi": round(100 * d["amount"] / acc["emi"], 1), "bounces_6m": len(acc["bounces"]), "broken_ptp": acc["broken"], "mandate_active": d["mandate"] == "Yes"}
    if step.key == "visit":
        return {"visit_hour": d["hour"], "contacts_week": this_week(acc) + 1, "called": any(x["how"] == "call" for x in now), "card": d["card"] == "Yes"} | ({} if d.get("senior_agent") else {"visit_dpd": dpd})
    if step.key == "settle":
        return {"current_dpd": dpd, "offer_pct": round(100 * d["amount"] / acc["balance"], 1), "prior_ots": acc["settlements"]}
    fair = {"recovery_dpd": dpd, "no_hardship": not acc["hardship"] and not acc["emi_open"], "no_complaint": not acc["complaint_open"], "no_promise": acc["promise"] is None}
    if step.key == "notice":
        reached = any(x["reached"] for x in now) or sum(x["how"] == "call" for x in now) >= 3 and any(x["how"] == "visit" for x in now)
        return fair | {"balance_lakh": round(acc["balance"] / 100_000, 2), "tried": reached, "options": d["options"] == "Yes"}
    served = acc["notice_at"] is not None
    return fair | {"secured": acc["group"] != BUSINESS, "notice_served": served, "options": d["visited"] == "Yes"} | ({"notice_days": 30 * (acc["run"] - acc["notice_at"])} if served else {})


def always_two(step: Check, action: str, d: dict) -> str:
    how = next((k for name, _, k in step.actions if name == action), HOLD)
    if step.key in TOUGH and how not in (HOLD, "reject"):
        return {"settle": "Part of the loan is being written off", "notice": "Legal action is being started", "possession": "The customer's property or vehicle is being taken"}[step.key]
    return ""


def offer(step: Check, d: dict, acc: dict, caps: dict) -> dict | None:
    if step.key == "debit":
        return {"amount": d["amount"], "on": (date.today() + timedelta(days=2)).isoformat()}
    if step.key == "settle":
        return {"balance": round(acc["balance"]), "total": d["amount"], "less": round(acc["balance"]) - d["amount"], "until": (date.today() + timedelta(days=DAYS_TO_PAY)).isoformat()}
    return {"due": due(acc), "balance": round(acc["balance"])} if step.key in STOPPABLE else None


def carried_out(step: Check, acc: dict, q: dict, yes: bool) -> None:
    """What the result does to the account."""
    if step.key == "debit":
        if yes:
            amount = q["offer"]["amount"]
            acc["balance"] = max(0.0, acc["balance"] - amount)
            acc["part_paid"] += amount
            while acc["overdue"] and acc["part_paid"] >= acc["emi"]:
                acc["overdue"], acc["part_paid"] = acc["overdue"] - 1, acc["part_paid"] - acc["emi"]
            if not acc["overdue"]:
                caught_up(acc)
        else:
            acc["bounces"].append(acc["run"])
    elif yes and step.key == "notice":
        acc["notice_at"] = acc["run"]
    elif yes and step.key == "possession":
        acc["possession"] = True
    acc["rev"] += 1


def log(acc: dict, how: str, hour: int, outcome: str, by: str) -> None:
    reached = OUTCOMES.get(outcome, False)
    acc["contacts"].append({"on": date.today().isoformat(), "run": acc["run"], "how": how, "hour": hour, "outcome": outcome, "reached": reached, "by": by})
    if outcome == "Promised to pay":
        acc["promise"] = acc["run"] + 1
    if outcome == "In difficulty":
        acc["hardship"] = True


def practice(step: Check, acc: dict, good: bool) -> dict:
    return {"debit": {"why": "Not enough money", "mandate": "Yes" if good else "No", "amount": min(acc["emi"], due(acc))},
            "visit": {"hour": 11 if good else 21, "place": "The customer's home", "card": "Yes"},
            "settle": {"why": "Business failed", "amount": round(acc["balance"] * (0.8 if good else 0.5))},
            "notice": {"tried": "Called the customer, who did not agree to pay.", "options": "Yes" if good else "No"},
            "possession": {"why": "No payment or reply since the notice.", "visited": "Yes" if good else "No"}}[step.key]
