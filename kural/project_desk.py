"""Who does what on a builder's project.
  projects officer   adds the project, asks for the loan and for each payment
  legal officer      title, legal opinion and RERA; RERA again before later payments
  technical officer  certifies the work and what it is worth
  credit manager     decides the loan and each payment
  senior head        must also agree when a limit is broken or no circular covers it, and is the only one who can restart a stopped project
  CPC                records the payment"""
from __future__ import annotations

import json
import time
import uuid
from datetime import date

from config.db import get_db
from kural import projects as pj
from kural import property as pr
from kural import service as sv
from kural.property import HOLD
from workflow import ledger

WHO = {"projects": "project finance officer", "legal": "legal officer", "credit": "credit manager", "senior": "senior credit head", "technical": "technical officer", "cpc": "CPC team"}
MAY_STOP = ("projects", "legal", "technical", "credit", "senior")


def init() -> None:
    get_db().execute("CREATE TABLE IF NOT EXISTS kural_projects(id TEXT PRIMARY KEY, rev INTEGER NOT NULL, body TEXT NOT NULL)")


def load(pid: str) -> dict:
    r = get_db().execute("SELECT rev, body FROM kural_projects WHERE id=?", (pid,)).fetchone()
    if not r:
        raise sv.Problem("That project was not found.", 404)
    return json.loads(r["body"]) | {"rev": r["rev"]}


def _save(p: dict) -> None:
    """Saves only if nobody else changed the project since it was read."""
    cur = get_db().execute("UPDATE kural_projects SET rev=rev+1, body=? WHERE id=? AND rev=?", (json.dumps(p, ensure_ascii=False), p["id"], p["rev"]))
    if not cur.rowcount:
        raise sv.Problem("This project changed while you were looking at it. Reload and look again.")


def add(user: dict, data: dict) -> str:
    d = pr.read_fields(pj.NEW, data)
    if not d["flats"]:
        raise sv.Problem("Enter how many flats there are.", 422)
    pid = "P-" + uuid.uuid4().hex[:8].upper()
    p = {"id": pid, **d, "state": "new", "stopped": None, "limit": None, "items": {}, "paid": [], "past": [], "work": None, "at": time.time()}
    get_db().execute("INSERT INTO kural_projects(id, rev, body) VALUES(?,1,?)", (pid, json.dumps(p, ensure_ascii=False)))
    ledger.append(pid, "PROJECT_ADDED", {"flats": d["flats"]}, actor=user["id"])
    return pid


def _kind(key: str) -> pr.Check:
    if key not in pj.KINDS:
        raise sv.Problem("That check does not exist.", 404)
    return pj.KINDS[key]


def _is_open(p: dict, key: str) -> bool:
    state = (p["items"].get(key) or {}).get("state")
    if p["state"] in ("rejected", "finished") or state in ("first", "rejected"):
        return False
    if key == "payment":
        return p["state"] == "approved" and state != "cleared" and pj.left(p) > 0
    if key == "rera":
        return True  # looked at again before later payments
    return state != "cleared"


async def _judge(kind: pr.Check, data: dict, p: dict) -> dict:
    return await sv.judge(kind.app, kind.label, kind.domain, kind.needs, pj.figures(kind, data, p), kind.basics, kind.look)


def _same(a: dict, b: dict) -> bool:
    return all(a[k] == b[k] for k in ("issues", "hard", "not_covered"))


async def fill(user: dict, pid: str, key: str, data: dict) -> None:
    kind, p = _kind(key), load(pid)
    if user["role"] != pj.filled_by(kind):
        raise sv.Problem(f"The {WHO[pj.filled_by(kind)]} fills this in.", 403)
    if not _is_open(p, key):
        raise sv.Problem("This is closed, or not possible yet.")
    data = pj.tidy(kind, data, p)
    result = await _judge(kind, data, p)
    p["items"][key] = {"state": "checked", "data": data, "result": result, "by": user["id"]}
    _save(p)
    ledger.append(pid, f"PROJECT_{key.upper()}_CHECKED", {"status": result["status"], "problems": [i["what"] for i in result["issues"]] + result["hard"], "not_covered": result["not_covered"]}, actor=user["id"])


