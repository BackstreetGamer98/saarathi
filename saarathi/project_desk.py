"""Who does what on a builder's project.
  projects officer   adds the project, asks for the loan and for each payment
  legal officer      title, legal opinion and RERA; RERA again before later payments
  technical officer  certifies the work and what it is worth
  credit manager     decides the loan and each payment
  senior head        must also agree when a limit is broken or no circular covers it, and is the only one who can restart a stopped project
  CPC                records the payment"""
from __future__ import annotations

import time
import uuid
from datetime import date

from config.db import get_db
from saarathi import explain as ex
from saarathi import projects as pj
from saarathi import property as pr
from saarathi import service as sv
from saarathi.signoff import Desk
from workflow import ledger

MAY_STOP = ("projects", "legal", "technical", "credit", "senior")


def _is_open(p: dict, key: str) -> bool:
    state = (p["items"].get(key) or {}).get("state")
    if p["state"] in ("rejected", "finished") or state in ("first", "rejected"):
        return False
    if key == "payment":
        return p["state"] == "approved" and state != "cleared" and pj.left(p) > 0
    if key == "rera":
        return True  # looked at again before later payments
    return state != "cleared"


def _cleared(p: dict, key: str, it: dict) -> None:
    if key == "loan":
        p["limit"], p["state"] = it["final"]["amount"], "approved"


def _rejected(p: dict, key: str, it: dict, user: dict) -> None:
    if key == "payment":  # the project goes on; the next payment is a new request
        p["past"].append(p["items"].pop(key) | {"kind": key, "on": date.today().isoformat()})
    elif p["state"] == "approved":  # RERA failed on a running project
        p["stopped"] = {"by": user["id"], "reason": it["reason"], "on": date.today().isoformat()}
        it["state"] = "waiting"
    elif key != "loan":  # turning down the loan does not turn down the project: people can still buy flats in it
        p["state"] = "rejected"


DESK = Desk("saarathi_projects", "project", pj.KINDS, pj.filled_by, _is_open, pj.tidy, pj.figures, _cleared, _rejected)
init, load, _save, _kind, fill, decide, stop = DESK.init, DESK.load, DESK.save, DESK.kind, DESK.fill, DESK.decide, DESK.stop


def add(user: dict, data: dict) -> str:
    d = pr.read_fields(pj.NEW, data)
    if not d["flats"]:
        raise sv.Problem("Enter how many flats there are.", 422)
    pid = "P-" + uuid.uuid4().hex[:8].upper()
    DESK.add({"id": pid, **d, "state": "new", "stopped": None, "limit": None, "items": {}, "paid": [], "past": [], "work": None, "at": time.time()})
    ledger.append(pid, "PROJECT_ADDED", {"flats": d["flats"]}, actor=user["id"])
    return pid


async def certify(user: dict, pid: str, data: dict) -> None:
    p, d = load(pid), pr.read_fields(pj.WORK, data)
    if p["state"] not in ("new", "approved"):
        raise sv.Problem("This project is closed.")
    if d["done"] > 100 or p["work"] and d["done"] < p["work"]["done"]:
        raise sv.Problem(f"The work done is between {p['work']['done'] if p['work'] else 0} and 100 percent.", 422)
    age = (date.today() - date.fromisoformat(d["visited"])).days
    result = await sv.judge("TECH_VALUATION", "Site visit", "valuation", ("max_site_visit_days",), {"site_visit_age_days": age})
    if result["issues"] or result["not_covered"]:
        raise sv.Problem("Visit the site again. " + (result["issues"][0]["rule"] + " " + result["issues"][0]["circular"] if result["issues"] else "No circular says how old a visit may be."))
    p["work"] = d | {"by": user["id"], "at": time.time()}
    _save(p)
    ledger.append(pid, "PROJECT_WORK_CERTIFIED", {"work_done_pct": d["done"], "value": d["value"]}, actor=user["id"])


async def release(user: dict, pid: str, rev: int) -> None:
    p = load(pid)
    it = await DESK.before_paying(user, p, "payment", rev, ((p["work"] or {}).get("by"),))
    p["paid"].append({"amount": it["final"]["amount"], "on": date.today().isoformat(), "by": user["id"], "approved_by": [x for x in (it["decided_by"], it.get("second")) if x], "work": p["work"]["done"]})
    p["items"].pop("payment")
    if not pj.left(p):
        p["state"] = "finished"
    _save(p)
    ledger.append(pid, "PROJECT_PAYMENT_RELEASED", {"amount": p["paid"][-1]["amount"]}, actor=user["id"])


