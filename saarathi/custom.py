"""New kinds of request, set up on screen without code, like Decision Command's New Product Setup.
The policy expert describes the form and its rules, the senior credit head turns it on, and staff can use it straight away.
A rule without a real circular number is never a pass: two people must sign, the same as everywhere else."""
from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass
from datetime import date

from config.db import get_db
from saarathi import explain as ex
from saarathi import intelligence as brain
from saarathi import service as sv
from saarathi.property import HOLD, Check, read_fields
from saarathi.signoff import Desk
from policy_brain import local
from registry.app_manifest_engine import evaluate_rule
from workflow import ledger

FILLS = {"officer": "Field officer", "service": "Customer service officer", "projects": "Project and dealer finance officer", "legal": "Legal officer", "technical": "Technical officer"}
DECIDES = {"credit": "Credit manager", "legal": "Legal officer", "collhead": "Collections head", "cpc": "CPC head"}
TYPES = {"money0": "Money", "count": "Whole number", "decimal": "Number", "choice": "Choice", "yesno": "Yes or no", "date": "Date", "text": "Short text", "note": "Long text"}
OPS = {"<=": "at most", ">=": "at least", "==": "must be", "!=": "must not be"}
ACTIONS = (("APPROVE", "Approve", "approve"), ("HOLD", "Ask for more", HOLD), ("REJECT", "Decline", "reject"))


def init() -> None:
    get_db().execute("CREATE TABLE IF NOT EXISTS saarathi_setups(code TEXT PRIMARY KEY, body TEXT NOT NULL)")
    DESK.init()


