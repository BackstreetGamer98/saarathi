"""Who does what for a dealer.
  project and dealer finance officer   adds the dealer, asks for the limit and for each advance
  credit manager                       decides the limit and each advance
  senior head                          must also agree when a limit is broken or no circular covers it; restarts a stopped dealer
  CPC                                  pays the advance and records what is paid back"""
from __future__ import annotations

import uuid
from datetime import date

from saarathi import dealers as dl
from saarathi import explain as ex
from saarathi import property as pr
from saarathi import service as sv
from saarathi.signoff import Desk

MAY_STOP = ("projects", "credit", "senior")


def _is_open(p: dict, key: str) -> bool:
    state = (p["items"].get(key) or {}).get("state")
    if p["state"] == "rejected" or state in ("first", "cleared") and key == "advance" or state == "first":
        return False
    return key == "limit" or p["state"] == "approved" and dl.owed(p) < p["limit"]


def _cleared(p: dict, key: str, it: dict) -> None:
    if key == "limit":
        p["limit"], p["state"] = it["final"]["amount"], "approved"


def _rejected(p: dict, key: str, it: dict, user: dict) -> None:
    if key == "advance" or p["state"] == "approved":  # the dealer goes on with what was agreed before
        p["past"].append(p["items"].pop(key) | {"kind": key, "on": date.today().isoformat()})
    else:
        p["state"] = "rejected"


DESK = Desk("saarathi_dealers", "dealer", dl.KINDS, dl.filled_by, _is_open, dl.tidy, dl.figures, _cleared, _rejected)


def add(user: dict, data: dict) -> str:
    d, pid = pr.read_fields(dl.NEW, data), "D-" + uuid.uuid4().hex[:8].upper()
    p = {"id": pid, **d, "state": "new", "stopped": None, "limit": None, "items": {}, "advances": [], "past": [], "practice_days": 0}
    DESK.add(p)
    DESK.log(p, "ADDED", {"sells": d["sells"]}, user)
    return pid


async def pay(user: dict, pid: str, rev: int) -> None:
    p = DESK.load(pid)
    it = await DESK.before_paying(user, p, "advance", rev)
    p["advances"].append({"id": len(p["advances"]) + 1, "amount": it["final"]["amount"], "left": it["final"]["amount"], "paid_on": dl.today(p), "due": dl.today(p) + it["final"]["days"], "by": user["id"], "approved_by": [x for x in (it["decided_by"], it.get("second")) if x]})
    p["items"].pop("advance")
    DESK.save(p)
    DESK.log(p, "ADVANCE_PAID", {"amount": it["final"]["amount"]}, user)


def paid_back(user: dict, pid: str, rev: int, advance: int, amount: int) -> None:
    p = DESK.load(pid)
    a = next((a for a in p["advances"] if a["id"] == advance), None)
    if rev != p["rev"] or not a or not a["left"]:
        raise sv.Problem("That advance is not open. Reload and look again.")
    if not 0 < amount <= a["left"]:
        raise sv.Problem(f"Enter an amount up to {sv.inr(a['left'])}.", 422)
    a["left"] -= amount
    DESK.save(p)
    DESK.log(p, "ADVANCE_REPAID", {"advance": advance, "amount": amount, "left": a["left"]}, user)


def days_pass(user: dict, pid: str, days: int) -> None:
    """Practice only: lets days go by."""
    p = DESK.load(pid)
    p["practice_days"] += days
    DESK.save(p)
    DESK.log(p, "PRACTICE_DAYS", {"days": days}, user)


# ---------------------------------------------------------------- for the screens
def waiting_for(p: dict) -> list[str]:
    if p["state"] == "rejected":
        return []
    out = {"senior"} if p["stopped"] else set()
    for key in dl.KINDS:
        s = (p["items"].get(key) or {}).get("state")
        if s == "first":
            out.add("senior")
        elif s == "checked":
            out.add("credit")
        elif s == "waiting" or not s and key == "limit" and p["state"] == "new":
            out.add("projects")
        elif s == "cleared" and key == "advance" and not p["stopped"]:
            out.add("cpc")
    if dl.overdue(p):
        out.add("projects")
    return sorted(out)


def view(pid: str) -> dict:
    p = DESK.load(pid)
    now = dl.today(p)
    kinds = [{"key": k.key, "label": k.label, "about": ex.DEALER[k.key], "path": ex.path("projects", k.role, paid="Releases the money" if k.key == "advance" else ""), "role": k.role, "filled_by": "projects", "open": _is_open(p, k.key), "fields": [{"key": f, "label": text, "kind": t, "options": list(given)} for f, text, t, given in k.fields],
              "actions": [{"name": n, "label": text, "kind": how} for n, text, how in k.actions]} for k in dl.KINDS.values()]
    out = p | {"items": {k: it | {"action": next((t for n, t, _ in dl.KINDS[k].actions if n == it.get("action")), "")} for k, it in p["items"].items()}, "kinds": kinds, "owed": dl.owed(p), "free": (p["limit"] or 0) - dl.owed(p), "waiting_for": waiting_for(p),
                "advances": [a | {"days_left": a["due"] - now, "late": bool(a["left"]) and a["due"] < now} for a in p["advances"]], "new_fields": [{"key": k, "label": t, "kind": x, "options": list(o)} for k, t, x, o in dl.NEW]}
    late = dl.overdue(p)
    now, then = ("This dealer was not accepted.", "Nothing more happens here.") if p["state"] == "rejected" else (ex.end(f"This dealer is stopped. {p['stopped']['reason']}"), "No new advances. Only the senior credit head can restart it.") if p["stopped"] else (
        "An advance is overdue. The dealer can't get a new one until it is paid back.", "When it is paid back, the CPC team records it.") if late else ("The dealer has no limit yet.", "The finance officer asks for one and the credit manager decides.") if not p["limit"] else (
        f"The dealer owes {sv.inr(dl.owed(p))} of a {sv.inr(p['limit'])} limit.", "The dealer can ask for a new advance while part of the limit is free.")
    return out | {"story": ex.desk(out, out["waiting_for"], now, then, {"projects": "Ask the dealer to pay the overdue advance" if late else "Ask for a limit|limit", "cpc": "Release the money to the dealer|advance", "senior": "Restart the dealer, or leave it stopped"})}


def listing() -> list[dict]:
    rows = [DESK.load(i) for i in DESK.ids()]
    return [{k: p[k] for k in ("id", "name", "city", "sells", "state")} | {"stopped": bool(p["stopped"]), "owed": dl.owed(p), "late": bool(dl.overdue(p)), "waiting_for": waiting_for(p)} for p in rows]
