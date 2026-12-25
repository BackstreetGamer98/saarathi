"""Builder projects, from Decision Command's APF project finance app: what is checked, the sums and the rules.
Who does it, and what happens next, is in project_desk.py. The limits come from circulars. Title, opinion and RERA use the same checks as a home loan."""
from __future__ import annotations

from dataclasses import replace
from datetime import date

from saarathi import property as pr
from saarathi.loans import LOANS
from saarathi.property import HOLD, YN, Check, read_fields

LEGAL = ("title", "opinion", "rera")
NEW = (("name", "Project name", "text", ()), ("builder", "Builder", "text", ()), ("city", "Town or city", "text", ()), ("flats", "Number of flats", "count", ()))
KINDS = {k: replace(pr.CHECKS[k], actions=tuple(a for a in pr.CHECKS[k].actions if a[2] != "conditions")) for k in LEGAL} | {k.key: k for k in [
    Check("loan", "Project loan", "credit", "APF_TRANCHE", "builder_project",
          (("amount", "Loan the builder asks for", "money", ()), ("value", "Value of the project when finished", "money", ()), ("done", "Projects this builder has finished", "count", ()), ("escrow", "Buyers' money goes into the project's RERA account", "choice", YN)),
          ("max_project_ltv", "min_builder_projects"), (("The title, legal opinion and RERA are cleared", "legal_ok"), ("Buyers' money goes into the project's RERA account", "escrow_ok"), ("The project is not stopped", "running")), (),
          (("APPROVE_AS_APPLIED", "Approve the loan asked for", "approve"), ("APPROVE_LOWER", "Approve a smaller loan", "value"), ("HOLD", "Ask for more", HOLD), ("REJECT", "Decline the project loan", "reject"))),
    Check("payment", "Payment to the builder", "credit", "APF_TRANCHE", "builder_project",
          (("amount", "Amount asked for", "money", ()), ("sold", "Flats sold so far", "count", ()), ("balance", "Money in the RERA account now", "money0", ()), ("coming", "Still to come from buyers", "money0", ()), ("paid", "Interest on the project loan is paid up to date", "choice", YN)),
          ("max_project_ltv", "min_presales_pct", "min_escrow_cover", "max_rera_check_days"),
          (("The work done covers all the money paid out", "work_covers"), ("RERA is in order", "rera_valid"), ("Interest is paid up to date", "interest_ok"), ("The project is not stopped", "running")), (),
          (("RELEASE_FULL_TRANCHE", "Approve the full amount", "approve"), ("RELEASE_PARTIAL_TRANCHE", "Approve a smaller amount", "value"), ("HOLD_PENDING_PROGRESS_CERT", "Wait for more work to be certified", HOLD), ("REJECT_RELEASE", "Decline this payment", "reject"))),
]}
WORK = (("done", "Work done (%)", "number", ()), ("value", "Value of the land and the work so far", "money", ()), ("visited", "Date of the site visit", "date", ()))


def filled_by(kind: Check) -> str:
    return "projects" if kind.key in ("loan", "payment") else kind.role


def tidy(kind: Check, data: dict, p: dict) -> dict:
    if kind.key in LEGAL:
        return pr.tidy(kind, data, LOANS["home"])  # a builder's project always needs RERA, like a new home
    out = read_fields(kind.fields, data)
    if kind.key == "loan" and out["amount"] >= out["value"]:
        raise ValueError("The loan can't be as much as the whole project.")
    if kind.key == "payment":
        if out["sold"] > p["flats"]:
            raise ValueError(f"This project has only {p['flats']} flats.")
        if out["amount"] > left(p):
            raise ValueError(f"Only ₹{left(p):,} of the project loan is left.")
    return out


def released(p: dict) -> int:
    return sum(x["amount"] for x in p["paid"])


def left(p: dict) -> int:
    return (p["limit"] or 0) - released(p)


def rera_ok(p: dict) -> bool:
    return (p["items"].get("rera") or {}).get("state") == "cleared"


def figures(kind: Check, d: dict, p: dict) -> dict:
    """The numbers the rules look at. Names follow Decision Command where it has the same figure."""
    if kind.key in LEGAL:
        return pr.figures(kind, d)
    if kind.key == "loan":
        return {"project_ltv": round(100 * d["amount"] / d["value"], 1), "builder_projects": d["done"], "legal_ok": all((p["items"].get(k) or {}).get("state") == "cleared" for k in LEGAL), "escrow_ok": d["escrow"] == "Yes", "running": not p["stopped"]}
    after, work = released(p) + d["amount"], p["work"]
    out = {"presales_pct": round(100 * d["sold"] / p["flats"], 1), "escrow_cover": round((d["balance"] + d["coming"]) / after, 2), "rera_valid": rera_ok(p), "interest_ok": d["paid"] == "Yes", "running": not p["stopped"],
           "work_covers": bool(work) and 100 * after / p["limit"] <= work["done"]}
    if work:
        out["project_ltv"] = round(100 * after / work["value"], 1)
    if rera_ok(p):
        out["rera_age_days"] = (date.today() - date.fromisoformat(p["items"]["rera"]["on"])).days
    return out


def most_now(p: dict) -> int:
    """The most the certified work allows today."""
    return max(0, int(p["limit"] * p["work"]["done"] / 100) - released(p)) if p["limit"] and p["work"] else 0


def practice(kind: str, p: dict, good: bool) -> dict:
    if kind in LEGAL:
        return pr.practice(pr.CHECKS[kind], {"fields": {"asset_value": {"value": 1}}}, good)
    if kind == "loan":
        return {"amount": 300_000_000, "value": 600_000_000 if good else 420_000_000, "done": 6 if good else 1, "escrow": "Yes"}
    if kind == "work":
        done = min(100, ((p["work"] or {}).get("done") or 0) + 30)
        return {"done": done, "value": 100_000_000 + 5_000_000 * done, "visited": date.today().isoformat()}
    amount = max(1000, most_now(p))
    return {"amount": amount, "sold": p["flats"] * (3 if good else 1) // 5, "balance": 60_000_000 if good else 5_000_000, "coming": 2 * (released(p) + amount) if good else 0, "paid": "Yes"}
