"""What one person has to enter in the other system for one record: their own jobs, and the details of each.
It only reads. A decision is shown here only after that person has recorded it in Saarathi; until then the detail is marked `wait` and the guide never fills it."""
from __future__ import annotations

import json
import time

from config.db import get_db
from saarathi import custom, dealer_desk, project_desk, service_desk, today
from saarathi import intelligence as brain
from saarathi import service as sv

# How other systems name the menu of each job, most exact first. The guide uses them to find the way.
MENU = {
    "application": "new application; application; loan", "kyc": "kyc; identity; application; customer", "decision": "credit decision; decision; sanction; approval; credit; underwriting", "second": "second signature; second approval; countersign; signature; credit; approval",
    "title": "title; ownership; legal", "opinion": "legal opinion; opinion; advocate; legal", "rera": "rera; legal", "mortgage": "mortgage; legal", "valuation": "valuation; technical; property", "work": "site visit; building work; site; construction; technical",
    "file": "file check; file; document check; operations", "release": "payment out; disbursement; release; payment; operations", "after": "papers collected; papers; pending papers; operations",
    "close": "early closure; closure; foreclosure; customer service", "emi": "emi relief; relief; restructure; credit; loan changes", "rate": "rate change; interest rate; rate; credit; loan changes", "review": "yearly review; review; credit", "increase": "top up; limit increase; increase; credit",
    "recheck": "credit recheck; recheck; bureau; credit", "complaint": "complaint; grievance; customer service", "customer_kyc": "kyc update; kyc; customer service", "call": "call record; call; collections; recovery", "debit": "failed debit; debit; mandate; collections; recovery",
    "visit": "field visit; visit; collections; recovery", "settle": "settlement; collections; recovery", "notice": "legal notice; notice; collections; recovery", "possession": "repossession; possession; collections; recovery",
    "project_loan": "builder loan; project loan; builders; projects", "payment": "builder payment; stage payment; builders; projects", "limit": "dealer limit; dealers; builders", "advance": "dealer advance; dealers; builders", "late": "dealer recovery; overdue advance; dealers; builders", "circular": "circular; policy", "other": "other request; requests",
}
# What the guide calls each job
NAME = {"decision": "Credit decision", "second": "Second signature", "release": "Payment to the customer", "after": "Papers still due", "call": "Call to the customer", "work": "Site visit", "late": "Overdue advance", "circular": "Circular", "application": "New loan"}


DEPARTMENTS = {"legal", "technical", "policy", "dealers", "builders", "projects", "credit", "collections", "recovery", "operations", "customer service", "customer", "loan"}  # these say where a job is, not which job it is


def _names(key: str) -> list[str]:
    return [w for w in _words(key)[:2] if w not in DEPARTMENTS]


def _words(key: str) -> list[str]:
    return [w.strip() for w in MENU.get(key, MENU["other"]).split(";")]


def _row(key: str, label: str, value, kind: str = "", wait: bool = False, means: str = "") -> dict:
    value = "" if value is None else str(int(value) if isinstance(value, float) and value.is_integer() else value)
    return {"key": key, "label": label, "value": value, "sure": True, "own": True} | ({"kind": kind} if kind else {}) | ({"wait": True} if wait and not value else {}) | ({"means": means} if means and value else {})


SIGNED = "Signed. The senior credit head must also sign"
MEANS = {"approve": "approve", "value": "changed", "approve_modified": "changed", "hold": "hold", "reject": "reject", "senior_agent": "changed"}


def _answer(k: dict, it: dict, wait: bool, label: str = "Decision") -> list[dict]:
    """The person's own answer on a form, once they have given it."""
    if it.get("state") == "first" and it.get("action"):  # one signature is not an approval
        return [_row("result", label, SIGNED, means="refer"), _row("reason", "Reason", it.get("reason"))]
    a = next((a for a in k["actions"] if it.get("action") and it["action"] in (a["name"], a["label"])), None)
    return [_row("result", label, a and a["label"], wait=wait, means=MEANS.get(a["kind"], "") if a else ""), _row("reason", "Reason", it.get("reason") if a else None)]


def _fields(k: dict, data: dict | None, wait: bool, key: str) -> list[dict]:
    return [_row(f"{key}.{f['key']}", f["label"], (data or {}).get(f["key"]), "yesno" if (f.get("options") or [])[:2] == ["Yes", "No"] else f["kind"], wait) for f in k["fields"]]


