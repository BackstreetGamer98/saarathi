"""Old Decision Command API, kept only so its test suite can run. Saarathi does not serve it: these routes have no sign-in or role checks."""
from __future__ import annotations

import asyncio
import json
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from config.settings import ROOT, settings
from connectors.oracle_connector import OracleGuardError, get_oracle
from engine import episodic_memory
from engine.policy_bridge import get_bridge
from engine.runtime import get_agent
from proxy.inject import inject_drawer, mock_portal
from registry import app_manifest_engine as reg
from rl_core import ope_evaluator
from rl_core.reward_model import governance_stats
from seed.seed_data import BRANCHES
from workflow import ledger, state_machine as sm

FRONT = ROOT / "frontend" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI):
    reg.ensure_catalog()
    if os.environ.get("SF_SKIP_SEED") != "1":
        from seed.seed_data import seed_all
        rep = await seed_all()
        print("[startup] seeded:", {k: v for k, v in rep.items() if k != "rl"}, "| RL:", rep["rl"])
    else:
        from engine.runtime import bootstrap_rl
        if not get_agent().trained:
            bootstrap_rl(use_cache=True)  # loads the warm-start weights saved by the seed step (retrains only if the catalog changed)
    if settings.llm_provider == "gemma_cpu":
        import asyncio
        from brain.gemma_cpu_engine import warmup
        print("[startup] Gemma CPU warm-up:", await asyncio.to_thread(warmup))  # weights stay hot in RAM: zero cold start
    yield


app = FastAPI(title="SF Autonomous Decision & Branch Command OS", version="1.0", lifespan=lifespan)


@app.exception_handler(sm.ConflictError)
async def _conflict(_, e):
    return JSONResponse(status_code=409, content={"detail": str(e), "error": "conflict"})


@app.exception_handler(sm.NotFoundError)
async def _nf(_, e):
    return JSONResponse(status_code=404, content={"detail": f"not found: {e}"})


@app.exception_handler(ValueError)
async def _ve(_, e):
    return JSONResponse(status_code=422, content={"detail": str(e)})


@app.exception_handler(OracleGuardError)
async def _og(_, e):
    return JSONResponse(status_code=403, content={"detail": str(e)})


# ----------------------------------------------------------------------------- health / bridge
@app.get("/api/v1/health")
async def health():
    br = await get_bridge().health()
    return {"status": "ok", "time": time.time(), "jev_mode": settings.jev_mode, "port": settings.app_port, "bridge": br["status"],
            "rl_trained": get_agent().trained, "apps": len(reg.list_apps()), "ledger": ledger.verify()["valid"],
            "health_urls": ["/api/v1/health", "/api/v1/bridge/status", "/api/v1/audit/verify", "/docs"]}


@app.get("/api/v1/bridge/status")
async def bridge_status():
    return await get_bridge().health()


@app.get("/api/model-status")
@app.get("/api/v1/model-status")
async def model_status():
    from brain.llm_router import model_status as ms
    return ms()


class ExtractReq(BaseModel):
    text: str = Field(min_length=5, max_length=4000)
    app_code: str = "CV_UNDERWRITING"


@app.post("/api/v1/brain/extract")
async def brain_extract(req: ExtractReq):
    """Pass 1: Gemma extracts borrower fields, then SF Intelligence policy lookup is triggered."""
    from brain.gemma_cpu_engine import policy_lookup_from_text
    return await policy_lookup_from_text(req.text, req.app_code)


@app.get("/api/v1/config")
async def config():
    return {"jev_mode": settings.jev_mode, "llm_provider": settings.llm_provider, "jev_model": settings.jev_model_name, "sf_intel_url": settings.sf_intelligence_base_url, "role_token_configured": bool(settings.sf_intel_role_token),
            "branches": [{"code": k, "name": v} for k, v in BRANCHES.items()], "clusters": reg.CLUSTERS, "rl": get_agent().train_report}


# ----------------------------------------------------------------------------- apps / studio
@app.get("/api/v1/apps")
async def apps(cluster: Optional[str] = None):
    out = []
    for m in reg.list_apps():
        if cluster and m.cluster != cluster:
            continue
        out.append(m.model_dump())
    return out


@app.get("/api/v1/apps/schema")
async def apps_schema():
    return reg.manifest_schema()


@app.get("/api/v1/apps/{code}")
async def app_get(code: str):
    try:
        return reg.get_app(code).model_dump()
    except KeyError:
        raise HTTPException(404, f"unknown app {code}")


