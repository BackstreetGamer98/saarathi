"""Vehicle dealers, from Decision Command's dealer trade advance app: what is checked, the sums and the rules.
A dealer gets a limit, then advances against the stock in the yard, each paid back by a due date. Who does what is in dealer_desk.py."""
from __future__ import annotations

from datetime import date

from saarathi.property import YN, Check, read_fields

NEW = (("name", "Dealer's name", "text", ()), ("city", "Town or city", "text", ()), ("sells", "What they sell", "choice", ("Commercial vehicles", "Cars", "Tractors", "Construction equipment")))
KINDS = {k.key: k for k in [
    Check("limit", "Dealer limit", "credit", "DEALER_TA", "dealer",
          (("amount", "Limit asked for", "money", ()), ("sales", "Dealer's yearly sales", "money", ()), ("score", "Dealer's credit score (practice)", "count", ()), ("papers", "GST and dealership papers were checked", "choice", YN)),
          ("max_dealer_limit_pct", "min_credit_score"), (("GST and dealership papers were checked", "papers_ok"), ("The dealer is not stopped", "running")), (),
          (("APPROVE_AS_APPLIED", "Approve the limit asked for", "approve"), ("APPROVE_LOWER", "Approve a lower limit", "value"), ("REJECT", "Decline", "reject"))),
    Check("advance", "New advance", "credit", "DEALER_TA", "dealer",
          (("amount", "Advance asked for", "money", ()), ("days", "Days until it is paid back", "count", ()), ("stock", "Value of the stock in the yard", "money", ()), ("old", "Part of that stock older than 90 days", "money0", ()), ("score", "Dealer's credit score now (practice)", "count", ()), ("seen", "Someone from us counted the stock", "choice", YN)),
          ("max_limit_used_pct", "max_old_stock_pct", "min_credit_score", "max_stock_advance_pct", "max_advance_days"),
          (("No advance is overdue", "no_overdue"), ("Someone from us counted the stock", "stock_seen"), ("The dealer is not stopped", "running")), (),
          (("RELEASE_ADVANCE_FULL", "Approve the full advance", "approve"), ("RELEASE_ADVANCE_REDUCED", "Approve a smaller advance", "value"), ("DECLINE_ADVANCE", "Decline", "reject"))),
]}


def filled_by(kind: Check) -> str:
    return "projects"


def owed(p: dict) -> int:
    return sum(a["left"] for a in p["advances"])


def today(p: dict) -> int:
    """Day number for this dealer. Practice days are added to the real ones."""
    return date.today().toordinal() + p["practice_days"]


def overdue(p: dict) -> list[dict]:
    return [a for a in p["advances"] if a["left"] and a["due"] < today(p)]


def tidy(kind: Check, data: dict, p: dict) -> dict:
    out = read_fields(kind.fields, data)
    if not 300 <= out["score"] <= 900:
        raise ValueError("A credit score is between 300 and 900.")
    if kind.key == "limit" and out["amount"] < owed(p):
        raise ValueError(f"The dealer already owes ₹{owed(p):,}, so the limit can't be lower than that.")
    if kind.key == "advance":
        if out["amount"] > (p["limit"] or 0) - owed(p):
            raise ValueError(f"Only ₹{(p['limit'] or 0) - owed(p):,} of the limit is free.")
        if out["old"] > out["stock"]:
            raise ValueError("The old stock can't be worth more than all the stock.")
        if not out["days"]:
            raise ValueError("Enter how many days until it is paid back.")
    return out


def figures(kind: Check, d: dict, p: dict) -> dict:
    """The numbers the rules look at. Names follow Decision Command where it has the same figure."""
    if kind.key == "limit":
        return {"dealer_limit_pct": round(100 * d["amount"] / d["sales"], 1), "cibil_score": d["score"], "papers_ok": d["papers"] == "Yes", "running": not p["stopped"]}
    after = owed(p) + d["amount"]
    return {"limit_utilisation_pct": round(100 * after / p["limit"], 1), "aged_stock_pct": round(100 * d["old"] / d["stock"], 1), "cibil_score": d["score"], "stock_advance_pct": round(100 * after / d["stock"], 1), "advance_days": d["days"],
            "no_overdue": not overdue(p), "stock_seen": d["seen"] == "Yes", "running": not p["stopped"]}


def practice(kind: str, p: dict, good: bool) -> dict:
    if kind == "limit":
        return {"amount": 20_000_000, "sales": 300_000_000 if good else 120_000_000, "score": 745, "papers": "Yes"}
    amount = max(1000, ((p["limit"] or 0) - owed(p)) // 4)
    stock = 2 * (owed(p) + amount)
    return {"amount": amount, "days": 60, "stock": stock, "old": stock // 20 if good else stock // 4, "score": 745 if good else 690, "seen": "Yes"}
