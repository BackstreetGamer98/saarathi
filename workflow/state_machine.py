"""Idempotent case state machine + HITL commit with optimistic locking + audit ledger.

INGESTED -> CRITERIA_CHECKED -> POLICY_DELTA_READY -> RL_SCORED -> DRAFT_ENTERED -> WAITING_FOR_HUMAN -> COMMITTED
SAFETY INVARIANT: run_pipeline() can never reach COMMITTED. Only approve()/override() – explicit human sign-off carrying the
case `version` the human saw – may commit; a stale version or a second concurrent sign-off raises ConflictError (HTTP 409)."""
from __future__ import annotations

import hashlib
import json
import time
import uuid
from typing import Any, Optional

from config.db import get_db, locked
from config.settings import settings
from connectors.oracle_connector import get_oracle
from brain import llm_router
from engine import context_analyzer, episodic_memory, jev_client
from engine.jev_client import decision_tokens, fill_form
from engine.policy_bridge import get_bridge
from engine.runtime import get_agent, get_reward_model
from ingestion.okf_pipeline import ingest_bytes, okf_to_attributes
from registry.app_manifest_engine import AppManifest, get_app
from rl_core.policy_mask import PolicyLimits, action_mask
from rl_core.trajectories import baseline_caps
from workflow import downstream, ledger

STATES = ["INGESTED", "CRITERIA_CHECKED", "POLICY_DELTA_READY", "RL_SCORED", "DRAFT_ENTERED", "WAITING_FOR_HUMAN", "COMMITTED"]


class ConflictError(Exception):
    """HTTP 409"""


class NotFoundError(KeyError):
    pass


def _init():
    get_db().execute("""CREATE TABLE IF NOT EXISTS cases(
        case_id TEXT PRIMARY KEY, app_code TEXT NOT NULL, branch_code TEXT NOT NULL, applicant_name TEXT, state TEXT NOT NULL, version INTEGER NOT NULL,
        base_attrs TEXT NOT NULL, okf_docs TEXT NOT NULL DEFAULT '[]', result TEXT, input_hash TEXT, draft_id TEXT, committed TEXT,
        user_role TEXT DEFAULT 'manager', created_at REAL NOT NULL, updated_at REAL NOT NULL)""")
    get_db().execute("CREATE INDEX IF NOT EXISTS ix_cases_state ON cases(state)")
    try:
        get_db().execute("ALTER TABLE cases ADD COLUMN stage_meta TEXT")
    except Exception:  # column already there
        pass


def _row(case_id: str) -> dict:
    _init()
    r = get_db().execute("SELECT * FROM cases WHERE case_id=?", (case_id,)).fetchone()
    if not r:
        raise NotFoundError(case_id)
    d = dict(r)
    for k in ("base_attrs", "okf_docs", "result", "committed", "stage_meta"):
        d[k] = json.loads(d[k]) if d.get(k) else (None if k in ("result", "committed") else ({} if k in ("base_attrs", "stage_meta") else []))
    return d


def stage_of(d: dict) -> str:
    """Employee-facing lifecycle stage."""
    com, meta = d.get("committed"), d.get("stage_meta") or {}
    if com:
        if (com.get("downstream") or {}).get("downstream_status") == "DISBURSED_AND_ACTIVE":
            return "DISBURSED_ACTIVE"
        return "MODIFIED" if com["decision"] == "OVERRIDE" and (com.get("diff") or com.get("action_changed")) else "APPROVED_SYNCED"
    if d.get("user_role") == "employee" and not meta.get("submitted_at"):
        return "DRAFT"
    return "WITH_MANAGER"


def _cust_id(d: dict) -> str:
    cid = (d.get("stage_meta") or {}).get("customer", {}).get("customer_id")
    return cid or f"CUST-{int(hashlib.sha1(d['case_id'].encode()).hexdigest(), 16) % 9000 + 1000}"


def get_case(case_id: str, include_docs: bool = True) -> dict:
    d = _row(case_id)
    d["stage"] = stage_of(d)
    d["customer"] = {**(d["stage_meta"].get("customer") or {}), "customer_id": _cust_id(d)}
    d["staff_edits"] = d["stage_meta"].get("staff_edits") or {}
    d["field_note"] = d["stage_meta"].get("field_note")
    d["los_sync"] = (d["committed"] or {}).get("los_sync")
    if d["committed"] and d["committed"].get("downstream"):
        d.update(d["committed"]["downstream"])
    if not include_docs:
        d["okf_docs"] = [{"document_id": x["document_id"], "filename": x["filename"], "sha256_hash": x["sha256_hash"], "source_type": x["source_type"]} for x in d["okf_docs"]]
    return d