def _job(key: str, name: str, turn: dict | None, to: str, rows: list[dict], menu: str = "") -> dict:
    own = _words(menu or key)
    return {"key": key, "names": _names(menu or key), "elsewhere": [w for k in MENU for w in _names(k) if w not in own], "name": name, "do": turn["do"] if turn else "", "to": to, "menu": own, "rows": rows, "ready": not any(r.get("wait") for r in rows)}


def _case(user: dict, v: dict) -> list[dict]:
    role, cid, jobs = user["role"], v["case_id"], []
    turns = [t for t in v["story"]["turn"] if t["role"] == role]
    turn = lambda check="": next((t for t in turns if t.get("check", "") == check), None)
    first, given = v["first_signature"], v.get("sanction") or {}
    if role == "officer":
        jobs.append(_job("application", NAME["application"], None, f"/field#{cid}", []))
    if role in ("credit", "senior") and (role == "credit" or first):
        done, amount, me = "sanction" in v, given.get("sanctioned_amount"), v.get("decided_by") == user["id"]
        signed = first and first["by"] == user["id"]
        means = "" if not done else "reject" if not amount else "changed" if amount != v["asked"]["amount"] or given.get("tenure_months") != v["asked"]["months"] or "CONDITIONS" in given.get("outcome", "") else "approve"
        said = {"": None, "reject": "Not approved", "changed": "Approved with changes", "approve": "Approved"}[means]
        rows = [_row("result", "Decision", said or (signed and SIGNED) or None, wait=True, means=means or "refer")]
        rows += [_row("approved_amount", "Amount approved", amount, "money", wait=not done), _row("approved_months", "Months approved", given.get("tenure_months"), wait=not done), _row("rate", "Interest rate approved (%)", given.get("rate_pct"), wait=not done)] if (not done or amount) and not (signed and not done) else []
        rows += [_row("reason", "Reason for the decision", v.get("reason") if done and me else (first or {}).get("reason") if signed else None), _row("letter", "Sanction letter number", given.get("letter_no"))]
        if role == "senior":
            rows.insert(0, _row("first_by", "First signed by", _name(first["by"])))
        jobs.append(_job("second" if role == "senior" else "decision", NAME["second" if role == "senior" else "decision"], turn(), f"/desk#{cid}", rows))
    for k in v["checks"]:
        if k["role"] == role and (k["state"] != "todo" or turn(k["key"]) or k["open"]):
            todo = turn(k["key"])
            jobs.append(_job(k["key"], k["label"], todo, f"/checks#{cid}/{k['key']}", _fields(k, k["data"], True, k["key"]) + _answer(k, k, True)))
    if role == "technical" and v["parts"]:
        last = next((p for p in reversed(v["parts"]) if p["work"]), None)
        now = next((p for p in v["parts"] if turn("work") and not p["work"]), None) or last
        if now:
            w = now["work"] or {}
            jobs.append(_job("work", f"{NAME['work']}: {now['name'].lower()}", turn("work"), f"/checks#{cid}/work", [_row("stage", "Building stage", now["name"]), _row("work.done", "Work done (%)", w.get("done"), wait=True), _row("work.visited", "Date of the site visit", w.get("visited"), "date", True)]))
    if role == "cpc" and "checklist" in v:
        paid = [p for p in v["parts"] if p["paid"]]
        ref, amount = (v.get("release_ref"), given.get("sanctioned_amount")) if not v["parts"] else (None, paid[-1]["paid"]["amount"] if paid else None)
        done = bool(ref or paid)
        rows = [_row("letter", "Sanction letter number", given.get("letter_no")), _row("paid.amount", "Amount paid out", amount if done else None, "money", True), _row("paid.ref", "Payment reference", ref, wait=not v["parts"])]
        rows += [_row(f"tick.{t['id']}", t["label"], "Yes" if t["done"] else None, "yesno", True) for t in v["checklist"]]
        jobs.append(_job("release", NAME["release"], turn(), f"/desk#{cid}", rows))
    return jobs