async def decide(user: dict, pid: str, key: str, action: str, rev: int, reason: str, value: int | None) -> None:
    kind, p, reason = _kind(key), load(pid), " ".join(reason.split())[:400]
    it = p["items"].get(key) or {}
    if rev != p["rev"] or it.get("state") not in ("checked", "first"):
        raise sv.Problem("This project changed while you were looking at it. Reload and look again.")
    turn = "senior" if it["state"] == "first" else kind.role
    if user["role"] != turn:
        raise sv.Problem(f"This is waiting for the {WHO[turn]}.", 403)

    if it["state"] == "first":
        if action == "SEND_BACK":
            if not reason:
                raise sv.Problem("Write a short reason first.", 422)
            p["items"][key] = it | {"state": "waiting", "reason": reason, "decided_by": user["id"]}
            _save(p)
            ledger.append(pid, f"PROJECT_{key.upper()}_SENT_BACK", {"reason": reason}, actor=user["id"])
            return
        if action != "AGREE":
            raise sv.Problem("Agree, or send it back.", 422)
        result = await _judge(kind, it["final"], p)
        if not _same(result, it["final_result"]):
            p["items"][key] = it | {"state": "checked", "result": await _judge(kind, it["data"], p)}
            _save(p)
            raise sv.Problem("The result is different now, because a circular or a date changed. It went back to be decided again.")
        _clear(user, p, key, it | {"second": user["id"]})
        return

    how = next((k for n, _, k in kind.actions if n == action), None)
    if not how:
        raise sv.Problem("Choose one of the listed answers.", 422)
    again = await _judge(kind, it["data"], p)
    if not _same(again, it["result"]):
        p["items"][key] = it | {"result": again}
        _save(p)
        raise sv.Problem("The result is different now, because the project, a circular or a date changed. Look at it again.")
    final = it["data"]
    if how == "value":
        if not value or not 1000 <= value < final["amount"]:
            raise sv.Problem(f"Enter an amount below {sv.inr(final['amount'])}.", 422)
        final = final | {"amount": value}
    result = await _judge(kind, final, p)
    outside = bool(result["issues"] or result["not_covered"])
    if not reason and (how != "approve" or outside or result["look"]):
        raise sv.Problem("Write the conditions first." if how == "conditions" else "Write a short reason first.", 422)
    new = it | {"action": action, "reason": reason, "decided_by": user["id"], "final": final, "final_result": result}
    if how in (HOLD, "reject"):
        p["items"][key] = new | {"state": "waiting" if how == HOLD else "rejected"}
        if how == "reject":
            if key == "payment":  # the project goes on; the next payment is a new request
                p["past"].append(p["items"].pop(key) | {"kind": key, "on": date.today().isoformat()})
            elif p["state"] == "approved":  # RERA failed on a running project
                p["stopped"] = {"by": user["id"], "reason": reason, "on": date.today().isoformat()}
                p["items"][key] |= {"state": "waiting"}
            elif key != "loan":  # turning down the loan does not turn down the project: people can still buy flats in it
                p["state"] = "rejected"
        _save(p)
        ledger.append(pid, f"PROJECT_{key.upper()}_{'WAITING' if how == HOLD else 'REJECTED'}", {"action": action, "reason": reason}, actor=user["id"])
        return
    if result["hard"]:
        raise sv.Problem("This can't be approved. Not met: " + "; ".join(result["hard"]) + ".")
    if outside:
        p["items"][key] = new | {"state": "first"}
        _save(p)
        ledger.append(pid, f"PROJECT_{key.upper()}_FIRST_SIGNATURE", {"action": action, "reason": reason}, actor=user["id"])
        return
    _clear(user, p, key, new)