def list_cases(branch: Optional[str] = None, app_code: Optional[str] = None, state: Optional[str] = None, limit: int = 500) -> list[dict]:
    _init()
    q, args, cond = "SELECT case_id, app_code, branch_code, applicant_name, state, version, created_at, updated_at, result, user_role, stage_meta FROM cases", [], []
    for col, v in (("branch_code", branch), ("app_code", app_code), ("state", state)):
        if v and v != "ALL":
            cond.append(f"{col}=?")
            args.append(v)
    if cond:
        q += " WHERE " + " AND ".join(cond)
    q += " ORDER BY created_at ASC LIMIT ?"
    out = []
    for r in get_db().execute(q, (*args, limit)):
        d = dict(r)
        res = json.loads(d.pop("result") or "null") or {}
        meta = json.loads(d.pop("stage_meta") or "{}")
        d["draft"] = d.pop("user_role") == "employee" and not meta.get("submitted_at") and d["state"] != "COMMITTED"
        d["summary"] = {"recommended": (res.get("rl") or {}).get("recommended", {}).get("name"), "confidence": (res.get("rl") or {}).get("confidence"),
                        "amount": res.get("amount"), "criteria": (res.get("criteria") or {}).get("overall"), "violations": len((res.get("rl") or {}).get("violations") or []),
                        "degraded": (res.get("policy") or {}).get("degraded"), "q_best": max([a["score"] for a in (res.get("rl") or {}).get("actions", []) if a["allowed"]] or [0])}
        out.append(d)
    return out


# ----------------------------------------------------------------------------- transitions
def _write_state(case_id: str, new_state: str, result: Optional[dict] = None, input_hash: Optional[str] = None, draft_id: Optional[str] = None, touch_created: Optional[float] = None) -> int:
    with locked() as db:
        cur = db.execute("SELECT state, version FROM cases WHERE case_id=?", (case_id,)).fetchone()
        if not cur:
            raise NotFoundError(case_id)
        if cur["state"] == "COMMITTED":
            raise ConflictError("case already COMMITTED")
        if new_state == "COMMITTED":
            raise AssertionError("pipeline may never commit")  # structural guard for the HITL invariant
        sets, args = ["state=?", "version=version+1", "updated_at=?"], [new_state, time.time()]
        if result is not None:
            sets.append("result=?")
            args.append(json.dumps(result, default=str))
        if input_hash:
            sets.append("input_hash=?")
            args.append(input_hash)
        if draft_id:
            sets.append("draft_id=?")
            args.append(draft_id)
        db.execute(f"UPDATE cases SET {', '.join(sets)} WHERE case_id=?", (*args, case_id))
        ver = cur["version"] + 1
        ledger.append(case_id, "STAGE_TRANSITION", {"from": cur["state"], "to": new_state, "version": ver})
        return ver


