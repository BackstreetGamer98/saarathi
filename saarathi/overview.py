"""The manager's overview, the history, how good the suggestions are, "what if this limit changed", and the state of the system.
It only shows things. No limit, decision or signature depends on it."""
from __future__ import annotations

import json
import os
import re
import time

import engine.policy_bridge as bridge
from config.db import get_db
from connectors.oracle_connector import OracleConnector
from engine import episodic_memory
from saarathi import service as sv
from saarathi.loans import CHECKS, LOANS
from rl_core.reward_model import governance_stats
from workflow import ledger
from workflow import state_machine as sm

WAIT_HOURS = 48  # after this a case is shown as late. It is a target, not a rule
DONE = ("released", "rejected")


def _oracle() -> OracleConnector:
    from connectors.oracle_connector import get_oracle
    return get_oracle()


def _moved(case_id: str) -> float:
    r = get_db().execute("SELECT MAX(ts) AS t FROM audit_ledger WHERE case_id=?", (case_id,)).fetchone()
    return r["t"] or time.time()


def overview() -> dict:
    """Most urgent first: how long it has waited, how much money, and whether something is outside policy."""
    rows, month = [], time.strftime("%Y-%m")
    released = 0
    for x in sv.cases():
        c, s = sv._case(x["case_id"])
        if x["stage"] in ("released", "building"):
            d = (c["committed"] or {})["downstream"]
            for e in get_db().execute("SELECT ts, event_type, payload FROM audit_ledger WHERE case_id=? AND event_type IN ('DOWNSTREAM_COMPLETE','STAGE_PAYMENT_RELEASED')", (x["case_id"],)):
                if time.strftime("%Y-%m", time.localtime(e["ts"])) == month:
                    staged = desk_parts(c, s)
                    released += json.loads(e["payload"]).get("amount", 0) if e["event_type"] == "STAGE_PAYMENT_RELEASED" else 0 if staged else d["sanction_letter_summary"]["sanctioned_amount"]
        if x["stage"] in DONE:
            continue
        hours, res = (time.time() - _moved(x["case_id"])) / 3600, c["result"] or {}
        outside = bool((res.get("rl") or {}).get("violations")) and x["stage"] in ("credit", "senior")
        why = ([f"Waiting {hours / 24:.0f} days"] if hours > WAIT_HOURS else []) + (["Outside policy"] if outside else []) + (["Large loan"] if x["amount"] >= 5_000_000 else [])
        urgency = 40 * min(1.5, hours / WAIT_HOURS) / 1.5 + 22 * min(1.0, x["amount"] ** 0.5 / 3500) + (20 if outside else 5)
        rows.append({k: x[k] for k in ("case_id", "name", "loan", "amount", "stage", "waiting_for", "checks_left")} | {"policy": _policy(c, s, res), "turns": sorted(turns(x)), "hours": round(hours, 1), "late": hours > WAIT_HOURS, "why": why, "urgency": round(urgency, 1)})
    rows.sort(key=lambda r: -r["urgency"])
    target = ((_oracle().branch_mis("CHN001").get("monthly") or {}).get("disbursement_cr") or {}).get("target")
    waiting: dict[str, int] = {}
    for r in rows:
        for who in r["turns"]:
            waiting[who] = waiting.get(who, 0) + 1
    return {"cases": rows, "late": sum(r["late"] for r in rows), "average_hours": round(sum(r["hours"] for r in rows) / len(rows), 1) if rows else 0, "released": released, "target": round(target * 10_000_000) if target else None, "waiting": waiting}


def turns(x: dict) -> set[str]:
    """Roles with something to do on one row of the case list."""
    out = set(x["waiting_for"]) | set(x["account_waiting_for"])
    if x["stage"] == "credit" and not x["checks_left"] or x["stage"] == "senior":
        out.add(x["stage"])
    if x["stage"] == "terms":
        out.add("officer")
    if x["stage"] == "final" or x["stage"] == "building" and "technical" not in out:
        out.add("cpc")
    return out


