"""What needs one person today, most urgent first, and what happened since yesterday. It only reads."""
from __future__ import annotations

import time

from config.db import get_db
from kural import custom, dealer_desk, overview, project_desk, service_desk
from kural import service as sv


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
        if role in overview.turns(x) and role not in x["account_waiting_for"]:
            v = await sv.case_view(x["case_id"])
            add(x["case_id"], x["name"], f"{x['loan']}, {sv.inr(x['amount'])}", v["story"]["turn"], lambda k, i=x["case_id"]: _page(role, i, k))
    if role in ("service", "credit", "senior", "cpc", "collector", "collhead"):
        for x in service_desk.accounts():
            if role in overview.account_turns(x):
                v = service_desk.view(x["case_id"])
                turn = v["story"]["turn"]
                if role not in [t["role"] for t in turn]:
                    turn = turn + [{"role": "collector", "do": "Call the customer about the missed EMIs"}]
                add(x["case_id"], x["name"], f"{x['loan']}, running", turn, lambda k, i=x["case_id"]: f"/accounts#{i}" + (f"/{k}" if k else ""), 24 * x["overdue"])
    for desk, page in ((project_desk, "projects"), (dealer_desk, "dealers")):
        for x in desk.listing():
            if role in x["waiting_for"]:
                add(x["id"], x["name"], "Builder project" if page == "projects" else "Vehicle dealer", desk.view(x["id"])["story"]["turn"], lambda k, i=x["id"], p=page: f"/{p}#{i}" + (f"/{k}" if k else ""), 24 if x.get("late") else 0)
    for pid in custom.DESK.ids():
        p = custom.DESK.load(pid)
        if custom._turn(p) == role:
            add(pid, p["about"], p["setup"]["name"], custom.view(user, pid)["story"]["turn"], lambda k, i=pid: f"/requests#{i}")
    return sorted(out, key=lambda x: (-x["late"], -x["rank"]))


def lately(hours: int = 24) -> dict:
    """Counts only, for everyone."""
    n = {"sent": 0, "decided": 0, "paid": 0}
    for e in get_db().execute("SELECT event_type, payload FROM audit_ledger WHERE ts>? AND event_type IN ('SENT_BY_OFFICER','HUMAN_APPROVE','HUMAN_OVERRIDE','DOWNSTREAM_COMPLETE')", (time.time() - hours * 3600,)):
        n[{"SENT_BY_OFFICER": "sent", "DOWNSTREAM_COMPLETE": "paid"}.get(e["event_type"], "decided")] += 1
    return n


async def today(user: dict) -> dict:
    todo = await items(user)
    return {"items": todo, "lately": lately(), "late": sum(x["late"] for x in todo)}