def create_case(app_code: str, branch_code: str, attributes: dict, applicant_name: str = "", user_role: str = "manager", case_id: Optional[str] = None,
                created_at: Optional[float] = None, docs: Optional[list[dict]] = None) -> dict:
    _init()
    get_app(app_code)
    cid = case_id or f"CASE-{app_code[:6]}-{uuid.uuid4().hex[:6].upper()}"
    name = applicant_name or attributes.get("applicant_name", "") or attributes.get("dealer_name", "") or attributes.get("project_name", "") or "—"
    now = created_at or time.time()
    with locked() as db:
        db.execute("INSERT INTO cases(case_id,app_code,branch_code,applicant_name,state,version,base_attrs,okf_docs,user_role,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                   (cid, app_code, branch_code, name, "INGESTED", 1, json.dumps(attributes, default=str), json.dumps(docs or []), user_role, now, now))
        ledger.append(cid, "CASE_CREATED", {"app_code": app_code, "branch": branch_code, "attr_keys": sorted(attributes)}, actor="system")
    return get_case(cid)


def ingest_document(case_id: str, filename: str, data: bytes) -> dict:
    c = _row(case_id)
    if c["state"] == "COMMITTED":
        raise ConflictError("case already COMMITTED – cannot ingest new evidence")
    m = get_app(c["app_code"])
    doc = ingest_bytes(filename, data, m.okf_required_entities)
    docs = [d for d in c["okf_docs"] if d["sha256_hash"] != doc["sha256_hash"]] + [doc]
    with locked() as db:
        db.execute("UPDATE cases SET okf_docs=?, updated_at=? WHERE case_id=?", (json.dumps(docs, default=str), time.time(), case_id))
        ledger.append(case_id, "DOCUMENT_INGESTED", {"filename": filename, "sha256": doc["sha256_hash"], "source_type": doc["source_type"], "entities": len(doc["entities"]),
                                                     "missing_required": doc["validation"]["missing_required"], "warnings": doc["warnings"]}, actor="user")
    return doc


def _effective_attrs(c: dict, oracle_hist: dict, legal: Optional[dict], m: Optional[AppManifest] = None) -> tuple[dict, dict, list]:
    okf_attrs, prov, conflicts = okf_to_attributes(c["okf_docs"])
    attrs = {**c["base_attrs"], **okf_attrs}
    sources = {k: ("okf" if k in okf_attrs else "case") for k in attrs}
    fn = (c.get("stage_meta") or {}).get("field_note") or {}
    for fk, ak in (("ltv", "ltv"), ("foir", "foir"), ("cibil", "cibil_score"), ("loan_amount", "loan_amount")):  # RM field note: the manager's latest on-ground read wins
        v = (fn.get("figures") or {}).get(fk)
        if v is not None:
            attrs[ak], sources[ak] = v, "field_note"
    s = oracle_hist.get("summary", {})
    derived = {}
    if s.get("available"):
        dpd = oracle_hist.get("dpd36", [])
        derived["clean_track_months"] = s["clean_months_36m"]
        derived["dpd_24m_max"] = max([d["dpd"] for d in dpd[-24:]] or [0])
        derived["max_dpd_36m"] = s["max_dpd_36m"]
    if legal:
        derived.update({"rera_valid": bool(legal["rera_valid"]), "litigation_count": legal["litigation_count"], "ec_clean": bool(legal["ec_clean"]), "chain_of_title_years": legal["chain_years"]})
    relevant = None
    if m is not None:  # only enrich with Oracle facts the app actually uses (keeps RL features clean)
        relevant = {r.field for r in m.criteria_rules} | {(f.source or f.key).lstrip("@") for f in m.target_form_schema} | set(m.seed_profile)
    for k, v in derived.items():
        if relevant is not None and k not in relevant:
            continue
        if k not in attrs or attrs[k] is None:
            attrs[k], sources[k] = v, "oracle"
    if "ltv" not in attrs:
        la, av = attrs.get("loan_amount"), attrs.get("asset_value") or attrs.get("property_value")
        if isinstance(la, (int, float)) and isinstance(av, (int, float)) and av:
            attrs["ltv"], sources["ltv"] = round(100 * la / av, 1), "derived"
    return attrs, {"sources": sources, "provenance": prov}, conflicts


def build_summary(m: AppManifest, attrs: dict) -> str:
    bits = []
    for k, lab in (("loan_amount", "loan amount"), ("ltv", "LTV %"), ("foir", "FOIR %"), ("cibil_score", "CIBIL score"), ("tenure_years", "tenure years"), ("property_type", "property type"),
                   ("vehicle_age_years", "vehicle age years"), ("current_dpd", "DPD"), ("docs_complete_pct", "document completeness %")):
        if attrs.get(k) is not None:
            bits.append(f"{lab} {attrs[k]}")
    return f"{m.app_name} case. " + ", ".join(bits)


def _input_hash(c: dict) -> str:
    m = get_app(c["app_code"])
    payload = json.dumps([c["base_attrs"], [d["sha256_hash"] for d in c["okf_docs"]], m.model_dump(), bool(settings.sf_intel_role_token), llm_router.fingerprint(), c["branch_code"], (c.get("stage_meta") or {}).get("field_note")], sort_keys=True, default=str)
    return hashlib.sha256(payload.encode()).hexdigest()


async def run_pipeline(case_id: str, force: bool = False, jev_transport=None) -> dict:
    """Runs until WAITING_FOR_HUMAN and STOPS. Idempotent: unchanged inputs on a waiting case are a no-op."""
    c = _row(case_id)
    if c["state"] == "COMMITTED":
        raise ConflictError("case already COMMITTED")
    ih = _input_hash(c)
    if not force and c["state"] == "WAITING_FOR_HUMAN" and c["input_hash"] == ih:
        return get_case(case_id)
    m = get_app(c["app_code"])
    ora = get_oracle()
    t_all, stage_log = time.time(), []

    def tick(name, t0):
        stage_log.append({"stage": name, "ms": round((time.time() - t0) * 1000, 1)})

    # ---- INGESTED: evidence + federated Oracle reads
    t0 = time.time()
    hist = ora.borrower_history(c["base_attrs"].get("borrower_id") or c["case_id"])
    legal = ora.legal_records(c["base_attrs"].get("property_ref") or c["case_id"]) if m.cluster in ("Legal & Tech", "Credit", "Origination") else None
    try:
        tpl_rows = ora.run_template(m.oracle_query_template, {"borrower_id": c["base_attrs"].get("borrower_id") or c["case_id"], "case_id": case_id, **{k: v for k, v in c["base_attrs"].items() if isinstance(v, (str, int, float))}})
    except Exception as e:  # a bad manifest query must not break the pipeline; it is surfaced
        tpl_rows = [{"error": f"{type(e).__name__}: {e}"}]
    attrs, evid, conflicts = _effective_attrs(c, hist, legal, m)
    amount = attrs.get(m.amount_field) or attrs.get("loan_amount")
    base_result: dict[str, Any] = {"attrs": attrs, "attr_sources": evid["sources"], "attr_provenance": evid["provenance"], "okf_conflicts": conflicts, "amount": amount,
                                   "oracle": {"history": hist, "legal": legal, "template_rows": tpl_rows[:5], "branch_mis": ora.branch_mis(c["branch_code"])},
                                   "okf_missing_required": sorted({k for d in c["okf_docs"] for k in d["validation"]["missing_required"]} - set(attrs)) if c["okf_docs"] else
                                   [k for k in m.okf_required_entities if k not in attrs]}
    _write_state(case_id, "INGESTED", base_result, ih)
    tick("INGESTED", t0)

    # ---- CRITERIA_CHECKED
    t0 = time.time()
    crit = context_analyzer.evaluate_criteria(m, attrs)
    base_result["criteria"] = crit
    ledger.append(case_id, "CRITERIA_CHECK", {"overall": crit["overall"], "counts": crit["counts"], "results": [(r["id"], r["status"]) for r in crit["results"]]})
    _write_state(case_id, "CRITERIA_CHECKED", base_result)
    tick("CRITERIA_CHECKED", t0)

    # ---- POLICY_DELTA_READY: dual-domain SF Intelligence + episodic precedents + situation delta
    t0 = time.time()
    policy = await get_bridge().evaluate(m, build_summary(m, attrs), attrs, c["user_role"], c["branch_code"])
    caps = policy["hard_caps"] or ({} if not policy.get("degraded") else baseline_caps(m))
    prec = context_analyzer.precedents(m, attrs, case_id)
    base_result.update({"policy": policy, "caps": caps, "precedents": prec})
    ledger.append(case_id, "POLICY_CHECK", {"domains": policy["domains_queried"], "source": policy["source"], "degraded": policy["degraded"], "rbac_filtered": policy["rbac_filtered"], "caps": caps,
                                            "n_for": len(policy["policies_for"]), "n_against": len(policy["policies_against"]), "deviation_authority": policy["deviation_authority"],
                                            "deviation_authority_source": policy["deviation_authority_source"], "precedents": [(p["case_id"], p["similarity"]) for p in prec]})
    _write_state(case_id, "POLICY_DELTA_READY", base_result)
    tick("POLICY_DELTA_READY", t0)

    # ---- RL_SCORED: masked Q-values + SHAP
    t0 = time.time()
    actions = [a.model_dump() for a in m.candidate_actions]
    rl = get_agent().recommend(m.app_code, attrs, actions, caps)
    base_result["rl"] = rl
    ledger.append(case_id, "RL_QVALUES", {"recommended": rl["recommended"]["name"], "confidence": rl["confidence"], "actions": [(a["name"], a["q"], a["reward_model"], a["allowed"]) for a in rl["actions"]],
                                          "violations": rl["violations"], "drivers": [(d["feature"], d["contribution"]) for d in rl["drivers"][:6]]})
    _write_state(case_id, "RL_SCORED", base_result)
    tick("RL_SCORED", t0)

    # ---- DRAFT_ENTERED: LLM rationale + auto-filled form, staged (NOT committed)
    t0 = time.time()
    ctx = {"attrs": attrs, "criteria": crit, "policy": policy, "recommended": rl["recommended"], "violations": rl["violations"], "precedents": prec, "drivers": rl["drivers"], "caps": caps}
    jev = await llm_router.generate(m, ctx, transport=jev_transport)
    fnote = (c.get("stage_meta") or {}).get("field_note")
    if fnote:  # field-note evidence: figures were auto-filled above; surface its risk flags + the verdict_policy answer next to the engine's own
        v = fnote["verdict"]
        jev.risk_flags = list(dict.fromkeys(jev.risk_flags + [f"FIELD_NOTE: {f}" for f in fnote["risk_flags"]] + [f"FIELD_NOTE_VERDICT: {v['decision']}" + (f" ({'; '.join(v['reasons'])})" if v["decision"] != "approve" else "")]))
        base_result["field_note"] = fnote
    tokens = decision_tokens(m, attrs, rl["recommended"], caps, policy, jev.rationale)
    form = {**fill_form(m, attrs, tokens), **{k: v for k, v in jev.form_draft.items() if v is not None}}
    wb = {"mode": m.write_back_mode, "committed": False}
    draft_id = None
    if m.write_back_mode == "ORACLE_STAGING":
        draft_id = ora.stage_draft(case_id, m.app_code, c["version"], {"form": form, "decision": rl["recommended"]["name"]})
        wb.update({"table": "ai_draft_staging", "draft_id": draft_id, "status": "DRAFT"})
    elif m.write_back_mode == "PROXY_DRAWER":
        wb.update({"drawer": f"/api/v1/drawer/{case_id}", "portal_host": m.portal_host, "status": "DRAFT_READY_FOR_DRAWER"})
    else:
        wb.update({"endpoint": f"REST:{m.app_code}", "status": "PAYLOAD_PREPARED_NOT_SENT"})
    base_result.update({"jev": jev.model_dump(), "form_draft": form, "write_back": wb, "stage_log": stage_log})
    ledger.append(case_id, "JEV_DRAFT", {"mode": jev.mode, "degraded_from": jev.degraded_from, "flags": jev.risk_flags[:10], "form_keys": sorted(form), "write_back": wb})
    _write_state(case_id, "DRAFT_ENTERED", base_result, draft_id=draft_id)
    tick("DRAFT_ENTERED", t0)

    # ---- WAITING_FOR_HUMAN: HARD STOP
    base_result["stage_log"] = stage_log + [{"stage": "WAITING_FOR_HUMAN", "ms": 0, "total_ms": round((time.time() - t_all) * 1000, 1)}]
    _write_state(case_id, "WAITING_FOR_HUMAN", base_result)
    return get_case(case_id)


# ----------------------------------------------------------------------------- human sign-off
def _diff(draft: dict, final: dict) -> list[dict]:
    out = []
    for k in sorted(set(draft) | set(final)):
        if str(draft.get(k)) != str(final.get(k)):
            out.append({"field": k, "ai_draft": draft.get(k), "human_final": final.get(k)})
    return out


def _commit(case_id: str, expected_version: int, reviewer: str, decision: str, final_action: Optional[str], final_form: Optional[dict], reason_tags: list[str], reason_text: str) -> dict:
    c = _row(case_id)
    res = c["result"] or {}
    if c["state"] != "WAITING_FOR_HUMAN":
        raise ConflictError(f"case is {c['state']}, not WAITING_FOR_HUMAN")
    m = get_app(c["app_code"])
    rl = res["rl"]
    names = [a["name"] for a in rl["actions"]]
    rec_idx = rl["recommended_index"]
    final_name = final_action or rl["recommended"]["name"]
    if final_name not in names:
        raise ValueError(f"unknown action {final_name}")
    fidx = names.index(final_name)
    allowed = [a["allowed"] for a in rl["actions"]]
    deviation = not allowed[fidx]
    if deviation and "POLICY_DEVIATION" not in reason_tags:
        raise ValueError("selected action breaches SF Intelligence hard caps – add reason tag POLICY_DEVIATION (with deviation authority sign-off)")
    draft = res.get("form_draft", {})
    form = final_form if final_form is not None else draft
    if decision == "APPROVE":
        form, fidx, final_name = draft, rec_idx, rl["recommended"]["name"]
    diff = _diff(draft, form) if decision == "OVERRIDE" else []
    committed = {"decision": decision, "reviewer": reviewer, "final_action": final_name, "recommended_action": rl["recommended"]["name"], "final_form": form, "diff": diff,
                 "action_changed": fidx != rec_idx, "reason_tags": reason_tags, "reason_text": reason_text, "policy_deviation": deviation, "committed_at": time.time()}
    with locked() as db:
        seq = db.execute("SELECT COUNT(*) AS n FROM cases WHERE committed IS NOT NULL").fetchone()["n"] + 1
        committed["downstream"] = downstream.build(m, c, res, committed, seq)
        cur = db.execute("UPDATE cases SET state='COMMITTED', version=version+1, committed=?, updated_at=? WHERE case_id=? AND version=? AND state='WAITING_FOR_HUMAN'",
                         (json.dumps(committed, default=str), time.time(), case_id, expected_version))
        if cur.rowcount == 0:
            now = db.execute("SELECT state, version FROM cases WHERE case_id=?", (case_id,)).fetchone()
            raise ConflictError(f"version conflict: you signed {expected_version}, case is now v{now['version']} / {now['state']}")
        newv = expected_version + 1
        get_oracle().insert_core_row(committed["downstream"]["oracle_staging_row"])
        ledger.append(case_id, "CORE_WRITE_BACK", {"commit_ref_id": committed["downstream"]["commit_ref_id"], "status": "COMMITTED_TO_CORE", "screen": committed["downstream"]["downstream_screen_type"]}, actor=reviewer)
        ledger.append(case_id, "HUMAN_APPROVE" if decision == "APPROVE" else "HUMAN_OVERRIDE", {k: committed[k] for k in ("reviewer", "final_action", "recommended_action", "diff", "reason_tags", "reason_text", "policy_deviation")}
                      | {"expected_version": expected_version, "new_version": newv}, actor=reviewer)
        ledger.append(case_id, "STAGE_TRANSITION", {"from": "WAITING_FOR_HUMAN", "to": "COMMITTED", "version": newv}, actor=reviewer)
        wb = res.get("write_back", {})
        if wb.get("mode") == "ORACLE_STAGING" and c.get("draft_id"):
            get_oracle().mark_signed(c["draft_id"], reviewer, {"form": form, "decision": final_name})
        ledger.append(case_id, "WRITE_BACK", {"mode": wb.get("mode"), "draft_id": c.get("draft_id"), "status": "HUMAN_SIGNED_RELEASED_TO_TARGET" if wb.get("mode") != "REST_API" else "REST_PAYLOAD_RELEASED (simulated)"}, actor=reviewer)
    # ---- live RLHF (outside the commit transaction; a failure here must not undo the sign-off)
    rm = get_reward_model()
    attrs = res["attrs"]
    actions = [{"name": a["name"], "kind": a["kind"]} for a in rl["actions"]]
    fb = rm.feedback("APPROVE" if decision == "APPROVE" else "OVERRIDE", case_id, c["app_code"], attrs, actions, rec_idx, fidx, reviewer,
                     payload={"diff": diff, "tags": reason_tags, "final_action": final_name}, allowed=allowed)
    ledger.append(case_id, "RLHF_UPDATE", {k: fb[k] for k in ("kind", "reward", "loss_before", "loss_after", "param_delta", "update_ms", "rm_reward_recommended_before", "rm_reward_recommended_after")}, actor="rlhf")
    probs = {a["name"]: a["prob"] for a in rl["actions"]}
    episodic_memory.add(case_id, c["app_code"], attrs, final_name, actions[fidx]["kind"], 1.0 if decision == "APPROVE" else -0.5, "human", propensity=max(0.2, probs.get(final_name, 0.4)),
                        override_tags=reason_tags if decision == "OVERRIDE" else None)
    try:
        from engine.runtime import _paths
        get_reward_model().save(_paths()[1])
    except Exception:
        pass
    los_payload = None
    try:  # LOS write-back fires the moment the manager signs; a failure here must never undo the sign-off
        from workflow import los
        kinds = {a["name"]: a["kind"] for a in rl["actions"]}
        los_payload = los.sync(case_id, actor=reviewer) if kinds.get(final_name) in los.APPROVING else los.payload_for(case_id)
    except Exception as e:
        ledger.append(case_id, "LOS_AUTOFILL_ERROR", {"error": f"{type(e).__name__}: {str(e)[:160]}"}, actor="system")
    return {"case": get_case(case_id), "rlhf": fb, "committed": committed, "los": los_payload}


def approve(case_id: str, expected_version: int, reviewer: str = "branch.manager") -> dict:
    return _commit(case_id, expected_version, reviewer, "APPROVE", None, None, [], "")


def override(case_id: str, expected_version: int, reviewer: str = "branch.manager", final_action: Optional[str] = None, final_form: Optional[dict] = None,
             reason_tags: Optional[list[str]] = None, reason_text: str = "") -> dict:
    return _commit(case_id, expected_version, reviewer, "OVERRIDE", final_action, final_form, reason_tags or [], reason_text)


def record_outcome(case_id: str, ftr_7d: Optional[bool] = None, dpd_90d: Optional[int] = None) -> dict:
    c = _row(case_id)
    if c["state"] != "COMMITTED":
        raise ConflictError("outcomes can only be recorded for COMMITTED cases")
    n = episodic_memory.set_outcome(case_id, ftr_7d, dpd_90d)
    row = get_db().execute("SELECT outcome_reward FROM episodic_memory WHERE case_id=? AND source!='seed' ORDER BY id DESC LIMIT 1", (case_id,)).fetchone()
    reward = row["outcome_reward"] if row else None
    res, rl = c["result"], c["result"]["rl"]
    names = [a["name"] for a in rl["actions"]]
    final_idx = names.index(c["committed"]["final_action"])
    actions = [{"name": a["name"], "kind": a["kind"]} for a in rl["actions"]]
    fb = None
    if reward is not None:
        fb = get_reward_model().feedback("OUTCOME", case_id, c["app_code"], res["attrs"], actions, rl["recommended_index"], final_idx, "outcome", outcome_reward=reward,
                                         allowed=[a["allowed"] for a in rl["actions"]], payload={"ftr_7d": ftr_7d, "dpd_90d": dpd_90d})
    ledger.append(case_id, "OUTCOME", {"ftr_7d": ftr_7d, "dpd_90d": dpd_90d, "reward": reward, "memory_rows": n}, actor="outcome-feed")
    return {"reward": reward, "rlhf": fb, "memory_rows": n}



# ----------------------------------------------------------------------------- customers (employee workspace) + downstream
def set_meta(case_id: str, patch: dict) -> dict:
    with locked() as db:
        r = db.execute("SELECT stage_meta FROM cases WHERE case_id=?", (case_id,)).fetchone()
        if not r:
            raise NotFoundError(case_id)
        meta = {**(json.loads(r["stage_meta"]) if r["stage_meta"] else {}), **patch}
        db.execute("UPDATE cases SET stage_meta=?, updated_at=? WHERE case_id=?", (json.dumps(meta, default=str), time.time(), case_id))
    return meta


async def apply_field_note(case_id: str, note: str, actor: str = "branch.manager") -> dict:
    """Unstructured RM / field-visit note -> tuned Gemma extraction -> verdict_policy -> auto-filled attrs -> full pipeline re-run."""
    import asyncio
    from brain import field_note
    c = _row(case_id)
    if c["state"] == "COMMITTED":
        raise ConflictError("case already COMMITTED - a decided file cannot take new evidence")
    ex = await asyncio.to_thread(field_note.extract, note)
    ex = {**ex, "note": note.strip()[:3000], "at": time.time(), "by": actor}
    set_meta(case_id, {"field_note": ex})
    name = ex["figures"].get("applicant")
    if name and c["applicant_name"] in ("", "—", None):
        with locked() as db:
            db.execute("UPDATE cases SET applicant_name=? WHERE case_id=?", (name, case_id))
    ledger.append(case_id, "FIELD_NOTE_EXTRACTED", {"engine": ex["engine"], "figures": ex["figures"], "sources": ex["sources"], "verdict": ex["verdict"]["decision"], "reasons": ex["verdict"]["reasons"],
                                                    "risk_flags": ex["risk_flags"], "model_decision_overridden": ex["decision_overridden"], "note_chars": ex["note_chars"]}, actor=actor)
    case = await run_pipeline(case_id, force=True)
    return {"extraction": ex, "case": case}


def submit_case(case_id: str, staff_edits: Optional[dict] = None, actor: str = "employee") -> dict:
    c = _row(case_id)
    if c["state"] != "WAITING_FOR_HUMAN":
        raise ConflictError(f"case is {c['state']}; only a prepared case can be sent to the manager")
    set_meta(case_id, {"submitted_at": time.time(), "staff_edits": staff_edits or {}})
    ledger.append(case_id, "SUBMITTED_TO_MANAGER", {"staff_edits": sorted((staff_edits or {}))}, actor=actor)
    return get_case(case_id)


def _update_downstream(case_id: str, fn) -> dict:
    with locked() as db:
        r = db.execute("SELECT committed FROM cases WHERE case_id=?", (case_id,)).fetchone()
        if not r:
            raise NotFoundError(case_id)
        com = json.loads(r["committed"]) if r["committed"] else None
        if not com or not com.get("downstream"):
            raise ConflictError("case has no post-approval record yet – a manager must decide first")
        fn(com["downstream"])
        db.execute("UPDATE cases SET committed=?, updated_at=? WHERE case_id=?", (json.dumps(com, default=str), time.time(), case_id))
    return get_case(case_id)


def toggle_check(case_id: str, item_id: str, done: bool) -> dict:
    def f(ds):
        if ds["downstream_status"] == "DISBURSED_AND_ACTIVE":
            raise ConflictError("already completed")
        it = next((x for x in ds["pre_disbursement_checklist"] if x["id"] == item_id), None)
        if not it:
            raise ValueError(f"unknown checklist item {item_id}")
        it["done"] = bool(done)
    return _update_downstream(case_id, f)


def complete_downstream(case_id: str, actor: str = "cpc.officer") -> dict:
    def f(ds):
        if ds["downstream_status"] == "DISBURSED_AND_ACTIVE":
            raise ConflictError("already completed")
        if ds["downstream_status"] != "PENDING_CPC_RELEASE":
            raise ConflictError("nothing to release – this case was not sanctioned")
        for it in ds["pre_disbursement_checklist"]:
            it["done"] = True
        ds["downstream_status"] = "DISBURSED_AND_ACTIVE"
        ds["completed_at"] = time.time()
        ds["completed_by"] = actor
        ds["disbursement_ref"] = "SF-DSB-" + ds["commit_ref_id"].split("SF-CMT-")[1]
    out = _update_downstream(case_id, f)
    ledger.append(case_id, "DOWNSTREAM_COMPLETE", {"status": "DISBURSED_AND_ACTIVE", "disbursement_ref": out["disbursement_ref"]}, actor=actor)
    return out


def list_customers(branch: Optional[str] = None, stage: Optional[str] = None, q: str = "") -> list[dict]:
    _init()
    sql, args = "SELECT * FROM cases", []
    if branch and branch != "ALL":
        sql, args = sql + " WHERE branch_code=?", [branch]
    out, ql = [], q.strip().lower()
    for r in get_db().execute(sql + " ORDER BY updated_at DESC", tuple(args)):
        d = dict(r)
        for k in ("base_attrs", "committed", "stage_meta", "result"):
            d[k] = json.loads(d[k]) if d.get(k) else ({} if k in ("base_attrs", "stage_meta") else None)
        st = stage_of(d)
        if stage and stage != "ALL" and st != stage:
            continue
        cust = {**(d["stage_meta"].get("customer") or {}), "customer_id": _cust_id(d)}
        try:
            m = get_app(d["app_code"])
        except KeyError:
            continue
        res = d["result"] or {}
        attrs = res.get("attrs") or d["base_attrs"]
        ds = (d["committed"] or {}).get("downstream") or {}
        row = {"customer_id": cust["customer_id"], "case_id": d["case_id"], "name": d["applicant_name"], "mobile": cust.get("mobile"), "app_code": d["app_code"], "app_name": m.app_name,
               "cluster": m.cluster, "branch_code": d["branch_code"], "amount": res.get("amount") or attrs.get("loan_amount"),
               "tenure_months": attrs.get("tenure_months") or (round(attrs["tenure_years"] * 12) if attrs.get("tenure_years") else None),
               "stage": st, "state": d["state"], "version": d["version"], "downstream_status": ds.get("downstream_status"), "commit_ref_id": ds.get("commit_ref_id"), "updated_at": d["updated_at"]}
        if ql and ql not in f"{row['name']} {row['customer_id']} {row['case_id']} {row['mobile'] or ''} {row['app_name']}".lower():
            continue
        out.append(row)
    return out


def _digits(prefix: str, taken: set[str], rng) -> str:
    for _ in range(200):
        v = f"{prefix}-{rng.randint(1000, 9999)}"
        if v not in taken:
            return v
    raise RuntimeError("id space exhausted")


async def create_customer(customer_name: str, mobile: str, branch_code: str, app_code: str, requested_amount: float, tenure_months: int, credit_score: Optional[int] = None,
                          use_sample_docs: bool = True, notes: str = "", user_role: str = "employee", seed: Optional[int] = None, created_via: str = "employee_intake") -> dict:
    """New customer intake: attributes + sample bank/KYC/bureau docs -> OKF -> SF Intelligence -> Jev + masked RL -> auto-filled form draft."""
    import csv
    import io
    import random

    from rl_core.trajectories import gen_attrs
    from seed.seed_data import _seed_borrower

    m = get_app(app_code)
    _init()
    rows = get_db().execute("SELECT case_id, stage_meta FROM cases").fetchall()
    taken_cases = {r["case_id"] for r in rows}
    taken_cust = set()
    for r in rows:
        if r["stage_meta"]:
            taken_cust.add((json.loads(r["stage_meta"]).get("customer") or {}).get("customer_id", ""))
    import zlib
    rng = random.Random(seed if seed is not None else zlib.crc32(f"{customer_name.strip().lower()}|{app_code}".encode()))  # same name + product -> same synthetic profile (repeatable demos)
    idrng = random.Random()  # ids use their own entropy so the borrower profile above stays repeatable
    cust_id, case_id = _digits("CUST", taken_cust, idrng), _digits("CASE", taken_cases, idrng)

    attrs = gen_attrs(m, rng)
    af = m.amount_field or "loan_amount"
    attrs[af] = requested_amount
    if "loan_amount" in attrs or af == "loan_amount":
        attrs["loan_amount"] = requested_amount
    if "tenure_years" in attrs:
        attrs["tenure_years"] = round(tenure_months / 12, 1)
    if "tenure_months" in attrs:
        attrs["tenure_months"] = tenure_months
    if credit_score is not None and "cibil_score" in attrs:
        attrs["cibil_score"] = credit_score
    av = attrs.get("asset_value") or attrs.get("property_value")
    if av and "ltv" in attrs:
        attrs["ltv"] = round(min(100 * requested_amount / av, 120), 1)
    attrs["applicant_name"] = customer_name
    bid = f"B-{cust_id}"
    attrs["borrower_id"] = bid
    score = attrs.get("cibil_score") or credit_score or 720
    _seed_borrower(get_oracle(), bid, max(0.0, min(0.9, (790 - float(score)) / 260)), rng, app_code[:3])
    if m.cluster in ("Legal & Tech", "Origination", "Credit"):
        attrs["property_ref"] = f"PR-{cust_id}"

    c = create_case(app_code, branch_code, attrs, customer_name, user_role=user_role, case_id=case_id)
    set_meta(case_id, {"customer": {"customer_id": cust_id, "name": customer_name, "mobile": mobile, "notes": notes, "requested_amount": requested_amount,
                                    "tenure_months": tenure_months, "credit_score": credit_score, "created_via": created_via}, "submitted_at": None})
    ledger.append(case_id, "CUSTOMER_CREATED", {"customer_id": cust_id, "app_code": app_code, "branch": branch_code, "sample_docs": use_sample_docs}, actor=user_role)
    if use_sample_docs:
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerows([["key", "value"], ["avg_monthly_balance", int(requested_amount * 0.06)], ["monthly_credits", int(requested_amount / max(tenure_months, 6) * 3.4)], ["emi_bounces_6m", 0 if score >= 700 else 2]])
        ingest_document(case_id, "sample_bank_statement.csv", buf.getvalue().encode())
        ingest_document(case_id, "sample_kyc.json", json.dumps({"customer_name": customer_name, "mobile": mobile, "kyc_status": "Verified"}).encode())
        ingest_document(case_id, "sample_cibil_report.json", json.dumps({"cibil_score": attrs.get("cibil_score", score)}).encode())
    return await run_pipeline(case_id, force=True)
