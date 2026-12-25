import asyncio
import hmac
import io
import json
import os
import re
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncGenerator, Dict, List, Optional
import asyncpg
import redis.asyncio as redis
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from pypdf import PdfReader
from qdrant_client import AsyncQdrantClient, models

from app.security_patch import (
    enforce_rate_limit,
    read_bounded_upload,
    resolve_verified_role,
    sanitize_upload_filename,
    verify_sme_admin,
)
from core.embeddings_and_cache import (
    FourLayerCacheManager,
    compute_sparse_bm25_vector,
    get_dense_embedding,
)
from core.rag_engine import (
    ensure_qdrant_collection,
    _stems,
    enqueue_or_dedup_sme_ticket,
    hybrid_retrieve,
    load_hot_config,
    stream_policy_chat,
)
from core.governance import apply_supersede, circular_exists, index_sme_rule
from app.traffic_shield import enforce_burst_limit, enforce_daily_quota, enforce_query_cap, get_identity
from core.policy_bridge import DOMAINS, circulars_for_domain, effective_tier, evaluate_policy
from core.scope_filter import OUT_OF_SCOPE_MESSAGE, check_scope
from core.security_firewall import detect_attack, redact_pii, scan_text_for_injection
from core.security_incidents import ensure_incident_table, record_incident
from ingestion.worker import INCOMING_DIR, register_and_enqueue_file


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.pg_pool = await asyncpg.create_pool(os.getenv("POSTGRES_URL"), min_size=2, max_size=15)
    app.state.redis = redis.from_url(os.getenv("REDIS_URL"), decode_responses=True)
    app.state.qdrant = AsyncQdrantClient(
        url=os.getenv("QDRANT_URL"),
        api_key=os.getenv("QDRANT_API_KEY") or None,
    )
    INCOMING_DIR.mkdir(parents=True, exist_ok=True)
    await ensure_incident_table(app.state.pg_pool)
    yield
    await app.state.pg_pool.close()
    await app.state.redis.aclose()


app = FastAPI(title="SF Intelligence Enterprise v2.0", lifespan=lifespan)


@app.middleware("http")
async def only_saarathi(request: Request, call_next):
    """Saarathi signs people in and decides who may do what. Nobody else may call this service."""
    if request.url.path != "/health/live" and not hmac.compare_digest(request.headers.get("x-saarathi-key", "").encode(), os.environ["SAARATHI_KEY"].encode()):
        return JSONResponse({"detail": "Only Saarathi can use this service."}, status_code=401)
    return await call_next(request)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


class ChatRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=20000)  # the real 1,000-character cap is enforced in the route (HTTP 400)
    access_tier: str = Field(default="general", pattern="^(general|manager)$")


class SMEDecisionRequest(BaseModel):
    ticket_id: str
    action: str = Field(..., pattern="^(APPROVE|REJECT)$")
    corrected_answer: Optional[str] = Field(default="", max_length=4000)
    circular_number: Optional[str] = Field(default="SFL/POL/2026/SME-VERIFIED", max_length=64)
    supersedes_circular: Optional[str] = Field(default="", max_length=64)
    reviewed_by: str = Field(default="SME_Admin", max_length=80)
    department: Optional[str] = Field(default="SME Governance", max_length=64)


class PolicyEvaluateRequest(BaseModel):
    domain: str = Field(..., min_length=2, max_length=64)
    applicant_summary: str = Field(default="", max_length=2000)
    attributes: Dict[str, Any] = Field(default_factory=dict)
    user_role: str = Field(default="BM", max_length=16)
    branch_code: str = Field(default="ALL", max_length=32)


class TeachRequest(BaseModel):
    rule_text: str = Field(..., min_length=10, max_length=4000)
    sample_question: str = Field(..., min_length=5, max_length=500)
    circular_number: str = Field(..., min_length=3, max_length=64)
    department: str = Field(default="Operations", max_length=64)
    access_tier: str = Field(default="general", pattern="^(general|manager)$")
    supersedes_circular: Optional[str] = Field(default="", max_length=64)
    reviewed_by: str = Field(default="SME_Admin", max_length=80)


class FlagRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=2000)
    answer: str = Field(default="", max_length=4000)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    access_tier: str = Field(default="general", pattern="^(general|manager)$")


@app.get("/health/live")
async def health_live():
    return {"status": "alive"}


@app.get("/health/ready")
async def health_ready(request: Request):
    async with request.app.state.pg_pool.acquire() as conn:
        await conn.fetchval("SELECT 1")
    await request.app.state.redis.ping()
    await request.app.state.qdrant.get_collections()
    external = bool(os.getenv("OPENROUTER_API_KEY", "").strip())
    return {
        "status": "ready", "postgres": "ok", "redis": "ok", "qdrant": "ok",
        "engine": "openrouter_free" if external else "grounded_local",
    }


async def _disconnect_aware_stream(request: Request, generator: AsyncGenerator[str, None]) -> AsyncGenerator[str, None]:
    async for chunk in generator:
        if await request.is_disconnected():
            break
        yield chunk


@app.post("/api/v1/chat")
async def chat_endpoint(
    payload: ChatRequest,
    request: Request,
    x_role_token: str = Header(default=""),
):
    # Traffic shield, in order: identity -> payload cap -> burst limit -> verified role -> daily fair use.
    identity = get_identity(request)
    enforce_query_cap(payload.query)
    redis_client = request.app.state.redis
    await enforce_burst_limit(redis_client, identity)
    verified_role = resolve_verified_role(payload.access_tier, x_role_token)  # access is decided by the secret, never X-User-Role
    await enforce_daily_quota(redis_client, identity)

    raw_stream = stream_policy_chat(
        raw_query=payload.query,
        access_tier=verified_role,
        pg_pool=request.app.state.pg_pool,
        redis_client=redis_client,
        qdrant=request.app.state.qdrant,
        identity={"email": identity.email, "role": identity.role, "branch": identity.branch},
    )

    return StreamingResponse(
        _disconnect_aware_stream(request, raw_stream),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/api/v1/flag")
async def flag_answer(
    payload: FlagRequest,
    request: Request,
    x_role_token: str = Header(default=""),
):
    verified_role = resolve_verified_role(payload.access_tier, x_role_token)
    await enforce_rate_limit(request.app.state.redis, f"flag:{get_identity(request).email}", limit_per_min=10)

    clean_query = redact_pii(payload.query)
    clean_answer = redact_pii(payload.answer)
    if not check_scope(payload.query)[0]:
        raise HTTPException(status_code=400, detail=OUT_OF_SCOPE_MESSAGE)
    safe, layer, reason = scan_text_for_injection(clean_query + "\n" + clean_answer)
    if not safe:
        raise HTTPException(status_code=400, detail=f"Flag rejected ({layer}: {reason})")

    embedding = await get_dense_embedding(clean_query, request.app.state.redis)
    ticket_id = await enqueue_or_dedup_sme_ticket(
        pg_pool=request.app.state.pg_pool,
        sanitized_query=clean_query,
        query_embedding=embedding,
        closest_answer=clean_answer or "Flagged by employee without an answer excerpt.",
        confidence=round(payload.confidence, 3),
        access_tier=verified_role,
        dedup_threshold=load_hot_config().get("confidence_gate", {}).get("dedup_similarity", 0.92),
    )
    return {"status": "FLAGGED", "ticket_id": ticket_id}


@app.get("/api/v1/metrics", dependencies=[Depends(verify_sme_admin)])
async def get_metrics(request: Request):
    async with request.app.state.pg_pool.acquire() as conn:
        pending = await conn.fetchval("SELECT count(*) FROM sme_review_queue WHERE status = 'PENDING'")
        status_rows = await conn.fetch("SELECT ingest_status, count(*) AS n FROM document_registry GROUP BY ingest_status")
        # Blocked threats = firewall incidents (chat + uploads) + SME-blocklist hits + worker-level rejections.
        inc_chat = await conn.fetchval("SELECT count(*) FROM security_incidents WHERE source = 'chat'")
        inc_chat_24h = await conn.fetchval("SELECT count(*) FROM security_incidents WHERE source = 'chat' AND created_at > NOW() - INTERVAL '24 hours'")
        inc_upload = await conn.fetchval("SELECT count(*) FROM security_incidents WHERE source = 'upload'")
        audit = await conn.fetchval("SELECT count(*) FROM security_audit_logs")
        audit_24h = await conn.fetchval("SELECT count(*) FROM security_audit_logs WHERE created_at > NOW() - INTERVAL '24 hours'")
        worker_blocks = await conn.fetchval(
            "SELECT count(*) FROM document_registry WHERE ingest_status = 'FAILED' AND error_message ILIKE 'Blocked malicious%'"
        )
        escalated = await conn.fetchval("SELECT count(*) FROM security_incidents WHERE escalated_to_manager")
    chat_blocks, chat_blocks_24h, ingest_blocks = inc_chat + audit, inc_chat_24h + audit_24h, inc_upload + worker_blocks
    try:
        cache = await request.app.state.redis.hgetall("metrics:cache")
    except Exception:
        cache = {}
    hits, misses = int(cache.get("hits", 0)), int(cache.get("misses", 0))
    try:
        llm_hour = int(await request.app.state.redis.get("sf:llm:hourly:" + __import__("time").strftime("%Y%m%d%H", __import__("time").gmtime())) or 0)
    except Exception:
        llm_hour = 0
    total = hits + misses
    return {
        "pending_escalations": pending,
        "documents_by_status": {r["ingest_status"]: r["n"] for r in status_rows},
        "cache": {"hits": hits, "misses": misses, "hit_rate": round(hits / total, 3) if total else None},
        "llm_calls_this_hour": llm_hour,
        "max_hourly_llm_calls": int(os.getenv("MAX_HOURLY_LLM_CALLS", "500")),
        "blocked_threats": {
            "manager_escalations": escalated,
            "chat_blocks_total": chat_blocks,
            "chat_blocks_24h": chat_blocks_24h,
            "ingest_blocks": ingest_blocks,
            "total": chat_blocks + ingest_blocks,
        },
    }


def _caller_can_read_manager(x_role_token: str, x_sme_admin_key: str) -> bool:
    mgr = os.environ["MANAGER_ROLE_SECRET"]
    adm = os.environ["SME_ADMIN_SECRET"]
    return bool(
        (x_role_token and hmac.compare_digest(x_role_token, mgr))
        or (x_sme_admin_key and hmac.compare_digest(x_sme_admin_key, adm))
    )


def _split_heading(text: str):
    """Return (heading, body). A heading is a short first line without a full stop."""
    first, _, rest = text.partition("\n")
    if rest and len(first) <= 90 and not first.rstrip().endswith((".", "!", "?")) and not first.startswith("Question:"):
        return first.strip(), rest.strip()
    return "", text.strip()


@app.get("/api/v1/circulars")
async def find_circulars(request: Request, q: str = "", x_role_token: str = Header(default=""), x_sme_admin_key: str = Header(default="")):
    """Added for Saarathi: every circular the caller may read, or the best matches for a few words."""
    tiers = ["general", "manager"] if _caller_can_read_manager(x_role_token, x_sme_admin_key) else ["general"]
    rows = await request.app.state.pg_pool.fetch(
        """SELECT circular_number, max(file_name) AS file_name, max(department) AS department, min(policy_status) AS status, max(access_tier) AS access_tier
           FROM document_registry WHERE ingest_status = 'INDEXED' GROUP BY circular_number HAVING max(access_tier) = ANY($1::text[])
           ORDER BY max(department), circular_number LIMIT 1000""", tiers)
    if not q.strip():
        return {"circulars": [dict(r) for r in rows]}
    clean = redact_pii(q[:300])
    idx, val = compute_sparse_bm25_vector(clean)
    hits = await hybrid_retrieve(request.app.state.qdrant, load_hot_config()["retrieval"]["qdrant_collection"], await get_dense_embedding(clean, None), idx, val,
                                 "manager" if "manager" in tiers else "general", top_k=20, prefetch_limit=40)
    words, known, out = _stems(clean), {r["circular_number"]: dict(r) for r in rows}, {}
    for h in hits:
        c = h.get("circular_number")
        if c in known and c not in out and words & _stems(h.get("text", "")):
            out[c] = known[c]
    return {"circulars": list(out.values())}


@app.get("/api/v1/circulars/{circular_id:path}")
async def get_circular(
    circular_id: str,
    request: Request,
    q: str = "",
    x_role_token: str = Header(default=""),
    x_sme_admin_key: str = Header(default=""),
):
    circ = circular_id.strip()
    if not 3 <= len(circ) <= 64:
        raise HTTPException(status_code=400, detail="Invalid circular id")
    await enforce_rate_limit(request.app.state.redis, f"circ:{get_identity(request).email}", limit_per_min=120)
    collection = load_hot_config()["retrieval"]["qdrant_collection"]
    pts, _ = await request.app.state.qdrant.scroll(
        collection_name=collection,
        scroll_filter=models.Filter(must=[models.FieldCondition(key="circular_number", match=models.MatchValue(value=circ))]),
        limit=300, with_payload=True, with_vectors=False,
    )
    if not pts:
        raise HTTPException(status_code=404, detail=f"Circular {circ} was not found in the Brain")
    payloads = sorted((p.payload or {} for p in pts), key=lambda x: x.get("chunk_index", 0))
    tier = "manager" if any(x.get("access_tier") == "manager" for x in payloads) else "general"
    if tier == "manager" and not _caller_can_read_manager(x_role_token, x_sme_admin_key):
        raise HTTPException(status_code=403, detail="This circular is restricted to Manager access")

    active = any(x.get("policy_status") == "ACTIVE" for x in payloads)
    first_head, first_body = _split_heading(payloads[0].get("text", ""))
    if payloads[0].get("source") == "sme_verified":
        m = re.match(r"Question:\s*(.+)", payloads[0].get("text", ""))
        title = "SME ruling: " + (m.group(1)[:70] if m else circ)
    else:
        title = re.sub(r",?\s*clause\s+[\d.]+\s*$", "", first_head, flags=re.IGNORECASE) or circ

    q_tokens = {t for t in re.findall(r"[a-z0-9]+", q.lower()) if len(t) > 2}
    clauses = []
    for x in payloads:
        head, body = _split_heading(x.get("text", ""))
        toks = set(re.findall(r"[a-z0-9]+", body.lower()))
        clauses.append((len(q_tokens & toks), x.get("chunk_index", 0), head or f"Chunk {x.get('chunk_index', 0)}", body))
    clauses.sort(key=lambda c: (-c[0], c[1]))

    reg = await request.app.state.pg_pool.fetchrow(
        "SELECT file_name, indexed_at FROM document_registry WHERE circular_number = $1 ORDER BY indexed_at DESC LIMIT 1", circ
    )
    return {
        "circular_id": circ,
        "title": title,
        "department": payloads[0].get("department", ""),
        "access_tier": tier,
        "status": "ACTIVE" if active else "SUPERSEDED",
        "source": payloads[0].get("source", "document"),
        "file_name": reg["file_name"] if reg else None,
        "indexed_at": reg["indexed_at"].isoformat() if reg and reg["indexed_at"] else None,
        "total_chunks": len(payloads),
        "clauses": [{"clause": h, "text": b, "chunk_index": i} for _, i, h, b in clauses[:8]],
    }


@app.get("/api/v1/tickets/{ticket_id}")
async def get_ticket_status(ticket_id: str, request: Request):
    try:
        uuid.UUID(ticket_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid ticket id")
    await enforce_rate_limit(request.app.state.redis, f"ticket:{get_identity(request).email}", limit_per_min=60)
    row = await request.app.state.pg_pool.fetchrow(
        "SELECT status, ask_count, confidence_score::float AS confidence, created_at, updated_at FROM sme_review_queue WHERE ticket_id = $1::uuid",
        ticket_id,
    )
    if not row:
        raise HTTPException(status_code=404, detail="Ticket not found")
    return {"ticket_id": ticket_id, **{k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in dict(row).items()}}


@app.post("/api/v1/sme/teach", dependencies=[Depends(verify_sme_admin)])
async def teach_brain(payload: TeachRequest, request: Request):
    clean_rule, clean_q = redact_pii(payload.rule_text), redact_pii(payload.sample_question)
    for label, text in (("rule", clean_rule), ("question", clean_q)):
        safe, layer, reason = scan_text_for_injection(text)
        if not safe:
            raise HTTPException(status_code=400, detail=f"Blocked unsafe {label} ({layer}: {reason})")
    circ = payload.circular_number.strip()
    old = (payload.supersedes_circular or "").strip()
    pg_pool, qdrant = request.app.state.pg_pool, request.app.state.qdrant
    collection = load_hot_config()["retrieval"]["qdrant_collection"]
    if old:
        if old == circ:
            raise HTTPException(status_code=400, detail="A circular cannot supersede itself")
        if not await circular_exists(pg_pool, qdrant, collection, old):
            raise HTTPException(status_code=404, detail=f"Circular {old} to supersede was not found")
    res = await index_sme_rule(
        pg_pool, qdrant, request.app.state.redis, collection,
        question=clean_q, answer=clean_rule, circular=circ,
        department=payload.department.strip()[:64] or "Operations",
        tier=payload.access_tier, supersedes=old,
    )
    return {"status": "TAUGHT", "circular_number": circ, **res}


@app.get("/api/v1/security/incidents", dependencies=[Depends(verify_sme_admin)])
async def list_security_incidents(request: Request):
    async with request.app.state.pg_pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT id::text, user_email, user_role, branch, malicious_query, attack_type, trace_id,
                   escalated_to_manager, escalation_channel, source, created_at
            FROM security_incidents ORDER BY created_at DESC LIMIT 100
            """
        )
    return {"incidents": [dict(r) for r in rows]}


@app.post("/api/v1/policy/evaluate")
async def policy_evaluate(
    payload: PolicyEvaluateRequest,
    request: Request,
    x_role_token: str = Header(default=""),
):
    """Read-only policy bridge for downstream systems. Returns the circulars that support (`policies_for`) and
    block (`policies_against`) a case, with numeric hard caps. Never errors on an empty domain: it falls back
    to labelled defaults so callers always get the same schema."""
    identity = get_identity(request)
    redis_client = request.app.state.redis
    await enforce_rate_limit(redis_client, f"policy:{identity.ip}", limit_per_min=3000)  # one conversation makes about 40 checks, and every officer comes through Saarathi

    if len(payload.attributes) > 50 or len(json.dumps(payload.attributes, default=str)) > 4000:
        raise HTTPException(status_code=400, detail="attributes is too large (max 50 keys / 4,000 characters)")
    attack = detect_attack(f"{payload.domain} {payload.applicant_summary} {json.dumps(payload.attributes, default=str)}", mode="chat")
    if attack:
        trace = uuid.uuid4().hex[:12]
        await record_incident(
            request.app.state.pg_pool, user_email=identity.email, user_role=payload.user_role, branch=payload.branch_code,
            malicious_query=f"[policy bridge] {payload.applicant_summary}", attack_type=attack[0], trace_id=trace,
        )
        raise HTTPException(status_code=400, detail="Request rejected by the security firewall (instruction-like text in the input).")

    # RBAC is identical to chat: the claimed role alone never grants manager-tier circulars; the manager secret must match.
    secret = os.environ["MANAGER_ROLE_SECRET"]
    token_ok = bool(x_role_token) and hmac.compare_digest(x_role_token, secret)
    tier = effective_tier(payload.user_role, token_ok)

    attributes = {str(k)[:64]: (redact_pii(v) if isinstance(v, str) else v) for k, v in payload.attributes.items()}
    return await evaluate_policy(
        request.app.state.pg_pool,
        request.app.state.qdrant,
        domain=payload.domain,
        applicant_summary=redact_pii(payload.applicant_summary),
        attributes=attributes,
        tier=tier,
    )


@app.get("/api/v1/health/policy-bridge")
async def policy_bridge_health(request: Request):
    """Read-only readiness check for the policy bridge, including a live dry-run evaluation."""
    t0 = time.perf_counter()
    pg, rd, qd = request.app.state.pg_pool, request.app.state.redis, request.app.state.qdrant
    collection = load_hot_config()["retrieval"]["qdrant_collection"]
    comp: Dict[str, str] = {}
    body: Dict[str, Any] = {"collection": collection, "bridge_version": "1.0", "fallback_ready": True}
    try:
        await pg.fetchval("SELECT 1"); comp["postgres"] = "ok"
    except Exception as exc:
        comp["postgres"] = f"error: {type(exc).__name__}"
    try:
        await rd.ping(); comp["redis"] = "ok"
    except Exception as exc:
        comp["redis"] = f"error: {type(exc).__name__}"
    active = 0
    try:
        if await qd.collection_exists(collection):
            active = (await qd.count(collection, count_filter=models.Filter(must=[
                models.FieldCondition(key="policy_status", match=models.MatchValue(value="ACTIVE"))]), exact=True)).count
            comp["qdrant"] = "ok"
        else:
            comp["qdrant"] = "collection missing"
    except Exception as exc:
        comp["qdrant"] = f"error: {type(exc).__name__}"
    body["active_points"] = active
    domains: Dict[str, int] = {}
    if comp["postgres"] == "ok":
        for key in DOMAINS:
            domains[key] = len(await circulars_for_domain(pg, key))
    body["domains"] = domains
    if comp["postgres"] == "ok" and comp["qdrant"] == "ok":
        probe = await evaluate_policy(pg, qd, domain="home_loan", applicant_summary="health probe", attributes={"ltv": 80}, tier="general")
        body["probe"] = {"policies_for": len(probe["policies_for"]), "policies_against": len(probe["policies_against"]),
                         "confidence": probe["confidence"], "latency_ms": probe["latency_ms"]}
    hard_down = comp["postgres"] != "ok" or comp["qdrant"] not in ("ok",)
    status = "down" if hard_down else ("ok" if active > 0 and any(domains.values()) else "degraded")
    body.update({"status": status, "components": comp, "latency_ms": round((time.perf_counter() - t0) * 1000, 2)})
    return JSONResponse(body, status_code=503 if hard_down else 200)


@app.get("/api/v1/knowledge-map", dependencies=[Depends(verify_sme_admin)])
async def knowledge_map(request: Request):
    async with request.app.state.pg_pool.acquire() as conn:
        rows = await conn.fetch(
            r"""
            SELECT COALESCE(CASE
                     WHEN file_name LIKE 'home\_loans\_%' THEN 'Home Loans'
                     WHEN file_name LIKE 'lap\_%' THEN 'LAP'
                     WHEN file_name LIKE 'enach\_%' THEN 'e-NACH Mandates'
                     WHEN file_name LIKE 'kyc\_aml\_%' THEN 'KYC/AML'
                     WHEN file_name LIKE 'credit\_appraisal\_%' THEN 'Credit Appraisal'
                     WHEN file_name LIKE 'collections\_%' THEN 'Collections'
                   END, department) AS area,
                   count(DISTINCT circular_number) FILTER (WHERE policy_status = 'ACTIVE') AS circulars,
                   COALESCE(sum(chunk_count) FILTER (WHERE policy_status = 'ACTIVE'), 0)::bigint AS chunks,
                   count(DISTINCT circular_number) FILTER (WHERE policy_status = 'SUPERSEDED') AS superseded
            FROM document_registry
            WHERE ingest_status = 'INDEXED'
            GROUP BY 1
            ORDER BY chunks DESC, area
            """
        )
    collection = load_hot_config()["retrieval"]["qdrant_collection"]
    active_points = (await request.app.state.qdrant.count(
        collection,
        count_filter=models.Filter(must=[models.FieldCondition(key="policy_status", match=models.MatchValue(value="ACTIVE"))]),
        exact=True,
    )).count
    areas = [dict(r) for r in rows if r["circulars"] or r["superseded"]]
    return {
        "areas": areas,
        "totals": {
            "active_circulars": sum(a["circulars"] for a in areas),
            "active_chunks": sum(a["chunks"] for a in areas),
            "superseded_circulars": sum(a["superseded"] for a in areas),
            "qdrant_active_points": active_points,
        },
    }


def _extract_scan_text(file_name: str, content: bytes) -> str:
    """Text to scan for hidden directives. Encrypted or unreadable PDFs return '' (the worker rejects them later)."""
    try:
        if file_name.lower().endswith(".pdf"):
            reader = PdfReader(io.BytesIO(content))
            if reader.is_encrypted:
                return ""
            return "\n\n".join(page.extract_text() or "" for page in reader.pages)[:2_000_000]
    except Exception:
        return ""
    return content.decode("utf-8", errors="ignore")[:2_000_000]


@app.post("/api/v1/ingest", dependencies=[Depends(verify_sme_admin)])
async def ingest_documents(
    request: Request,
    files: List[UploadFile] = File(...),
    circular_number: str = Form(default="GENERAL"),
    department: str = Form(default="Operations"),
    access_tier: str = Form(default="general"),
    supersedes_circular: str = Form(default=""),
):
    if access_tier not in {"general", "manager"}:
        raise HTTPException(status_code=400, detail="Invalid access_tier")

    new_circ = circular_number.strip()[:64] or "GENERAL"
    old_circ = supersedes_circular.strip()[:64]
    if old_circ:
        if old_circ == new_circ:
            raise HTTPException(status_code=400, detail="A circular cannot supersede itself")
        coll = load_hot_config()["retrieval"]["qdrant_collection"]
        if not await circular_exists(request.app.state.pg_pool, request.app.state.qdrant, coll, old_circ):
            raise HTTPException(status_code=404, detail=f"Circular {old_circ} to supersede was not found")

    identity = get_identity(request)
    pg_pool = request.app.state.pg_pool

    # Scan every file for hidden prompt-injection directives BEFORE anything is saved, chunked or indexed.
    prepared, poisoned = [], []
    for upload in files:
        safe_name = sanitize_upload_filename(upload.filename or "doc.txt")
        content = await read_bounded_upload(upload)
        text = await asyncio.to_thread(_extract_scan_text, safe_name, content)
        found = await asyncio.to_thread(detect_attack, text, "upload")
        if found:
            poisoned.append((upload.filename or safe_name, safe_name, content, found))
        else:
            prepared.append((safe_name, content))

    if poisoned:
        quarantine = Path("/app/data/quarantine")
        quarantine.mkdir(parents=True, exist_ok=True)
        for orig, safe_name, content, (_atype, reason, _layer) in poisoned:
            incident_id = await record_incident(
                pg_pool, user_email=identity.email, user_role="sme_admin", branch=identity.branch,
                malicious_query=f"[Poisoned upload: {orig}] {reason}", attack_type="poisoned_document",
                trace_id=uuid.uuid4().hex[:12], source="upload",
            )
            (quarantine / f"{incident_id or uuid.uuid4().hex[:8]}_{safe_name}").write_bytes(content)
        names = ", ".join(p[0] for p in poisoned)
        raise HTTPException(
            status_code=422,
            detail=(f"Security rejection: {len(poisoned)} file(s) ({names}) contain hidden instructions aimed at the AI. "
                    "The upload was quarantined, nothing was indexed, and your Manager has been alerted."),
        )

    results = []
    for safe_name, content in prepared:
        dest = INCOMING_DIR.parent / "staged" / safe_name  # not the watched folder, which would register it without its circular number and access
        dest.parent.mkdir(exist_ok=True)
        dest.write_bytes(content)
        res = await register_and_enqueue_file(
            dest,
            pg_pool,
            request.app.state.redis,
            circular_number=new_circ,
            department=department.strip()[:64] or "Operations",
            access_tier=access_tier,
            supersedes_circular=old_circ,
        )
        if res.get("status") == "SKIPPED_DUPLICATE" and dest.exists():
            dest.unlink(missing_ok=True)
        results.append(res)
    return {"files": results, "supersedes": old_circ or None, "supersede_applies": "after the new document finishes indexing" if old_circ else None}


@app.get("/api/v1/documents", dependencies=[Depends(verify_sme_admin)])
async def list_documents(request: Request):
    async with request.app.state.pg_pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT doc_id::text, file_name, circular_number, department, access_tier,
                   policy_status, chunk_count, ingest_status, error_message, indexed_at
            FROM document_registry
            ORDER BY indexed_at DESC
            LIMIT 100
            """
        )
    return {"documents": [dict(r) for r in rows]}


@app.get("/api/v1/sme/queue", dependencies=[Depends(verify_sme_admin)])
async def get_sme_queue(request: Request):
    async with request.app.state.pg_pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT ticket_id::text, canonical_query, closest_rag_answer,
                   confidence_score::float, access_tier, ask_count, created_at
            FROM sme_review_queue
            WHERE status = 'PENDING'
            ORDER BY ask_count DESC, created_at ASC
            LIMIT 100
            """
        )
    return {"tickets": [dict(r) for r in rows]}


@app.post("/api/v1/sme/decision", dependencies=[Depends(verify_sme_admin)])
async def submit_sme_decision(payload: SMEDecisionRequest, request: Request):
    try:
        uuid.UUID(payload.ticket_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid ticket_id UUID format")

    pg_pool: asyncpg.Pool = request.app.state.pg_pool
    redis_client: redis.Redis = request.app.state.redis
    qdrant: AsyncQdrantClient = request.app.state.qdrant
    cfg = load_hot_config()
    collection = cfg["retrieval"]["qdrant_collection"]

    if payload.action == "APPROVE":
        answer_text = (payload.corrected_answer or "").strip()
        if len(answer_text) < 10:
            raise HTTPException(status_code=400, detail="Approved answer must be at least 10 characters")
        safe, layer, reason = scan_text_for_injection(answer_text)
        if not safe:
            raise HTTPException(status_code=400, detail=f"Blocked unsafe SME text ({layer}: {reason})")
        old_check = (payload.supersedes_circular or "").strip()
        if old_check:
            if old_check == (payload.circular_number or ""):
                raise HTTPException(status_code=400, detail="A circular cannot supersede itself")
            if not await circular_exists(pg_pool, qdrant, collection, old_check):
                raise HTTPException(status_code=404, detail=f"Circular {old_check} to supersede was not found")

    async with pg_pool.acquire() as conn:
        ticket = await conn.fetchrow(
            """
            UPDATE sme_review_queue
            SET status = $1,
                sme_corrected_answer = $2,
                circular_number = $3,
                supersedes_circular = $4,
                reviewed_by = $5,
                updated_at = NOW()
            WHERE ticket_id = $6::uuid AND status = 'PENDING'
            RETURNING ticket_id::text, canonical_query, query_embedding::text, access_tier
            """,
            "APPROVED" if payload.action == "APPROVE" else "REJECTED",
            payload.corrected_answer,
            payload.circular_number,
            payload.supersedes_circular,
            payload.reviewed_by,
            payload.ticket_id,
        )

    if not ticket:
        raise HTTPException(status_code=404, detail="Ticket not found or already reviewed")

    if payload.action == "APPROVE":
        res = await index_sme_rule(
            pg_pool, qdrant, redis_client, collection,
            question=ticket["canonical_query"],
            answer=payload.corrected_answer,
            circular=payload.circular_number or "SFL/POL/2026/SME-VERIFIED",
            department=(payload.department or "SME Governance").strip()[:64],
            tier=ticket["access_tier"],
            supersedes=(payload.supersedes_circular or "").strip(),
            ticket_id=ticket["ticket_id"],
        )
        return {"status": "APPROVED", "cache_entries_purged": res["cache_entries_purged"], "superseded": res["superseded"]}

    async with pg_pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO guardrail_blocklist (rejected_query, query_embedding, added_by_sme)
            VALUES ($1, $2::vector, $3)
            """,
            ticket["canonical_query"],
            ticket["query_embedding"],
            payload.reviewed_by,
        )
    return {"status": "REJECTED_AND_BLOCKLISTED"}