@app.post("/api/v1/apps", status_code=201)
async def app_register(request: Request, overwrite: bool = False):
    data = await request.json()
    try:
        m = reg.register_app(data, builtin=False, overwrite=overwrite)
    except ValidationError as e:
        return JSONResponse(status_code=422, content={"detail": "invalid manifest", "errors": json.loads(e.json())})
    except ValueError as e:
        return JSONResponse(status_code=409, content={"detail": str(e)})
    from engine.runtime import onboard_app
    cold = await asyncio.get_running_loop().run_in_executor(None, onboard_app, m)
    ledger.append(None, "APP_ONBOARDED", {"app_code": m.app_code, "cluster": m.cluster, "write_back_mode": m.write_back_mode, "n_rules": len(m.criteria_rules), "n_actions": len(m.candidate_actions), "cold_start": cold}, actor="studio")
    return m.model_dump()


@app.post("/api/v1/apps/validate")
async def app_validate(request: Request):
    try:
        m = reg.validate_manifest(await request.json())
        return {"valid": True, "manifest": m.model_dump()}
    except ValidationError as e:
        return {"valid": False, "errors": json.loads(e.json())}


class RuleTest(BaseModel):
    rule: dict
    attributes: dict


@app.post("/api/v1/apps/test-rule")
async def test_rule(req: RuleTest):
    return reg.evaluate_rule(req.rule, req.attributes)


# ----------------------------------------------------------------------------- cases
class CreateCase(BaseModel):
    app_code: str
    branch_code: str = "CHN001"
    applicant_name: str = ""
    attributes: dict[str, Any] = Field(default_factory=dict)
    user_role: str = "manager"
    run: bool = True


@app.post("/api/v1/cases", status_code=201)
async def case_create(req: CreateCase):
    try:
        reg.get_app(req.app_code)
    except KeyError:
        raise HTTPException(404, f"unknown app {req.app_code}")
    c = sm.create_case(req.app_code, req.branch_code, req.attributes, req.applicant_name, req.user_role)
    return await sm.run_pipeline(c["case_id"]) if req.run else c


class CreateCustomer(BaseModel):
    customer_name: str = Field(min_length=1, max_length=120)
    mobile: str = ""
    branch_code: str = "CHN001"
    app_code: str
    requested_amount: float = Field(gt=0)
    tenure_months: int = Field(gt=0, le=480)
    credit_score: Optional[int] = Field(default=None, ge=300, le=900)
    use_sample_docs: bool = True
    notes: str = ""


@app.post("/api/v1/cases/create", status_code=201)
async def customer_create(req: CreateCustomer):
    try:
        reg.get_app(req.app_code)
    except KeyError:
        raise HTTPException(404, f"unknown app {req.app_code}")
    return await sm.create_customer(**req.model_dump())


@app.get("/api/v1/customers")
async def customers(branch: Optional[str] = None, stage: Optional[str] = None, q: str = ""):
    return sm.list_customers(branch, stage, q)


class Submit(BaseModel):
    staff_edits: dict[str, Any] = Field(default_factory=dict)


@app.post("/api/v1/cases/{case_id}/submit")
async def case_submit(case_id: str, s: Submit):
    return sm.submit_case(case_id, s.staff_edits)


class Check(BaseModel):
    item_id: str
    done: bool = True


@app.post("/api/v1/cases/{case_id}/downstream/checklist")
async def downstream_check(case_id: str, c: Check):
    return sm.toggle_check(case_id, c.item_id, c.done)


@app.post("/api/v1/cases/{case_id}/downstream/complete")
async def downstream_complete(case_id: str):
    return sm.complete_downstream(case_id)


@app.get("/api/v1/cases")
async def cases(branch: Optional[str] = None, app_code: Optional[str] = None, state: Optional[str] = None):
    return sm.list_cases(branch, app_code, state)


@app.get("/api/v1/cases/{case_id}")
async def case_get(case_id: str):
    return sm.get_case(case_id)


@app.post("/api/v1/cases/{case_id}/ingest")
async def case_ingest(case_id: str, file: UploadFile = File(...)):
    data = await file.read()
    if len(data) > 25 * 1024 * 1024:
        raise HTTPException(413, "file too large (25MB max)")
    doc = sm.ingest_document(case_id, file.filename or "upload.bin", data)
    case = await sm.run_pipeline(case_id, force=True)  # immediate re-run of the decision pipeline
    return {"document": {k: v for k, v in doc.items() if k != "chunks"}, "case": case}


