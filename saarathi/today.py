"""What needs one person today, most urgent first, and what happened since yesterday. It only reads."""
from __future__ import annotations

import time

from config.db import get_db
from saarathi import custom, dealer_desk, overview, project_desk, service_desk
from saarathi import intelligence as brain
from saarathi import service as sv


def _page(role: str, case_id: str, check: str = "") -> str:
    if role == "officer":
        return f"/checks#{case_id}/{check}" if check else f"/field#{case_id}"
    if role in ("legal", "technical") or role == "cpc" and check == "file":
        return f"/checks#{case_id}" + (f"/{check}" if check else "")
    return f"/desk#{case_id}"


def _hours(record: str) -> float:
    return (time.time() - overview._moved(record)) / 3600


async def items(user: dict) -> list[dict]:
    role, out = user["role"], []

    def add(record: str, name: str, about: str, turn: list[dict], to, push: float = 0) -> None:
        mine = [t for t in turn if t["role"] == role]
        if mine:
            hours = _hours(record)
            out.append({"id": record, "name": name, "about": about, "do": "; ".join([mine[0]["do"]] + [t["do"][0].lower() + t["do"][1:] for t in mine[1:]]), "to": to(mine[0].get("check", "")), "hours": round(hours, 1), "late": hours > overview.WAIT_HOURS, "rank": push + hours})
    for x in sv.cases():
        if role == "officer" and x["officer"] != user["id"]:
            continue  # each officer looks after their own loans
        if role in overview.turns(x) and role not in x["account_waiting_for"]:
            v = await sv.case_view(x["case_id"])
            add(x["case_id"], x["name"], f"{x['loan']}, {sv.inr(x['amount'])}", v["story"]["turn"], lambda k, i=x["case_id"]: _page(role, i, k))
    if role in ("service", "credit", "senior", "cpc", "collector", "collhead"):
        for x in service_desk.accounts():
            if role in overview.account_turns(x):
                turn = service_desk.view(x["case_id"])["story"]["turn"]
                add(x["case_id"], x["name"], f"{x['loan']}, running", turn, lambda k, i=x["case_id"]: f"/accounts#{i}" + (f"/{k}" if k else ""), 24 * x["overdue"])
    for desk, page in ((project_desk, "projects"), (dealer_desk, "dealers")):
        for x in desk.listing():
            if role in x["waiting_for"]:
                add(x["id"], x["name"], "Builder project" if page == "projects" else "Vehicle dealer", desk.view(x["id"])["story"]["turn"], lambda k, i=x["id"], p=page: f"/{p}#{i}" + (f"/{k}" if k else ""), 24 if x.get("late") else 0)
    for pid in custom.DESK.ids():
        p = custom.DESK.load(pid)
        if custom._turn(p) == role:
            add(pid, p["about"], p["setup"]["name"], custom.view(user, pid)["story"]["turn"], lambda k, i=pid: f"/requests#{i}")
    if role == "expert" and (n := len(await _questions(user))):
        out.append({"id": "questions", "name": f"{n} policy question{'s' if n > 1 else ''}", "about": "No circular answered them", "do": "Answer, or add a circular", "to": "/expert#questions", "hours": 0, "late": False, "rank": 0})
    return sorted(out, key=lambda x: (-x["late"], -x["rank"]))


async def _questions(user: dict) -> list[dict]:
    try:
        rows = (await brain.call(user, "GET", "/sme/queue")).json()["tickets"]
    except (brain.Refused, KeyError, ValueError):
        return []
    return rows


def lately(hours: int = 24) -> dict:
    """Counts only, for everyone."""
    n = {"sent": 0, "decided": 0, "paid": 0}
    for e in get_db().execute("SELECT event_type, payload FROM audit_ledger WHERE ts>? AND event_type IN ('SENT_BY_OFFICER','HUMAN_APPROVE','HUMAN_OVERRIDE','DOWNSTREAM_COMPLETE')", (time.time() - hours * 3600,)):
        n[{"SENT_BY_OFFICER": "sent", "DOWNSTREAM_COMPLETE": "paid"}.get(e["event_type"], "decided")] += 1
    return n


