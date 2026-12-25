"""Who does the checks on a loan case, and what each answer leads to.
  field officer      the customer's identity before approval; fixes a file that is sent back
  CPC                checks the file before the money is released
  legal officer      title, legal opinion and RERA before approval; the mortgage after it
  technical officer  valuation before approval; certifies each stage of building work
  senior head        must also agree when a limit is broken or no circular covers it
Nothing here approves a loan or releases money. service.py asks this file what is still missing before it does either."""
from __future__ import annotations

import json
import time
from datetime import date

from config.db import get_db, locked
from saarathi import explain as ex
from saarathi import property as pr
from saarathi import service as sv
from saarathi import store
from workflow import ledger
from workflow import state_machine as sm


def _meta(c: dict, check: pr.Check) -> dict:
    return c["stage_meta"].get(f"check_{check.key}") or {}


def left(c: dict, s: dict) -> list[pr.Check]:
    """Checks that must be cleared before anyone can approve."""
    return [k for k in pr.needed(sv.loan_of(s), s) if k.before_approval and _meta(c, k).get("state") != "cleared"]


def before_release(c: dict, s: dict) -> list[pr.Check]:
    """Checks that must be cleared before any money goes out."""
    return [k for k in pr.needed(sv.loan_of(s), s) if not k.before_approval and _meta(c, k).get("state") != "cleared" and not (k.key == "mortgage" and s["loan"] in pr.LAST_AT_LENDER)]


def _is_open(c: dict, s: dict, check: pr.Check) -> bool:
    if _meta(c, check).get("state") in ("cleared", "rejected"):
        return False
    if check.before_approval:
        return not c["committed"]
    if check.key == "mortgage" and s["loan"] in pr.LAST_AT_LENDER:
        return sv.stage(c) == "released"
    return sv.stage(c) in ("terms", "final")


def _turn(c: dict, k: pr.Check) -> str:
    state = _meta(c, k).get("state")
    return "senior" if state == "first" else "officer" if k.key == "file" and state == "waiting" else k.role


def waiting_for(c: dict, s: dict) -> list[str]:
    """Roles with something to do on these checks now."""
    out = {_turn(c, k) for k in pr.needed(sv.loan_of(s), s) if _is_open(c, s, k)}
    part = None if c["stage_meta"].get("project") else next((p for p in parts(c, s) if not p["paid"]), None)
    if part and not part["ready"] and sv.stage(c) in ("final", "building"):
        out.add("technical")
    return sorted(out)


def _sent_back(officer: str) -> int:
    """Files sent back to this field officer in the last 30 days."""
    return get_db().execute("SELECT COUNT(*) AS n FROM audit_ledger a JOIN saarathi_sessions k ON k.case_id=a.case_id WHERE a.event_type='FILE_WAITING' AND a.ts>? AND k.officer=?", (time.time() - 30 * 86400, officer)).fetchone()["n"]


async def _judge(check: pr.Check, data: dict, s: dict | None = None) -> dict:
    if check.key == "file" and s:
        amount = sm.get_case(s["case_id"], include_docs=False)["committed"]["downstream"]["sanction_letter_summary"]["sanctioned_amount"]
        data = data | {"returned": _sent_back(s["officer"]), "lakh": round(amount / 100_000, 2)}
    result = await sv.judge(check.app, check.label, check.domain, check.needs, pr.figures(check, data), check.basics, check.look)
    if data.get("state", "").startswith("Not needed"):
        result["look"].append("RERA is not needed for this property")
    result["two"] = pr.always_two(check, data)
    if result["two"]:
        result["look"].append(result["two"])
    if data.get("listed") == "Yes":
        result["look"].append("Tell the compliance team. Do not tell the customer why")
    return result


def _find(user: dict, case_id: str, key: str) -> tuple[dict, dict, pr.Check]:
    c, s = sv._case(case_id)
    check = next((k for k in pr.needed(sv.loan_of(s), s) if k.key == key), None)
    if not check:
        raise sv.Problem("This loan does not need that check.", 404)
    if check.role == "officer" and user["role"] == "officer" and user["id"] != s["officer"]:
        raise sv.Problem("The field officer who met the customer does this check.", 403)
    if user["role"] not in (check.role, "senior"):
        raise sv.Problem(f"The {pr.PEOPLE[check.role]} does this check.", 403)
    if not _is_open(c, s, check):
        raise sv.Problem("This check is closed." if _meta(c, check).get("state") in ("cleared", "rejected") or check.before_approval else "This is checked after the loan is approved.")
    return c, s, check