@app.post("/api/v1/cases/{case_id}/rerun")
async def case_rerun(case_id: str):
    return await sm.run_pipeline(case_id, force=True)


class Decision(BaseModel):
    expected_version: int
    reviewer: str = "branch.manager"
    final_action: Optional[str] = None
    final_form: Optional[dict[str, Any]] = None
    reason_tags: list[str] = Field(default_factory=list)
    reason_text: str = ""


@app.post("/api/v1/cases/{case_id}/approve")
async def case_approve(case_id: str, d: Decision):
    return sm.approve(case_id, d.expected_version, d.reviewer)


@app.post("/api/v1/cases/{case_id}/override")
async def case_override(case_id: str, d: Decision):
    return sm.override(case_id, d.expected_version, d.reviewer, d.final_action, d.final_form, d.reason_tags, d.reason_text)


class Decide(Decision):
    decision: str = Field(pattern="^(approve|override)$")


@app.post("/api/v1/cases/{case_id}/decide")
async def case_decide(case_id: str, d: Decide):
    if d.decision == "approve":
        return sm.approve(case_id, d.expected_version, d.reviewer)
    return sm.override(case_id, d.expected_version, d.reviewer, d.final_action, d.final_form, d.reason_tags, d.reason_text)


class Outcome(BaseModel):
    ftr_7d: Optional[bool] = None
    dpd_90d: Optional[int] = None


@app.post("/api/v1/cases/{case_id}/outcome")
async def case_outcome(case_id: str, o: Outcome):
    return sm.record_outcome(case_id, o.ftr_7d, o.dpd_90d)


@app.get("/api/v1/cases/{case_id}/staging")
async def case_staging(case_id: str):
    return get_oracle().staged(case_id)


class NoteReq(BaseModel):
    note: str = Field(min_length=10, max_length=3000)


@app.post("/api/v1/cases/{case_id}/extract-note")
async def case_extract_note(case_id: str, req: NoteReq):
    """Raw RM / field-visit note -> tuned Gemma extraction (ltv, foir, cibil, summary, risk flags) -> verdict_policy -> pipeline re-run."""
    return await sm.apply_field_note(case_id, req.note)


@app.get("/api/v1/cases/{case_id}/los-payload")
async def los_payload(case_id: str):
    from workflow import los
    return los.payload_for(case_id)


@app.post("/api/v1/cases/{case_id}/los-sync")
async def los_sync(case_id: str):
    from workflow import los
    return los.sync(case_id, actor="branch.manager")


@app.get("/api/v1/drawer/{case_id}")
async def drawer(case_id: str):
    c = sm.get_case(case_id, include_docs=False)
    r = c["result"] or {}
    return {"case_id": case_id, "app_code": c["app_code"], "state": c["state"], "version": c["version"], "applicant": c["applicant_name"], "recommended": (r.get("rl") or {}).get("recommended"),
            "confidence": (r.get("rl") or {}).get("confidence"), "form_draft": r.get("form_draft", {}), "risk_flags": (r.get("jev") or {}).get("risk_flags", []), "rationale": (r.get("jev") or {}).get("rationale", ""),
            "caps": r.get("caps", {}), "violations": (r.get("rl") or {}).get("violations", []), "actions": (r.get("rl") or {}).get("actions", []), "committed": c["committed"]}


# ----------------------------------------------------------------------------- cockpit
def _age_h(c) -> float:
    return (time.time() - c["created_at"]) / 3600