async def today(user: dict) -> dict:
    todo = await items(user)
    return {"items": todo, "lately": lately(), "late": sum(x["late"] for x in todo)}


# ---------------------------------------------------------------- the rest of the page: figures, what is with others, what happened
def page_for(user: dict, x: dict) -> str:
    """The page where this person works on one loan, or the reading page when it is not theirs to work on."""
    role, cid = user["role"], x["case_id"]
    if role in ("credit", "senior", "cpc"):
        return f"/desk#{cid}"
    if role == "officer" and x.get("officer") == user["id"]:
        return f"/field#{cid}"
    if role in ("legal", "technical") and role in x["check_roles"]:
        return f"/checks#{cid}"
    if role in ACCOUNTS and x["stage"] == "released":
        return f"/accounts#{cid}"
    return f"/look#{cid}"


async def people(user: dict) -> list[dict]:
    """Everyone and everything this person can choose in the sidebar: their own work first, with what to do, then the rest."""
    role, out, seen = user["role"], [], set()
    for i in await items(user):
        if i["id"] not in seen:
            seen.add(i["id"])
            out.append({"id": i["id"], "name": i["name"], "about": i["about"], "do": i["do"], "to": i["to"], "with": [], "open": False})
    if role == "officer":
        out = [p | {"open": True, "do": "Finish the form", "to": "/field#" + p["id"]} for p in sv.unsent(user)] + out
    for x in sv.cases():
        if x["case_id"] not in seen:
            out.append({"id": x["case_id"], "name": x["name"], "about": f"{x['loan']}, {sv.inr(x['amount'])}", "do": "", "to": page_for(user, x), "with": sorted(overview.turns(x) - {role}), "open": False})
    for desk, page, about in ((project_desk, "projects", "Builder project"), (dealer_desk, "dealers", "Vehicle dealer")):
        if role in ("projects", "credit", "senior", "cpc") or page == "projects" and role in ("legal", "technical"):
            out += [{"id": x["id"], "name": x["name"], "about": f"{about}, {x['city']}", "do": "", "to": f"/{page}#{x['id']}", "with": sorted(set(x["waiting_for"]) - {role}), "open": False} for x in desk.listing() if x["id"] not in seen]
    return out


STAGE = {"credit": "Credit decision", "senior": "Senior approval", "terms": "Terms to be read", "final": "Final check", "building": "Paid in stages", "released": "Money paid", "rejected": "Not approved"}
ACCOUNTS = ("service", "collector", "collhead")


def _card(label: str, value, sub: str, to: str = "") -> dict:
    return {"label": label, "value": str(value), "sub": sub, "to": to}