def _key(label: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")[:40]


async def _known(user: dict, circular: str) -> bool:
    if brain.mode() == "practice":
        return any(c["id"] == circular for k, rows in local.PACK.items() if k != "note" for c in rows)
    try:
        return (await brain.call(user, "GET", "/circulars/" + circular)).status_code == 200
    except brain.Refused:
        return False


async def set_up(user: dict, data: dict) -> str:
    """Checks a new kind of request and saves it. It can't be used until the senior head turns it on."""
    bad = lambda text: sv.Problem(text, 422)
    name = " ".join(str(data.get("name", "")).split())[:60]
    if len(name) < 4:
        raise bad("Give the request a name.")
    if any(s["name"].lower() == name.lower() for s in setups()):
        raise bad("There is already a request with that name.")
    if data.get("fills") not in FILLS or data.get("decides") not in DECIDES:
        raise bad("Choose who fills it in and who decides.")
    if data["fills"] == data["decides"]:
        raise bad("The person who fills it in can't also decide it.")
    fields, rules = [], []
    for f in (data.get("fields") or [])[:15]:
        label, kind = " ".join(str(f.get("label", "")).split())[:80], f.get("kind")
        options = [o.strip()[:40] for o in str(f.get("options") or "").split(",") if o.strip()] if kind == "choice" else ["Yes", "No"] if kind == "yesno" else []
        if not _key(label) or kind not in TYPES:
            raise bad("Every box needs a name and a type.")
        if kind == "choice" and len(options) < 2:
            raise bad(f"{label}: write at least two choices, with commas between them.")
        if _key(label) in [x["key"] for x in fields]:
            raise bad(f"Two boxes are called {label}.")
        fields.append({"key": _key(label), "label": label, "kind": kind, "options": options})
    if not fields:
        raise bad("Add at least one box to the form.")
    for r in (data.get("rules") or [])[:15]:
        f = next((x for x in fields if x["label"] == r.get("field")), None)
        if not f or r.get("op") not in OPS:
            raise bad("Every rule needs a box from the form and a comparison.")
        number, value = f["kind"] in ("money0", "count", "decimal"), str(r.get("value", "")).strip()
        if number:
            try:
                value = float(value.replace(",", ""))
            except ValueError:
                raise bad(f"The rule for {f['label']} needs a number.") from None
        elif r["op"] in ("<=", ">=") or f["options"] and value not in f["options"]:
            raise bad(f"The rule for {f['label']}: choose “must be” or “must not be”, and one of its choices.")
        circular = str(r.get("circular") or "").strip()[:64]
        if circular and not await _known(user, circular):
            raise bad(f"{circular} was not found. Check the number, or leave it empty.")
        rules.append({"field": f["key"], "label": f"{f['label']} {OPS[r['op']]} {value:,.10g}" if number else f"{f['label']} {OPS[r['op']]} {value}", "what": f["label"], "op": r["op"], "value": value, "must": bool(r.get("must")), "circular": circular})
    code = "R-" + uuid.uuid4().hex[:6].upper()
    _save({"code": code, "name": name, "fills": data["fills"], "decides": data["decides"], "fields": fields, "rules": rules, "state": "waiting", "by": user["id"], "on": date.today().isoformat()})
    ledger.append(code, "REQUEST_TYPE_SET_UP", {"boxes": len(fields), "rules": len(rules), "without_circular": sum(not r["circular"] for r in rules)}, actor=user["id"])
    return code


def _save(s: dict) -> None:
    get_db().execute("INSERT INTO saarathi_setups(code, body) VALUES(?,?) ON CONFLICT(code) DO UPDATE SET body=excluded.body", (s["code"], json.dumps(s, ensure_ascii=False)))


def setups() -> list[dict]:
    return [json.loads(r["body"]) for r in get_db().execute("SELECT body FROM saarathi_setups ORDER BY rowid DESC")]


def setup(code: str) -> dict:
    s = next((s for s in setups() if s["code"] == code), None)
    if not s:
        raise sv.Problem("That kind of request was not found.", 404)
    return s


def switch(user: dict, code: str, on: bool) -> None:
    s = setup(code)
    if on and s["by"] == user["id"]:
        raise sv.Problem("Someone else must turn on what you set up.", 403)
    s |= {"state": "on" if on else "off", "switched_by": user["id"]}
    _save(s)
    ledger.append(code, "REQUEST_TYPE_ON" if on else "REQUEST_TYPE_OFF", {}, actor=user["id"])


def test(code: str, data: dict) -> dict:
    """Tries the rules on example details. Nothing is saved."""
    s = setup(code)
    return _result(s, _read(s, data))


def _read(s: dict, data: dict) -> dict:
    return read_fields([(f["key"], f["label"], "choice" if f["kind"] == "yesno" else f["kind"], f["options"]) for f in s["fields"]], data)


def _result(s: dict, d: dict) -> dict:
    issues, hard, gaps = [], [], [] if s["rules"] else ["Any rule for this request"]
    for r in s["rules"]:
        ok = evaluate_rule({"id": "r", "label": r["label"], "field": r["field"], "op": r["op"], "value": r["value"], "on_fail": "FAIL"}, d)["status"] == "PASS"
        if not r["circular"]:
            gaps.append(r["label"])
        if not ok and r["must"]:
            hard.append(r["label"])
        elif not ok:
            issues.append({"what": r["what"], "actual": d[r["field"]], "limit": f"{OPS[r['op']]} {r['value']:,.10g}" if isinstance(r["value"], float) else f"{OPS[r['op']]} {r['value']}", "unit": "", "circular": r["circular"], "rule": "", "fix": ""})
    return {"status": "blocked" if hard else "approval" if issues else "uncovered" if gaps else "pass", "issues": issues, "not_covered": gaps, "hard": hard, "look": [], "policy_source": "circulars"}


# ---------------------------------------------------------------- the requests themselves
@dataclass
class _Requests(Desk):
    """The shared signing steps, with the form and rules taken from the setup."""

    def kind(self, key: str) -> Check:
        s = setup(key)
        return Check(s["code"], s["name"], s["decides"], "CUSTOM", "", tuple((f["key"], f["label"], f["kind"], tuple(f["options"])) for f in s["fields"]), (), (), (), ACTIONS)

    async def judge(self, kind: Check, data: dict, p: dict) -> dict:
        return _result(p["setup"], data)  # the rules as they were when the request was made


def _rejected(p: dict, key: str, it: dict, user: dict) -> None:
    p["state"] = "declined"


def _cleared(p: dict, key: str, it: dict) -> None:
    p["state"] = "approved"


DESK = _Requests("saarathi_custom", "request", {}, lambda k: setup(k.key)["fills"], lambda p, key: p["state"] == "open" and (p["items"].get(key) or {}).get("state") not in ("first", "cleared"), lambda k, d, p: _read(p["setup"], d), None, _cleared, _rejected)


async def ask(user: dict, code: str, about: str, data: dict) -> str:
    s, about = setup(code), " ".join(about.split())[:80]
    if s["state"] != "on":
        raise sv.Problem("This kind of request is not turned on.")
    if user["role"] != s["fills"]:
        raise sv.Problem(f"The {FILLS[s['fills']].lower()} fills this in.", 403)
    if len(about) < 2:
        raise sv.Problem("Write who or what this is about.", 422)
    _read(s, data)  # stop before anything is saved
    pid = "Q-" + uuid.uuid4().hex[:8].upper()
    DESK.add({"id": pid, "code": code, "about": about, "setup": s, "items": {}, "state": "open", "stopped": None, "on": date.today().isoformat()})
    await DESK.fill(user, pid, code, data)
    return pid


def _turn(p: dict) -> str | None:
    s = (p["items"].get(p["code"]) or {}).get("state")
    return None if p["state"] != "open" else {"checked": p["setup"]["decides"], "first": "senior", "waiting": p["setup"]["fills"]}.get(s, p["setup"]["fills"])


def _may_see(user: dict, p: dict) -> bool:
    return user["role"] in (p["setup"]["fills"], p["setup"]["decides"], "senior", "expert")


def view(user: dict, pid: str) -> dict:
    p = DESK.load(pid)
    if not _may_see(user, p):
        raise sv.Problem("This request is for other people.", 403)
    s = p["setup"]
    kind = {"key": s["code"], "label": s["name"], "about": "A kind of request set up by the policy expert.", "path": ex.path(s["fills"], s["decides"]), "role": s["decides"], "filled_by": s["fills"], "open": DESK.is_open(p, s["code"]), "fields": [f | {"kind": "choice" if f["kind"] == "yesno" else f["kind"]} for f in s["fields"]], "actions": [{"name": n, "label": t, "kind": k} for n, t, k in ACTIONS]}
    items = {k: it | {"action": next((t for n, t, _ in ACTIONS if n == it.get("action")), "")} for k, it in p["items"].items()}
    turn, last = _turn(p), next(iter(p["items"].values()), {})
    now = {"approved": "This request was approved.", "declined": ex.end(f"This request was turned down. {last.get('reason') or ''}")}.get(p["state"]) or {"checked": "The form is checked and ready for a decision.", "first": "One person has signed. It needs a second signature, because a rule is broken or no circular covers it.", "waiting": ex.end(f"It was sent back: {last.get('reason') or ''}")}.get(last.get("state"), "The form still has to be filled in.")
    then = "Nothing more happens here." if p["state"] != "open" else "If the senior credit head agrees, it is approved." if last.get("state") == "first" else "If a rule is broken or has no circular, the senior credit head must also sign."
    return p | {"items": items, "kinds": [kind], "turn": turn, "story": ex.desk({"kinds": [kind], "items": p["items"]}, [turn] if turn else [], now, then, {})}


def turns() -> list[str]:
    return [t for p in map(DESK.load, DESK.ids()) if (t := _turn(p))]


def listing(user: dict) -> list[dict]:
    rows = [DESK.load(i) for i in DESK.ids()]
    return [{"id": p["id"], "about": p["about"], "name": p["setup"]["name"], "state": p["state"], "turn": _turn(p), "on": p["on"]} for p in rows if _may_see(user, p)]