async def save(user: dict, case_id: str, key: str, data: dict) -> None:
    c, s, check = _find(user, case_id, key)
    if user["role"] != check.role:
        raise sv.Problem(f"The {pr.PEOPLE[check.role]} fills this in.", 403)
    data = pr.tidy(check, data, sv.loan_of(s), s)
    if _turn(c, check) != user["role"]:
        raise sv.Problem("The field officer has to fix this file first." if key == "file" else "This is waiting for the senior credit head.")
    result = await _judge(check, data, s)
    c, s, check = _find(user, case_id, key)  # it may have been closed while the circulars were read
    sm.set_meta(case_id, {f"check_{key}": {"state": "checked", "data": data, "result": result, "rev": _meta(c, check).get("rev", 0) + 1, "by": user["id"]}})
    ledger.append(case_id, f"{key.upper()}_CHECKED", {"status": result["status"], "problems": [i["what"] for i in result["issues"]] + result["hard"], "not_covered": result["not_covered"]}, actor=user["id"])


async def decide(user: dict, case_id: str, key: str, action: str, rev: int, reason: str, value: int | None) -> None:
    c, s, check = _find(user, case_id, key)
    old, reason = _meta(c, check), " ".join(reason.split())[:400]
    if rev != old.get("rev") or old.get("state") not in ("checked", "first"):
        raise sv.Problem("This check changed while you were looking at it. Reload and look again.")
    result = await _judge(check, old["data"], s)  # circulars or dates may have moved on since it was filled in
    c, s, check = _find(user, case_id, key)
    if _meta(c, check) != old:
        raise sv.Problem("This check changed while you were looking at it. Reload and look again.")
    if (result["issues"], result["hard"], result["not_covered"]) != (old["result"]["issues"], old["result"]["hard"], old["result"]["not_covered"]):
        sm.set_meta(case_id, {f"check_{key}": old | {"state": "checked", "result": result, "rev": rev + 1}})
        raise sv.Problem("The result is different now, because a circular or a date changed. Look at it again.")

    if old["state"] == "first":
        if user["role"] != "senior":
            raise sv.Problem("This check is waiting for the senior credit head.", 403)
        if action == "SEND_BACK":
            if not reason:
                raise sv.Problem("Write a short reason first.", 422)
            sm.set_meta(case_id, {f"check_{key}": old | {"state": "waiting", "reason": reason, "decided_by": user["id"]}})
            ledger.append(case_id, f"{key.upper()}_SENT_BACK", {"reason": reason}, actor=user["id"])
            return
        if action != "AGREE":
            raise sv.Problem("Agree, or send it back.", 422)
        await _clear(user, case_id, s, check, old | {"second": user["id"]})
        return

    if user["role"] != check.role:
        raise sv.Problem(f"The {pr.PEOPLE[check.role]} decides first.", 403)
    kind = next((k for name, _, k in check.actions if name == action), None)
    if not kind:
        raise sv.Problem("Choose one of the listed answers.", 422)
    if not reason and (kind != "approve" or result["issues"] or result["not_covered"] or result["look"]):
        raise sv.Problem("Write the conditions first." if kind == "conditions" else "Write a short reason first.", 422)
    new = old | {"action": action, "reason": reason, "decided_by": user["id"], "conditions": reason if kind == "conditions" else ""}
    if kind in (pr.HOLD, "reject"):
        sm.set_meta(case_id, {f"check_{key}": new | {"state": "waiting" if kind == pr.HOLD else "rejected"}})
        ledger.append(case_id, f"{key.upper()}_{'WAITING' if kind == pr.HOLD else 'REJECTED'}", {"action": action, "reason": reason}, actor=user["id"])
        return
    if result["hard"]:
        raise sv.Problem("This can't be cleared: " + "; ".join(result["hard"]).lower() + " is not met.")
    if check.key == "valuation":
        low = min(old["data"]["first"], old["data"]["second"])
        if kind == "value" and not (value and 1000 <= value < low):
            raise sv.Problem(f"Enter a value below {sv.inr(low)}.", 422)
        new["accepted"] = value if kind == "value" else low
    if result["issues"] or result["not_covered"] or result["two"]:  # outside policy, no circular, or serious in itself: two people
        sm.set_meta(case_id, {f"check_{key}": new | {"state": "first"}})
        ledger.append(case_id, f"{key.upper()}_FIRST_SIGNATURE", {"action": action, "reason": reason}, actor=user["id"])
        return
    await _clear(user, case_id, s, check, new)