def account_turns(x: dict) -> set[str]:
    """Roles with something to do on one row of the account list. Missed EMIs are the collections officer's, unless the customer asked for help."""
    return set(x["waiting_for"]) | ({"collector"} if x["overdue"] and x["state"] == "open" and "service" not in x["waiting_for"] else set())


def waiting() -> dict[str, int]:
    """How many things wait for each role, for the first page. Only counts, no names."""
    from saarathi import custom, dealer_desk, project_desk, service_desk
    n: dict[str, int] = {}
    for roles in [turns(x) - set(x["account_waiting_for"]) for x in sv.cases()] + [account_turns(x) for x in service_desk.accounts()] + [p["waiting_for"] for p in project_desk.listing() + dealer_desk.listing()] + [[t] for t in custom.turns()]:
        for r in roles:
            n[r] = n.get(r, 0) + 1
    return n


def _policy(c: dict, s: dict, res: dict) -> str:
    """Whether the loan is inside every limit: the one approved, or before that the one asked for. A missing circular is never inside."""
    v, given = sv.variant_of(s), ((c["committed"] or {}).get("downstream") or {}).get("sanction_letter_summary") or {}
    if given.get("sanctioned_amount"):
        s = {**s, "fields": {**s["fields"], "loan_amount": {"value": given["sanctioned_amount"]}, "tenure_months": {"value": given["tenure_months"]}}}
    if not res.get("policy") or sv.not_covered(res["policy"], v.needs):
        return "uncovered"
    return "outside" if sv.breaches(sv.attributes(s), res["caps"]) else "within"


async def with_documents(d: dict) -> dict:
    """A loan whose documents are against policy is not shown as within it."""
    for x in d["cases"]:
        _, s = sv._case(x["case_id"])
        if x["policy"] == "within" and (s.get("papers_read") or s.get("papers_removed")) and (await sv.evidence().match.match(s))["outside"]:
            x["policy"] = "documents"
    return d


def desk_parts(c: dict, s: dict) -> bool:
    return bool(sv.desk().parts(c, s))


# ---------------------------------------------------------------- history
NAMES = {"JEV_DRAFT": "Draft letter written", "RL_QVALUES": "Suggestion worked out", "RLHF_UPDATE": "Learned from the decision", "POLICY_CHECK": "Circulars checked", "CRITERIA_CHECK": "Loan rules checked", "CORE_WRITE_BACK": "Recorded in the practice core system", "WRITE_BACK": "Decision recorded",
         "LOS_AUTOFILL_SYNC": "Loan system filled in", "DOWNSTREAM_COMPLETE": "Money released", "HUMAN_APPROVE": "Approved as suggested", "HUMAN_OVERRIDE": "Decided differently from the suggestion", "OUTCOME": "Result after three months noted", "FIELDS_HEARD": "Details heard", "FIELD_CONFIRMED": "Detail confirmed", "CHECKLIST": "Paper ticked"}


def event_name(kind: str) -> str:
    text = NAMES.get(kind) or re.sub(r"^REQUEST_R-[0-9A-F]{6}_", "REQUEST_", kind).replace("_", " ").capitalize()
    return " ".join({"kyc": "KYC", "rera": "RERA", "emi": "EMI"}.get(w.lower(), w) for w in text.split())


def history(q: str = "", limit: int = 150, check: bool = True) -> dict:
    q = q.strip()
    rows = [e for e in ledger.entries(None, 2000 if q else limit * 3) if e["event_type"] != "STAGE_TRANSITION"]  # internal steps are still in the tamper check
    names = {r["case_id"]: r["applicant_name"] for r in get_db().execute("SELECT case_id, applicant_name FROM cases")}
    out = [{"at": e["ts"], "what": event_name(e["event_type"]), "case": e["case_id"], "name": names.get(e["case_id"], ""), "who": e["actor"]} for e in rows]
    if q:
        out = [r for r in out if q.lower() in f"{r['what']} {r['case']} {r['name']} {r['who']}".lower()]
    return {"rows": out[:limit], "check": ledger.verify() if check else None}