def restart(user: dict, pid: str, reason: str) -> None:
    def check(p: dict) -> None:
        if not pj.rera_ok(p):
            raise sv.Problem("RERA must be cleared before the project can restart.")
    DESK.restart(user, pid, reason, check)


# ---------------------------------------------------------------- for the screens and for home loans
def waiting_for(p: dict) -> list[str]:
    if p["state"] in ("rejected", "finished"):
        return []
    out = set()
    for key, kind in pj.KINDS.items():
        it = p["items"].get(key) or {}
        s = it.get("state")
        if s == "first":
            out.add("senior")
        elif s == "checked":
            out.add(kind.role)
        elif s == "waiting" or not s and key in pj.LEGAL:
            out.add(pj.filled_by(kind))
        elif s == "cleared" and key == "payment":
            out.add("cpc")
    if p["stopped"]:
        return sorted(out & {"legal"} | {"senior"})
    if not (p["items"].get("loan") or {}).get("state") and all((p["items"].get(k) or {}).get("state") == "cleared" for k in pj.LEGAL):
        out.add("projects")
    if p["state"] == "approved" and not p["items"].get("payment"):
        out.add("projects" if pj.most_now(p) else "technical")  # ask for a payment, or certify more work first
    return sorted(out)


def view(pid: str) -> dict:
    p = load(pid)
    kinds = [{"key": k.key, "label": k.label, "about": ex.PROJECT[k.key], "path": ex.path(pj.filled_by(k), k.role, paid="Releases the money" if k.key == "payment" else ""), "role": k.role, "filled_by": pj.filled_by(k), "open": _is_open(p, k.key),
              "fields": [{"key": f, "label": text, "kind": t, "options": pr.choices(k, f, given, pj.LOANS["home"])} for f, text, t, given in k.fields], "actions": [{"name": n, "label": text, "kind": how} for n, text, how in k.actions]} for k in pj.KINDS.values()]
    items = {k: it | {"action": next((t for n, t, _ in pj.KINDS[k].actions if n == it.get("action")), "")} for k, it in p["items"].items()}
    out = p | {"items": items, "kinds": kinds, "released": pj.released(p), "left": pj.left(p), "most_now": min(pj.most_now(p), max(0, pj.left(p))), "waiting_for": waiting_for(p), "work_fields": [{"key": k, "label": t, "kind": x} for k, t, x, _ in pj.WORK], "homes": _homes(pid)}
    ready = all((p["items"].get(k) or {}).get("state") == "cleared" for k in pj.LEGAL)
    now, then = {"rejected": ("This project was not accepted.", "Home loans for flats here can't use its checks."), "finished": ("The whole project loan has been paid out.", "Nothing more happens here.")}.get(p["state"]) or (
        (ex.end(f"This project is stopped. {p['stopped']['reason']}"), "Only the senior credit head can restart it. Until then nothing is paid, here or on its home loans.") if p["stopped"]
        else ("The land papers and RERA must be cleared before the builder can be paid.", "After that the finance officer asks for the project loan.") if not ready
        else (f"{sv.inr(pj.released(p))} of {sv.inr(p['limit'])} has been paid. {p['work']['done'] if p['work'] else 0}% of the building is certified.", "Each payment waits for more certified work.") if p["state"] == "approved"
        else ("The legal checks are done. The project loan is next.", "Once it is approved, the builder is paid as the building goes up."))
    return out | {"story": ex.desk(out, out["waiting_for"], now, then, {"technical": "Visit the site and certify the building work|work", "projects": "Ask for the next payment|payment" if p["state"] == "approved" else "Ask for the project loan|loan", "cpc": "Release the money to the builder|payment", "senior": "Restart the project, or leave it stopped"})}


def _homes(pid: str) -> list[dict]:
    return [{"case_id": r["case_id"], "name": r["applicant_name"]} for r in get_db().execute("SELECT case_id, applicant_name FROM cases WHERE json_extract(stage_meta, '$.project')=?", (pid,))]


def listing() -> list[dict]:
    out = []
    for pid in DESK.ids():
        p = load(pid)
        out.append({k: p[k] for k in ("id", "name", "builder", "city", "state")} | {"stopped": bool(p["stopped"]), "waiting_for": waiting_for(p), "ready": usable(p)})
    return out


def usable(p: dict) -> bool:
    """Can home loans rely on this project?"""
    return p["state"] in ("new", "approved", "finished") and not p["stopped"] and all((p["items"].get(k) or {}).get("state") == "cleared" for k in pj.LEGAL)