def _clear(user: dict, p: dict, key: str, it: dict) -> None:
    p["items"][key] = it | {"state": "cleared", "on": date.today().isoformat()}
    if key == "loan":
        p["limit"], p["state"] = it["final"]["amount"], "approved"
    _save(p)
    ledger.append(p["id"], f"PROJECT_{key.upper()}_CLEARED", {"action": it["action"], "amount": it["final"].get("amount"), "second": it.get("second")}, actor=user["id"])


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
    it = p["items"].get("payment") or {}
    if rev != p["rev"] or it.get("state") != "cleared":
        raise sv.Problem("There is no approved payment to release. Reload and look again.")
    if user["id"] in (it["by"], it["decided_by"], it.get("second"), (p["work"] or {}).get("by")):
        raise sv.Problem("Someone who asked for, certified or approved this payment can't also release it.", 403)
    now = await _judge(pj.KINDS["payment"], it["final"], p)
    if now["hard"] or not _same(now, it["final_result"]):  # the project was stopped, RERA lapsed or a rule changed since it was signed
        p["items"]["payment"] = it | {"state": "checked", "result": await _judge(pj.KINDS["payment"], it["data"], p)}
        _save(p)
        raise sv.Problem("Something changed after this was approved, so it went back to the credit manager.")
    p["paid"].append({"amount": it["final"]["amount"], "on": date.today().isoformat(), "by": user["id"], "approved_by": [x for x in (it["decided_by"], it.get("second")) if x], "work": p["work"]["done"]})
    p["items"].pop("payment")
    if not pj.left(p):
        p["state"] = "finished"
    _save(p)
    ledger.append(pid, "PROJECT_PAYMENT_RELEASED", {"amount": p["paid"][-1]["amount"]}, actor=user["id"])


def stop(user: dict, pid: str, reason: str) -> None:
    p, reason = load(pid), " ".join(reason.split())[:400]
    if p["stopped"]:
        raise sv.Problem("This project is already stopped.")
    if not reason:
        raise sv.Problem("Write a short reason first.", 422)
    p["stopped"] = {"by": user["id"], "reason": reason, "on": date.today().isoformat()}
    _save(p)
    ledger.append(pid, "PROJECT_STOPPED", {"reason": reason}, actor=user["id"])


def restart(user: dict, pid: str, reason: str) -> None:
    p, reason = load(pid), " ".join(reason.split())[:400]
    if not p["stopped"]:
        raise sv.Problem("This project is not stopped.")
    if p["stopped"]["by"] == user["id"]:
        raise sv.Problem("Someone else must agree to restart a project you stopped.", 403)
    if not reason:
        raise sv.Problem("Write a short reason first.", 422)
    if not pj.rera_ok(p):
        raise sv.Problem("RERA must be cleared before the project can restart.")
    p["stopped"] = None
    _save(p)
    ledger.append(pid, "PROJECT_RESTARTED", {"reason": reason}, actor=user["id"])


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
    kinds = [{"key": k.key, "label": k.label, "role": k.role, "filled_by": pj.filled_by(k), "open": _is_open(p, k.key),
              "fields": [{"key": f, "label": text, "kind": t, "options": pr.choices(k, f, given, pj.LOANS["home"])} for f, text, t, given in k.fields], "actions": [{"name": n, "label": text, "kind": how} for n, text, how in k.actions]} for k in pj.KINDS.values()]
    items = {k: it | {"action": next((t for n, t, _ in pj.KINDS[k].actions if n == it.get("action")), "")} for k, it in p["items"].items()}
    return p | {"items": items, "kinds": kinds, "released": pj.released(p), "left": pj.left(p), "most_now": min(pj.most_now(p), max(0, pj.left(p))), "waiting_for": waiting_for(p), "work_fields": [{"key": k, "label": t, "kind": x} for k, t, x, _ in pj.WORK], "homes": _homes(pid)}


def _homes(pid: str) -> list[dict]:
    return [{"case_id": r["case_id"], "name": r["applicant_name"]} for r in get_db().execute("SELECT case_id, applicant_name FROM cases WHERE json_extract(stage_meta, '$.project')=?", (pid,))]


def listing() -> list[dict]:
    out = []
    for r in get_db().execute("SELECT id FROM kural_projects ORDER BY rowid DESC LIMIT 200"):
        p = load(r["id"])
        out.append({k: p[k] for k in ("id", "name", "builder", "city", "state")} | {"stopped": bool(p["stopped"]), "waiting_for": waiting_for(p), "ready": usable(p)})
    return out


def usable(p: dict) -> bool:
    """Can home loans rely on this project?"""
    return p["state"] in ("new", "approved", "finished") and not p["stopped"] and all((p["items"].get(k) or {}).get("state") == "cleared" for k in pj.LEGAL)
