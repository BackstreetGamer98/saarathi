"""Deterministic synthesizer + optional private/Ollama providers (the default LLM is brain.gemma_cpu_engine via brain.llm_router).

typesafe    : OpenAI-compatible private endpoint (JEV_API_URL + JEV_API_KEY)
local       : Ollama (OLLAMA_URL)
offline_sim : deterministic, rule-grounded structured synthesizer (no model download; default)
Every mode returns a *validated* JevOutput; malformed/failed model output degrades to offline_sim."""
from __future__ import annotations

import json
import re
from typing import Any, Optional

import httpx
from pydantic import BaseModel, Field, ValidationError

from config.settings import settings
from registry.app_manifest_engine import AppManifest
from rl_core.policy_mask import PolicyLimits, modified_terms


class JevOutput(BaseModel):
    rationale: str = Field(min_length=5)
    risk_flags: list[str] = []
    form_draft: dict[str, Any] = {}
    mode: str = "offline_sim"
    model: str = ""
    degraded_from: Optional[str] = None
    extracted: dict[str, Any] = {}
    latency_ms: Optional[float] = None


def decision_tokens(manifest: AppManifest, attrs: dict, rec_action: dict, caps: dict, policy: dict, rationale: str = "") -> dict:
    """Values available to target_form_schema `source: "$token"` entries."""
    lim = PolicyLimits.from_caps(caps)
    mt = modified_terms(attrs, lim)
    kind = rec_action["kind"]
    amt = attrs.get(manifest.amount_field) or attrs.get("loan_amount")
    asset = attrs.get("asset_value") or attrs.get("property_value")
    approved_amount, a_ltv, a_ten = None, attrs.get("ltv"), attrs.get("tenure_years")
    if kind in ("approve", "approve_modified"):
        if kind == "approve_modified":
            a_ltv, a_ten = mt["approved_ltv"], mt["approved_tenure_years"]
            if isinstance(amt, (int, float)):
                approved_amount = round(amt * mt["amount_ratio"], -2)
        else:
            approved_amount = amt
    conds = []
    if kind == "approve_modified":
        if attrs.get("ltv") is not None and a_ltv is not None and a_ltv < attrs["ltv"]:
            conds.append(f"LTV reduced {attrs['ltv']:.0f}% → {a_ltv:.0f}% (policy cap)")
        if attrs.get("tenure_years") is not None and a_ten is not None and a_ten < attrs["tenure_years"]:
            conds.append(f"Tenure limited to {a_ten:.0f} yrs")
        if isinstance(amt, (int, float)) and approved_amount and approved_amount < amt:
            conds.append(f"Amount revised ₹{amt:,.0f} → ₹{approved_amount:,.0f}")
    if kind == "hold":
        conds.append("Obtain pending documents / clarifications before re-submission")
    auth = policy.get("deviation_authority") or manifest.default_escalation_role
    return {"decision": rec_action["name"], "rationale": rationale, "escalation_authority": auth if kind == "escalate" else "", "approved_ltv": a_ltv,
            "approved_amount": approved_amount, "approved_tenure_months": round(a_ten * 12) if isinstance(a_ten, (int, float)) else None, "approved_tenure_days": 90,
            "conditions": "; ".join(conds), "checker_level": {"approve": "L1", "approve_modified": "L2", "escalate": "Senior"}.get(kind, "L2"),
            "channel": {"approve": "e-NACH", "approve_modified": "e-NACH", "hold": "Field Visit", "escalate": "Tele-calling", "reject": "Legal Notice"}.get(kind, "e-NACH")}


def fill_form(manifest: AppManifest, attrs: dict, tokens: dict) -> dict:
    out: dict[str, Any] = {}
    for f in manifest.target_form_schema:
        src = f.source or f.key
        v = None
        if src.startswith("$"):
            v = tokens.get(src[1:])
        else:
            v = attrs.get(src.lstrip("@"))
        if v is None and f.type == "select" and f.options and not src.startswith("$"):
            v = None
        if isinstance(v, bool):
            v = "Yes" if v else "No"
        out[f.key] = v
    return out