async def _clear(user: dict, case_id: str, s: dict, check: pr.Check, new: dict) -> None:
    sm.set_meta(case_id, {f"check_{check.key}": new | {"state": "cleared"}})
    ledger.append(case_id, f"{check.key.upper()}_CLEARED", {"action": new["action"], "accepted_value": new.get("accepted"), "second": new.get("second")}, actor=user["id"])
    if check.key == "valuation":  # the loan is measured against what the property is worth, not what we were told
        s["valued"] = new["accepted"]
        store.save(s)
        with locked() as db:
            db.execute("UPDATE cases SET base_attrs=? WHERE case_id=? AND committed IS NULL", (json.dumps(sv.attributes(s), default=str), case_id))
        await sm.run_pipeline(case_id, force=True)


def fixed(user: dict, case_id: str) -> None:
    """The field officer put right what the CPC team found in the file."""
    c, s = sv._case(case_id)
    m = c["stage_meta"].get("check_file") or {}
    if user["id"] != s["officer"] or m.get("state") != "waiting":
        raise sv.Problem("This file was not sent back to you.")
    sm.set_meta(case_id, {"check_file": {"state": "todo", "rev": m["rev"] + 1, "reason": m["reason"], "decided_by": m["decided_by"]}})
    ledger.append(case_id, "FILE_FIXED", {}, actor=user["id"])


# ---------------------------------------------------------------- a flat in a builder's project
def pd():
    from saarathi import project_desk  # it builds on service.py, so it is loaded when first needed
    return project_desk


def can_link(c: dict, s: dict) -> bool:
    return not c["committed"] and s["loan"] in ("home", "affordable") and any(k.key == "rera" for k in pr.needed(sv.loan_of(s), s)) and not c["stage_meta"].get("project")


async def use_project(user: dict, case_id: str, pid: str) -> None:
    """Uses the project's title, opinion and RERA details for one home loan. They are checked again, as they stand today."""
    c, s = sv._case(case_id)
    p, loan = pd().load(pid), sv.loan_of(s)
    if not can_link(c, s):
        raise sv.Problem("This loan can't be linked to a project now.")
    if not pd().usable(p):
        raise sv.Problem("Home loans can't use this project now, because it is stopped or not fully checked.")
    new = {}
    for k in pr.needed(loan, s):
        if k.key in ("title", "opinion", "rera") and _is_open(c, s, k) and _meta(c, k).get("state") != "first":
            data = pr.tidy(k, p["items"][k.key]["data"], loan)
            result = await _judge(k, data)
            new[f"check_{k.key}"] = {"state": "checked", "data": data, "result": result, "rev": _meta(c, k).get("rev", 0) + 1, "by": user["id"]}
            if result["status"] == "pass" and not result["look"]:
                new[f"check_{k.key}"] |= {"state": "cleared", "action": k.actions[0][0], "reason": f"From the project {p['name']}.", "decided_by": user["id"], "conditions": ""}
    c, s = sv._case(case_id)
    if not can_link(c, s) or not pd().usable(pd().load(pid)):
        raise sv.Problem("Something changed while this was checked. Try again.")
    sm.set_meta(case_id, new | {"project": pid, "project_stages": not p["work"] or p["work"]["done"] < 100})
    ledger.append(case_id, "PROJECT_LINKED", {"project": pid, "cleared": [k for k, v in new.items() if v["state"] == "cleared"]}, actor=user["id"])


def project_problem(c: dict) -> str:
    """Why the builder's project stops this loan, if it does."""
    pid = c["stage_meta"].get("project")
    if not pid:
        return ""
    p = pd().load(pid)
    return "" if pd().usable(p) else f"The builder's project {p['name']} is stopped or being checked again, so this loan can't go ahead now."