@app.get("/api/v1/cockpit")
async def cockpit(branch: str = "CHN001"):
    mis = get_oracle().branch_mis(branch) if branch != "ALL" else {}
    all_cases = [c for c in sm.list_cases(branch if branch != "ALL" else None) if not c["draft"]]  # an employee's unsent drafts are not the manager's yet
    manifests = {m.app_code: m for m in reg.list_apps()}
    by_cluster: dict[str, dict[str, int]] = {}
    for c in all_cases:
        cl = manifests[c["app_code"]].cluster if c["app_code"] in manifests else "Other"
        by_cluster.setdefault(cl, {}).setdefault(c["state"], 0)
        by_cluster[cl][c["state"]] += 1
    open_cases = [c for c in all_cases if c["state"] != "COMMITTED"]
    queue, blockers = [], []
    for c in open_cases:
        m = manifests.get(c["app_code"])
        age = _age_h(c)
        s = c["summary"]
        amt = s.get("amount") or 0
        sla = m.sla_hours if m else 48
        urgency = min(1.5, age / sla)
        value = min(1.0, (max(amt, 1) ** 0.5) / 3500)
        benefit = max(0.0, min(1.0, ((s.get("q_best") or 0) + 1) / 2))
        risk = 1.0 if (s.get("violations") or s.get("criteria") == "FAIL") else 0.4 if s.get("criteria") == "FLAG" else 0.1
        score = round(100 * (0.40 * urgency / 1.5 + 0.22 * value + 0.18 * benefit + 0.20 * risk), 1)
        why = []
        if age > sla:
            why.append(f"SLA breached ({age:.0f}h / {sla}h)")
        if s.get("violations"):
            why.append(f"{s['violations']} hard-cap breach")
        if s.get("criteria") == "FAIL":
            why.append("criteria FAIL")
        if amt and amt > 5_000_000:
            why.append("high ticket")
        row = {"case_id": c["case_id"], "app_code": c["app_code"], "app_name": m.app_name if m else c["app_code"], "cluster": m.cluster if m else "", "applicant": c["applicant_name"], "branch": c["branch_code"],
               "state": c["state"], "age_h": round(age, 1), "recommended": s.get("recommended"), "confidence": s.get("confidence"), "amount": amt, "priority": score, "why": why, "version": c["version"]}
        queue.append(row)
        if age > 48:
            blockers.append({**row, "blocker": ("Awaiting human decision" if c["state"] == "WAITING_FOR_HUMAN" else f"Stuck at {c['state']}") + (" · policy escalation" if (s.get("recommended") or "").startswith("ESCALATE") else "")})
    queue.sort(key=lambda r: -r["priority"])
    blockers.sort(key=lambda r: -r["age_h"])
    totals: dict[str, int] = {}
    for c in all_cases:
        totals[c["state"]] = totals.get(c["state"], 0) + 1
    return {"branch": branch, "branch_name": BRANCHES.get(branch, "All branches"), "mis": mis, "pipeline": {"by_cluster": by_cluster, "totals": totals, "open": len(open_cases), "waiting": totals.get("WAITING_FOR_HUMAN", 0)},
            "blockers": blockers[:25], "priority_queue": queue[:60], "generated_at": time.time()}


# ----------------------------------------------------------------------------- governance
@app.get("/api/v1/governance")
async def governance():
    g = governance_stats()
    return {**g, "episodic_rows": episodic_memory.count(), "ledger": ledger.verify(), "rl": get_agent().train_report,
            "reward_model_updates": __import__("engine.runtime", fromlist=["x"]).get_reward_model().updates}


@app.get("/api/v1/audit")
async def audit(case_id: Optional[str] = None, event_type: Optional[str] = None, limit: int = 100):
    return ledger.entries(case_id, limit, event_type)


@app.get("/api/v1/audit/verify")
async def audit_verify():
    return ledger.verify()


class OPEReq(BaseModel):
    app_code: Optional[str] = None
    cap_overrides: dict[str, float] = Field(default_factory=dict)


@app.post("/api/v1/ope/replay")
async def ope(req: OPEReq):
    return await asyncio.get_running_loop().run_in_executor(None, lambda: ope_evaluator.replay(get_agent(), req.app_code, cap_overrides=req.cap_overrides or None))


# ----------------------------------------------------------------------------- intranet co-pilot drawer + proxy demo
@app.get("/proxy/preview/{portal}", response_class=HTMLResponse)
async def proxy_preview(portal: str, case_id: str = ""):
    if portal == "los":
        from proxy.los_portal import render_los
        from workflow import los
        payload, note = None, ""
        if case_id:
            try:
                payload = los.payload_for(case_id)
            except (sm.ConflictError, sm.NotFoundError) as e:
                note = str(e)
        return inject_drawer(render_los(payload, case_id, note), case_id, base="", portal=portal)
    return inject_drawer(mock_portal(portal), case_id, base="", portal=portal)


if (ROOT / "static").exists():
    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


@app.get("/{path:path}", include_in_schema=False)
async def spa(path: str):
    if path.startswith(("api/", "docs", "openapi")):
        raise HTTPException(404)
    f = FRONT / path
    if path and f.is_file():
        return FileResponse(f)
    idx = FRONT / "index.html"
    if idx.exists():
        return FileResponse(idx)
    return HTMLResponse("<h3>Frontend not built.</h3><p>Run <code>cd frontend && npm install && npm run build</code> (or ./run.sh). API docs: <a href='/docs'>/docs</a></p>")