async def board(user: dict, people: set[str]) -> dict:
    """Never empty: this person's figures, the records they follow and what happened on them. It only reads."""
    role, cases = user["role"], sv.cases()
    live = [x for x in cases if x["stage"] not in ("released", "rejected")]
    paid = [x for x in cases if x["stage"] == "released"]
    total = lambda xs: sv.inr(sum(x["amount"] or 0 for x in xs))
    page = {"officer": "/field", "legal": "/checks", "technical": "/checks", "expert": "/look"}.get(role, "/desk")
    rows, cards = [], []

    def case_row(x: dict) -> None:
        who = sorted(overview.turns(x) - {role})
        rows.append({"id": x["case_id"], "name": x["name"], "about": x["loan"], "amount": sv.inr(x["amount"]), "state": "Being checked" if x["checks_left"] else STAGE[x["stage"]], "with": who, "mine": role in overview.turns(x), "to": page_for(user, x), "hours": round(_hours(x["case_id"]), 1)})
    if role in ACCOUNTS:
        acc = service_desk.accounts()
        run, late = [a for a in acc if a["state"] == "open"], [a for a in acc if a["overdue"] and a["state"] == "open"]
        cards = [_card("Running loans", len(run), f"{sv.inr(sum(a['balance'] for a in run))} still to be repaid", "/accounts"), _card("Loans with missed EMIs", len(late), f"{sum(a['overdue'] for a in late)} EMIs missed in all" if late else "Everyone is paying on time", "/accounts")]
        for a in sorted(run, key=lambda a: (-a["overdue"], a["name"])):
            turn = overview.account_turns(a)
            rows.append({"id": a["case_id"], "name": a["name"], "about": a["loan"], "amount": sv.inr(a["balance"]), "state": f"{a['overdue']} EMI{'s' if a['overdue'] > 1 else ''} missed" if a["overdue"] else "Paying on time", "with": sorted(turn - {role}), "mine": role in turn, "to": f"/accounts#{a['case_id']}", "hours": round(_hours(a["case_id"]), 1)})
    elif role == "projects":
        ps, ds = project_desk.listing(), dealer_desk.listing()
        cards = [_card("Builder projects", len(ps), f"{sum(p['ready'] for p in ps)} ready for home loans", "/projects"), _card("Vehicle dealers", len(ds), f"{sum(bool(d.get('late')) for d in ds)} with an overdue advance", "/dealers")]
        for kind, xs in (("projects", ps), ("dealers", ds)):
            rows += [{"id": x["id"], "name": x["name"], "about": f"{'Builder project' if kind == 'projects' else 'Vehicle dealer'}, {x['city']}", "amount": "", "state": "Stopped" if x["stopped"] else {"approved": "Running", "rejected": "Not approved", "finished": "Finished"}.get(x["state"], "Being set up"), "with": sorted(set(x["waiting_for"]) - {role}), "mine": role in x["waiting_for"], "to": f"/{kind}#{x['id']}", "hours": round(_hours(x["id"]), 1)} for x in xs]
    elif role == "expert":
        asked = await _questions(user)
        try:
            n = sum(c["status"] == "ACTIVE" for c in (await brain.call(user, "GET", "/circulars")).json()["circulars"])
        except (brain.Refused, KeyError, ValueError):
            n = None
        cards = [_card("Circulars in use", n if n is not None else "–", "Every limit comes from these" if n is not None else "The policy service is not running", "/expert#circulars"), _card("Questions to answer", len(asked) if n is not None else "–", "" if n is None else "No circular answers these" if asked else "Every question had an answer", "/expert#questions")]
        for x in live:
            case_row(x)
    else:
        mine = [x for x in live if role not in ("legal", "technical") or role in x["check_roles"]]
        if role == "officer":
            own = {r["case_id"] for r in get_db().execute("SELECT case_id FROM saarathi_sessions WHERE officer=? AND case_id IS NOT NULL", (user["id"],))}
            mine, paid = [x for x in mine if x["case_id"] in own], [x for x in paid if x["case_id"] in own]
        here = [x for x in mine if not (role == "credit" and x["checks_left"]) and x["stage"] == {"credit": "credit", "senior": "senior", "cpc": "final"}.get(role)]
        cards = [_card({"officer": "Your loans on the way"}.get(role, "Loans on the way"), len(mine), f"{total(mine)} asked for", page),
                 _card({"credit": "Ready for your decision", "senior": "Waiting for a second signature", "cpc": "At the final check"}[role], len(here), total(here), page) if role in ("credit", "senior", "cpc") else _card("Money paid out", len(paid), total(paid), page)]
        for x in sorted(mine, key=lambda x: -_hours(x["case_id"])):
            case_row(x)
    week = time.time() - 7 * 86400
    did = get_db().execute("SELECT COUNT(*) AS n FROM audit_ledger WHERE actor=? AND ts>? AND event_type NOT IN ('STAGE_TRANSITION')", (user["id"], week)).fetchone()["n"]
    seen = {r["id"]: r["name"] for r in rows}
    latest = [e for e in overview.history(limit=400, check=False)["rows"] if (e["case"] in seen or e["who"] == user["id"]) and e["who"] in people][:8]
    return {"cards": [*cards, _card("Done by you this week", did, "Every step you saved or signed")], "rows": [r for r in rows if not r["mine"]][:12], "more": max(0, sum(not r["mine"] for r in rows) - 12),
            "latest": [{"at": e["at"], "what": e["what"], "name": e["name"] or seen.get(e["case"], ""), "who": e["who"]} for e in latest]}