# ---------------------------------------------------------------- building in stages
def parts(c: dict, s: dict) -> list[dict]:
    if not c["committed"] or not (pr.in_stages(sv.loan_of(s), s) or c["stage_meta"].get("project_stages")) or sv.stage(c) == "rejected":
        return []
    built = pd().load(c["stage_meta"]["project"])["work"] if c["stage_meta"].get("project_stages") else None  # a flat goes up with its building
    amount, out, done, given = c["committed"]["downstream"]["sanction_letter_summary"]["sanctioned_amount"], [], 0, 0
    for i, (name, share) in enumerate(pr.STAGES):
        done += share
        pay = round(amount * done / 100) - given  # the last part takes up any rounding
        given += pay
        cert = built if c["stage_meta"].get("project_stages") else c["stage_meta"].get(f"part_{i}_work")
        out.append({"part": i, "name": name, "amount": pay, "work_needed": done, "work": cert, "ready": bool(cert and cert["done"] >= done), "paid": c["stage_meta"].get(f"part_{i}_paid")})
    return out


def certify(user: dict, case_id: str, part: int, done: int, visited: str) -> None:
    c, s = sv._case(case_id)
    if sv.stage(c) not in ("final", "building"):
        raise sv.Problem("Building work is certified after the loan is approved and the terms are read.")
    if c["stage_meta"].get("project_stages"):
        raise sv.Problem("The work on this flat is certified on the builder's project.")
    due = next((p for p in parts(c, s) if not p["paid"]), None)
    if not due or due["part"] != part:
        raise sv.Problem("That stage is not the next one. Reload and look again.")
    try:
        day = date.fromisoformat(visited)
    except ValueError:
        raise sv.Problem("Enter the date of the site visit.", 422) from None
    last = date.fromtimestamp((c["stage_meta"].get(f"part_{part - 1}_paid") or {}).get("at") or c["committed"]["committed_at"])
    if not 0 <= done <= 100:
        raise sv.Problem("The work done is between 0 and 100 percent.", 422)
    if day > date.today():
        raise sv.Problem("The site visit can't be in the future.", 422)
    if part and day < last:
        raise sv.Problem("Visit the site again after the last payment.", 422)
    sm.set_meta(case_id, {f"part_{part}_work": {"done": done, "visited": visited, "by": user["id"], "at": time.time()}})
    ledger.append(case_id, "BUILDING_WORK_CERTIFIED", {"stage": pr.STAGES[part][0], "work_done_pct": done, "visited": visited}, actor=user["id"])


def conditions(c: dict, s: dict) -> list[dict]:
    met = c["stage_meta"]
    return [{"key": k.key, "label": f"{k.label}: {_meta(c, k)['conditions']}", "done": bool(met.get(f"met_{k.key}"))} for k in pr.needed(sv.loan_of(s), s) if _meta(c, k).get("conditions")]


def condition(user: dict, case_id: str, key: str, done: bool) -> None:
    c, s = sv._case(case_id)
    if sv.stage(c) not in ("terms", "final") or key not in [x["key"] for x in conditions(c, s)]:
        raise sv.Problem("There is no such condition to tick now.")
    sm.set_meta(case_id, {f"met_{key}": done})
    ledger.append(case_id, "CONDITION", {"check": key, "done": done}, actor=user["id"])


# ---------------------------------------------------------------- for the screens
def view(c: dict, s: dict) -> list[dict]:
    loan, out = sv.loan_of(s), []
    for k in pr.needed(loan, s):
        m = _meta(c, k)
        out.append({"key": k.key, "label": k.label, "about": ex.ABOUT.get(k.key, ""), "role": k.role, "open": _is_open(c, s, k), "before_approval": k.before_approval, "state": m.get("state", "todo"), "rev": m.get("rev", 0), "data": m.get("data"), "result": m.get("result"),
                    "fields": [{"key": f, "label": pr.label(k, f, text, loan), "kind": kind, "options": pr.choices(k, f, given, loan)} for f, text, kind, given in k.fields],
                    "actions": [{"name": n, "label": text, "kind": kind} for n, text, kind in k.actions], "action": next((t for n, t, _ in k.actions if n == m.get("action")), ""),
                    "turn": _turn(c, k) if _is_open(c, s, k) else None, "reason": m.get("reason", ""), "decided_by": m.get("decided_by"), "second": m.get("second"), "accepted": m.get("accepted")})
    return out