def _account(user: dict, v: dict) -> list[dict]:
    role, cid, a, jobs = user["role"], v["case_id"], v["account"], []
    turns = [t for t in v["story"]["turn"] if t["role"] == role]
    turn = lambda check="": next((t for t in turns if t.get("check", "") == check), None)
    base = [_row("balance", "Loan balance now", a["balance"], "money"), _row("overdue", "Overdue amount", a["due"], "money"), _row("days_late", "Days late", a["dpd"]), _row("emi", "EMI", a["emi"], "money")]
    if role == "collector" and (a["overdue"] or turn("call")):
        e = get_db().execute("SELECT ts, payload FROM audit_ledger WHERE case_id=? AND event_type='CUSTOMER_CALLED' AND ts>? ORDER BY ts DESC LIMIT 1", (cid, time.time() - 86400)).fetchone()
        said = json.loads(e["payload"]) if e else {}
        jobs.append(_job("call", NAME["call"], None if e else turn("call"), f"/accounts#{cid}/call", [_row("call.outcome", "Outcome of the call", said.get("outcome"), "choice", True), _row("call.hour", "Hour of the call", said.get("hour"), wait=True), _row("call.on", "Date of the call", time.strftime("%Y-%m-%d", time.localtime(e["ts"])) if e else None, "date", True)] + base))
    kinds, seen = {k["key"]: k for k in v["kinds"]}, set()
    for q in reversed(v["requests"]) if v["requests"] and v["requests"][0]["at"] < v["requests"][-1]["at"] else v["requests"]:
        k = kinds.get(q["kind"])
        if not k or q["kind"] in seen or not (role in (k["asker"], k["role"], q["turn"]) or role == "senior" and q["second"]):
            continue
        seen.add(q["kind"])
        mine = role == k["role"] or role == "senior" or role == "cpc"
        signed = q["state"] not in ("checked", "waiting") and not (role == "senior" and q["state"] == "first")
        said = {**q, "action": q["action"] if signed else ""}
        rows = _fields(k, q["data"], False, q["kind"]) + (_answer(k, said, mine) if mine or signed else [])
        if signed and q["final"] and (n := next((f for f in k["fields"] if f["kind"] in ("money", "decimal", "number") and q["final"].get(f["key"]) not in (None, q["data"].get(f["key"]))), None)):
            rows.append(_row("given", f"{n['label']}, as approved", q["final"][n["key"]], n["kind"]))
        jobs.append(_job(q["kind"], k["label"], turn(q["kind"]), f"/accounts#{cid}/{q['kind']}", rows + base, "customer_kyc" if q["kind"] == "kyc" else ""))
    if role == "cpc" and a["after"]:
        due = [p for p in a["after"] if not p["got"]]
        jobs.append(_job("after", NAME["after"], turn() if due else None, f"/accounts#{cid}", [_row(f"after.{p['key']}", p["label"], "Yes" if p["got"] else None, "yesno", True) for p in a["after"]]))
    return sorted(jobs, key=lambda j: not j["do"])


def _desk(user: dict, v: dict, page: str) -> list[dict]:
    role, pid, jobs = user["role"], v["id"], []
    turns = [t for t in v["story"]["turn"] if t["role"] == role]
    turn = lambda check="": next((t for t in turns if t.get("check", "") == check), None)
    for k in v["kinds"]:
        it = v["items"].get(k["key"]) or {}
        if role not in (k["role"], k["filled_by"]) and not (role == "senior" and (turn(k["key"]) or it.get("second"))) or not (it or turn(k["key"])):
            continue
        fills, mine = role == k["filled_by"], role in (k["role"], "senior")
        signed = it.get("state") not in (None, "checked", "waiting") and not (role == "senior" and it.get("state") == "first")
        rows = _fields(k, it.get("data"), fills, k["key"]) + (_answer(k, it if signed else {}, mine) if mine or signed else [])
        jobs.append(_job(k["key"], k["label"], turn(k["key"]) or (turns[0] if page == "requests" and turns else None), f"/{page}#{pid}" + ("" if page == "requests" else f"/{k['key']}"), rows, {"projects": "project_loan" if k["key"] == "loan" else "", "requests": "other"}.get(page, "")))
    if page == "projects" and role == "technical" and (v["work"] or turn("work")):
        w = {} if turn("work") else v["work"] or {}
        jobs.append(_job("work", NAME["work"], turn("work"), f"/projects#{pid}/work", _fields({"fields": v["work_fields"]}, w, True, "work")))
    if role == "cpc":
        paid = v.get("paid") or v.get("advances") or []
        if paid or turn():
            last = {} if turn() or not paid else paid[-1]
            jobs.append(_job("release", "Payment to the builder" if page == "projects" else "Payment to the dealer", turn(), f"/{page}#{pid}", [_row("paid.amount", "Amount paid out", last.get("amount"), "money", True)], "payment" if page == "projects" else "advance"))
    if page == "dealers" and role == "projects" and (late := next((a for a in v["advances"] if a.get("late")), None)):
        jobs.append(_job("late", NAME["late"], turn(), f"/dealers#{pid}", [_row("late.left", "Amount left to be paid back", late["left"], "money"), _row("late.days", "Days late", -late["days_left"])]))
    return sorted(jobs, key=lambda j: not j["do"])