def _offline(manifest: AppManifest, ctx: dict) -> JevOutput:
    rec, crit, pol = ctx["recommended"], ctx["criteria"], ctx["policy"]
    attrs = ctx["attrs"]
    flags: list[str] = []
    parts = [f"{manifest.app_name}: recommended action {rec['name']} ({rec['kind'].replace('_', ' ')})."]
    c = crit["counts"]
    parts.append(f"Criteria checklist: {c['PASS']} pass, {c['FLAG']} flag, {c['FAIL']} fail.")
    for r in crit["results"]:
        if r["status"] == "FAIL":
            flags.append(f"CRITERIA_FAIL: {r['label']} (actual {r['actual']})")
        elif r["status"] == "FLAG":
            flags.append(f"CRITERIA_FLAG: {r['label']} – {r['detail']}")
    for v in ctx["violations"]:
        flags.append(f"POLICY_CAP: {v['cap']} {v['actual']:.1f} vs limit {v['limit']:.1f}")
    if ctx["violations"]:
        parts.append("Applied terms breach SF Intelligence hard caps (" + ", ".join(v["cap"] for v in ctx["violations"]) + "); un-modified approval is blocked by the policy mask.")
    if pol.get("degraded"):
        flags.append("POLICY_SOURCE_DEGRADED: SF Intelligence unreachable – conservative local baseline used")
    if pol.get("rbac_filtered"):
        flags.append("RBAC_GENERAL_TIER: manager-tier circulars not unlocked (no SF_INTEL_ROLE_TOKEN or role)")
    if pol.get("generic_only"):
        flags.append("POLICY_GENERIC_ONLY: no product circular indexed for this domain – default guidance only")
    pr = ctx.get("precedents") or []
    if pr:
        p = pr[0]
        parts.append(f"Closest precedent ({p['similarity']:.2f} similarity): {p['action']} → {p.get('outcome_summary', 'outcome pending')}; {p.get('significant_changes', 0)} material differences today.")
    if rec["kind"] == "escalate":
        parts.append(f"Escalate to {pol.get('deviation_authority') or manifest.default_escalation_role} ({pol.get('deviation_authority_source', 'manifest_default')}).")
    drivers = ctx.get("drivers") or []
    if drivers:
        parts.append("Top drivers: " + ", ".join(f"{d['feature']} {d['contribution']:+.2f}" for d in drivers[:3]) + ".")
    parts.append("Requires human sign-off; nothing is committed automatically.")
    tokens = decision_tokens(manifest, attrs, rec, ctx["caps"], pol, " ".join(parts))
    return JevOutput(rationale=" ".join(parts), risk_flags=flags, form_draft=fill_form(manifest, attrs, tokens), mode="offline_sim", model="rule-grounded-synthesizer")


_PROMPT = ("You are Jev, Sundaram Finance's credit decision co-pilot. Respond ONLY with JSON: "
           '{"rationale": str, "risk_flags": [str], "form_draft": {field: value}}. Ground every statement in the supplied facts; never invent policy.\nFACTS:\n')


def _compact_ctx(manifest: AppManifest, ctx: dict) -> str:
    return json.dumps({"app": manifest.app_name, "recommended_action": ctx["recommended"]["name"], "attributes": {k: v for k, v in ctx["attrs"].items() if k not in ("applicant_name", "borrower_id")},
                       "criteria": [(r["label"], r["status"]) for r in ctx["criteria"]["results"]], "hard_caps": ctx["caps"], "violations": ctx["violations"],
                       "form_fields": [f.key for f in manifest.target_form_schema]}, default=str)[:6000]


def _parse_json(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    return json.loads(m.group(0) if m else text)


async def generate(manifest: AppManifest, ctx: dict, transport: Optional[httpx.AsyncBaseTransport] = None) -> JevOutput:
    mode = settings.jev_mode
    base = _offline(manifest, ctx)
    if mode in ("offline_sim", "gemma_cpu"):  # gemma_cpu is routed by brain.llm_router; this module only serves the optional providers
        return base
    try:
        async with httpx.AsyncClient(timeout=20, transport=transport) as c:
            if mode == "typesafe":
                if not settings.jev_api_key:
                    raise RuntimeError("JEV_API_KEY not set")
                r = await c.post(settings.jev_api_url, headers={"Authorization": f"Bearer {settings.jev_api_key}"},
                                 json={"model": settings.jev_model_name, "temperature": 0.1, "response_format": {"type": "json_object"},
                                       "messages": [{"role": "system", "content": _PROMPT}, {"role": "user", "content": _compact_ctx(manifest, ctx)}]})
                r.raise_for_status()
                raw = r.json()["choices"][0]["message"]["content"]
                model = settings.jev_model_name
            else:
                r = await c.post(settings.ollama_url.rstrip("/") + "/api/chat", json={"model": settings.ollama_model, "stream": False, "format": "json",
                                 "messages": [{"role": "system", "content": _PROMPT}, {"role": "user", "content": _compact_ctx(manifest, ctx)}]})
                r.raise_for_status()
                raw = r.json()["message"]["content"]
                model = settings.ollama_model
        j = _parse_json(raw)
        out = JevOutput(rationale=str(j["rationale"]), risk_flags=[str(x) for x in j.get("risk_flags", [])], form_draft={}, mode=mode, model=model)
        valid = {f.key for f in manifest.target_form_schema}
        # deterministic form draft is the base; the model may only override fields that exist in the schema
        out.form_draft = {**base.form_draft, **{k: v for k, v in (j.get("form_draft") or {}).items() if k in valid and not isinstance(v, (dict, list))}}
        out.risk_flags = list(dict.fromkeys(base.risk_flags + out.risk_flags))
        return out
    except (httpx.HTTPError, KeyError, ValueError, ValidationError, RuntimeError) as e:
        base.degraded_from = f"{mode}: {type(e).__name__}: {str(e)[:100]}"
        return base