# ---------------------------------------------------------------- learning
def note_outcome(case_id: str, overdue: int, months: int) -> None:
    """How the loan went after three months goes back to the part that makes suggestions, as Decision Command does."""
    if months < 3 or sm.get_case(case_id, include_docs=False)["stage_meta"].get("outcome_noted"):
        return
    clean_file = not get_db().execute("SELECT 1 FROM audit_ledger WHERE case_id=? AND event_type='FILE_WAITING'", (case_id,)).fetchone()
    sm.set_meta(case_id, {"outcome_noted": True})
    sm.record_outcome(case_id, ftr_7d=clean_file, dpd_90d=30 * overdue)


def learning() -> dict:
    g = governance_stats()
    return {"decisions": g["approvals"] + g["overrides"], "agreed": g["approvals"], "changed": g["overrides"], "share": g["acceptance_rate"], "results": g["outcomes"], "examples": episodic_memory.count(), "made_up": get_db().execute("SELECT COUNT(*) AS n FROM episodic_memory WHERE source='seed'").fetchone()["n"]}


# ---------------------------------------------------------------- what if
def limits_to_try() -> list[dict]:
    out = []
    for x in LOANS.values():
        for name, v in x.variants.items():
            out.append({"app": v.app, "label": f"{x.label}{f', {name.lower()}' if name else ''}", "limits": [{"key": k, "label": CHECKS[k][0], "unit": CHECKS[k][2]} for k in v.needs]})
    return out


async def what_if(app: str, limit: str, value: float) -> dict:
    """How many past and waiting loans would fall on the other side of one limit. Nothing is changed."""
    v = next((v for x in LOANS.values() for v in x.variants.values() if v.app == app), None)
    if not v or limit not in v.needs or not 0 <= value <= 1000:
        raise sv.Problem("Choose a loan, one of its limits and a number.", 422)
    now = (await sv.judge(v.app, "What if", v.domain, (limit,), {}))["caps"].get(limit)
    fig, up = CHECKS[limit][1], limit.startswith("max_")
    ok = lambda x, lim: x <= lim if up else x >= lim

    def count(figures: list[float]) -> dict:
        return {"all": len(figures), "now": None if now is None else sum(ok(x, now) for x in figures), "then": sum(ok(x, value) for x in figures)}
    past = [a[fig] for r in episodic_memory.load_app(app) if (a := json.loads(r["attrs_json"])).get(fig) is not None and r["source"] == "seed"]
    real = [a[fig] for r in get_db().execute("SELECT case_id, base_attrs FROM cases WHERE app_code=?", (app,)) if (a := json.loads(r["base_attrs"])).get(fig) is not None]
    return {"limit": CHECKS[limit][0], "unit": CHECKS[limit][2], "now": now, "then": value, "practice": count(past), "real": count(real)}


# ---------------------------------------------------------------- the system
async def system(policy: str, helper: str, speech: bool) -> list[dict]:
    h = await bridge.get_bridge().health()
    up = h.get("status") == "ok"
    return [{"what": "Policy service", "ok": up, "says": {"practice": "Practice circulars, no Docker", "built_in": "SF Intelligence, inside Saarathi", "sf_intelligence": "A separate SF Intelligence"}[policy] + ("" if up else ". Not answering: backup limits are in use and nothing passes")},
            {"what": "Safety switch for the policy service", "ok": h["breaker"]["state"] == "closed", "says": "Ready" if h["breaker"]["state"] == "closed" else "On, because the service failed. It tries again by itself"},
            {"what": "Help with speech", "ok": True, "says": {"offline": "Built-in rules only. Nothing leaves this computer", "claude": "Claude, after names and numbers are hidden", "onprem": "The company's own model, after names and numbers are hidden"}[helper]},
            {"what": "Listening", "ok": speech, "says": "On this computer" if speech else "Not installed. Run ./start.sh --voice once to add it"},
            {"what": "AI-written policy answers", "ok": True, "says": "On" if os.environ.get("OPENROUTER_API_KEY") else "Off. Answers are quoted from the circulars"},
            {"what": "History", "ok": ledger.verify()["valid"], "says": "Complete and unchanged" if ledger.verify()["valid"] else "Something was changed. Stop and find out why"}]