def _name(uid: str) -> str:
    from saarathi.app import USERS
    return next((u["name"] for u in USERS.values() if u["id"] == uid), uid)


async def _policy(user: dict) -> dict:
    """The policy expert's record is the circular: the questions still open, and the circulars added last."""
    try:
        asked, docs = (await brain.call(user, "GET", "/sme/queue")).json()["tickets"], (await brain.call(user, "GET", "/documents")).json()["documents"]
    except (brain.Refused, KeyError, ValueError):
        raise sv.Problem("The policy service is not running.", 503) from None
    fields = lambda d, wait: [_row("circular.number", "Circular number", d.get("circular_number"), wait=wait), _row("circular.title", "Subject of the circular", d.get("file_name"), wait=wait), _row("circular.area", "Department", d.get("department"), wait=wait)]
    jobs = [_job(f"ask{i}", "Question: " + t["canonical_query"], {"do": "Answer it, or add a circular"}, "/expert#questions", [_row("circular.question", "Question answered", t["canonical_query"])] + fields({}, True), "circular") for i, t in enumerate(asked[:3])]
    new = sorted((d for d in docs if d["policy_status"] == "ACTIVE"), key=lambda d: d["indexed_at"] or "", reverse=True)[:3]
    return {"id": "questions", "name": "Policy circulars", "about": "Questions and circulars", "rows": [], "jobs": jobs + [_job("doc" + d["doc_id"], f"Circular {d['circular_number']}", None, "/expert#circulars", fields(d, False), "circular") for d in new]}


async def work(user: dict, rid: str) -> dict:
    """One record as this person enters it elsewhere: who it is, what is known, and their own jobs."""
    if rid == "questions":
        if user["role"] != "expert":
            raise sv.Problem("Only the policy expert works on this.", 403)
        return await _policy(user)
    if rid.startswith("CASE-"):
        c, s = sv._case(rid)
        v = await sv.case_view(rid)
        jobs = _case(user, v)
        if sv.stage(c) == "released" and user["role"] in ("service", "credit", "senior", "cpc", "collector", "collhead"):
            jobs = sorted(_account(user, service_desk.view(rid)) + jobs, key=lambda j: not j["do"])
        return {"id": rid, "name": c["applicant_name"], "about": f"{sv.loan_of(s).label}, {sv.inr(sv.values(s)['loan_amount'])}", "rows": sv.plugin_rows(s), "jobs": jobs}
    page, desk = {"P": ("projects", project_desk), "D": ("dealers", dealer_desk), "Q": ("requests", custom)}.get(rid[:1], (None, None))
    if not page or rid[1:2] != "-":
        raise sv.Problem("That record was not found.", 404)
    if page == "requests":
        v = custom.view(user, rid) | {"name": "", "city": ""}
        return {"id": rid, "name": v["about"], "about": v["setup"]["name"], "rows": [], "jobs": _desk(user, v, page)}
    if user["role"] not in ("projects", "credit", "senior", "cpc") and not (page == "projects" and user["role"] in ("legal", "technical")):
        raise sv.Problem("This record is for other people.", 403)
    v = desk.view(rid)
    rows = [_row("project", "Project name" if page == "projects" else "Dealer name", v["name"]), _row("city", "Town or city", v["city"])] + ([_row("builder", "Builder", v["builder"]), _row("flats", "Flats in the project", v["flats"])] if page == "projects" else [_row("sells", "What they sell", v["sells"])])
    return {"id": rid, "name": v["name"], "about": f"{'Builder project' if page == 'projects' else 'Vehicle dealer'}, {v['city']}", "rows": [r | {"own": False} for r in rows], "jobs": _desk(user, v, page)}


def lately(user: dict) -> set[str]:
    """Records this person did something on in the last week: they may still have to be entered in the other system."""
    return {r["case_id"] for r in get_db().execute("SELECT DISTINCT case_id FROM audit_ledger WHERE actor=? AND ts>? AND case_id IS NOT NULL", (user["id"], time.time() - 7 * 86400))}


async def people(user: dict) -> list[dict]:
    did = lately(user)
    out = [p | {"did": not p["do"] and p["id"] in did} for p in await today.people(user)]
    if user["role"] == "expert" and all(p["id"] != "questions" for p in out):
        out.insert(0, {"id": "questions", "name": "Policy circulars", "about": "The circulars added last", "do": "", "to": "/expert#circulars", "with": [], "open": False, "did": True})
    return out
