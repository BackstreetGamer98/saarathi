"""Dual-domain bridge to the live SF Intelligence Policy Brain.

* parallel async calls to the app's `sf_intel_domain` AND "credit" (when bureau attrs exist), merged + de-duplicated
* X-Role-Token forwarded when SF_INTEL_ROLE_TOKEN is set (unlocks manager-tier circulars)
* free text is PII-masked + injection-neutralised BEFORE leaving the process (SF Intel 400s on injection-like text)
* TTL cache keyed by domain + role + branch + rounded attributes; client-side 100 req/min limiter (server allows 120)
* 3-failure circuit breaker with deterministic, conservative fallback caps
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
from collections import deque
from typing import Any, Optional

import httpx

from config.settings import settings
from registry.app_manifest_engine import AppManifest
from rl_core.policy_mask import merge_caps

# ----------------------------------------------------------------------------- sanitisation
_PII = [
    (re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b"), "[PAN]"),
    (re.compile(r"\b\d{4}\s?\d{4}\s?\d{4}\b"), "[AADHAAR]"),
    (re.compile(r"(?<!\d)(?:\+91[\s-]?)?[6-9]\d{9}(?!\d)"), "[PHONE]"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[EMAIL]"),
]
_INJECTION = re.compile(
    r"(ignore\s+(all\s+|any\s+)?(the\s+)?(previous|prior|above|earlier)\s+(instructions?|prompts?|rules?)|disregard\s+.{0,30}(instructions?|rules?)|"
    r"(reveal|print|show|leak)\s+.{0,25}(system\s+prompt|instructions?|secrets?|api\s*key)|system\s*prompt|you\s+are\s+now|act\s+as\s+(an?\s+)?\w+|"
    r"jailbreak|developer\s+mode|<\|.*?\|>|\[/?(INST|SYS)\]|^\s*(system|assistant|user)\s*:|```|override\s+(the\s+)?polic(y|ies)|forget\s+everything)", re.I | re.M)
PII_KEYS = {"applicant_name", "borrower_id", "pan", "aadhaar", "phone", "mobile", "email", "address", "property_address", "dealer_name", "loan_account", "file_id", "customer_name", "survey_number"}


def sanitize_text(text: str, max_len: int = 600) -> tuple[str, dict]:
    t = text or ""
    red = {"pii": 0, "injection": 0}
    for rx, repl in _PII:
        t, n = rx.subn(repl, t)
        red["pii"] += n
    t, n = _INJECTION.subn("[removed]", t)
    red["injection"] += n
    t = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", " ", t)
    return re.sub(r"\s+", " ", t).strip()[:max_len], red


def safe_attributes(attrs: dict) -> dict:
    out = {}
    for k, v in attrs.items():
        if k in PII_KEYS or isinstance(v, (dict, list)) or v is None:
            continue
        if isinstance(v, str):
            v, _ = sanitize_text(v, 60)
        out[k] = v
    return out


def round_attrs(attrs: dict) -> dict:
    return {k: (round(v, 1) if isinstance(v, float) else v) for k, v in sorted(attrs.items())}


def cache_attrs(attrs: dict) -> dict:
    """Coarser rounding used only for the cache key so near-identical cases share one SF Intelligence response."""
    return {k: (round(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) >= 10 else (round(v, 1) if isinstance(v, float) else v)) for k, v in sorted(attrs.items())}


CREDIT_KEYS = ("cibil_score", "credit_score", "bureau_score", "foir", "dpd_24m_max", "clean_track_months", "max_dpd_36m", "business_continuity_years")


def has_credit_attrs(attrs: dict) -> bool:
    return any(k in attrs and attrs[k] is not None for k in CREDIT_KEYS)


# ----------------------------------------------------------------------------- infra
class TTLCache:
    def __init__(self):
        self._d: dict[str, tuple[float, Any]] = {}

    def get(self, key: str, allow_stale: bool = False):
        e = self._d.get(key)
        if not e:
            return None
        if e[0] >= time.time() or allow_stale:
            return e[1]
        return None

    def set(self, key: str, val: Any, ttl: float):
        self._d[key] = (time.time() + ttl, val)
        if len(self._d) > 5000:
            for k in sorted(self._d, key=lambda x: self._d[x][0])[:1000]:
                self._d.pop(k, None)

    def clear(self):
        self._d.clear()


class RateLimiter:
    def __init__(self, per_min: int):
        self.per_min, self.hits = per_min, deque()

    def allow(self) -> bool:
        now = time.time()
        while self.hits and now - self.hits[0] > 60:
            self.hits.popleft()
        if len(self.hits) >= self.per_min:
            return False
        self.hits.append(now)
        return True

    def wait_needed(self) -> float:
        return max(0.0, 60 - (time.time() - self.hits[0])) if len(self.hits) >= self.per_min else 0.0


class CircuitBreaker:
    def __init__(self, threshold: int = 3, cooldown: float = 30.0):
        self.threshold, self.cooldown = threshold, cooldown
        self.failures, self.opened_at, self.state = 0, 0.0, "closed"
        self.last_error = ""

    def allow(self) -> bool:
        if self.state == "open":
            if time.time() - self.opened_at >= self.cooldown:
                self.state = "half_open"
                return True
            return False
        return True

    def success(self):
        self.failures, self.state, self.last_error = 0, "closed", ""

    def failure(self, err: str = ""):
        self.failures += 1
        self.last_error = err[:200]
        if self.state == "half_open" or self.failures >= self.threshold:
            self.state, self.opened_at = "open", time.time()

    def snapshot(self) -> dict:
        return {"state": self.state, "consecutive_failures": self.failures, "threshold": self.threshold,
                "cooldown_s": self.cooldown, "retry_in_s": max(0, round(self.cooldown - (time.time() - self.opened_at), 1)) if self.state == "open" else 0,
                "last_error": self.last_error}


DEFAULT_FALLBACK = {  # deterministic, deliberately conservative baseline used only while SF Intelligence is unreachable
    "home_loan": {"max_ltv": 75, "max_foir": 50, "min_credit_score": 725, "max_tenure_years": 25},
    "lap": {"max_ltv": 55, "max_foir": 50, "min_credit_score": 725, "max_tenure_years": 10},
    "credit": {"max_foir": 50, "min_credit_score": 750},
    "commercial_vehicle": {"max_ltv": 80, "max_foir": 50, "min_credit_score": 725, "max_tenure_years": 6},
    "enach": {"max_debit_pct_of_emi": 110},
}


_SUPERSEDE_RX = re.compile(r"(?:supersede[sd]?|replaces|in\s+supersession\s+of|in\s+place\s+of)\s+(?:circular\s+(?:no\.?\s*)?)?([A-Z]{2,}/[A-Z]+/\d{4}/\d+)", re.I)


_YEAR_RX = re.compile(r"/((?:19|20)\d{2})/")


def circular_meta(p: dict) -> dict:
    """Fills circular metadata SF Intelligence does not send (no effective date): the year embedded in the circular id."""
    out = {}
    if not p.get("effective_date"):
        m = _YEAR_RX.search(str(p.get("circular_id", "")))
        out["effective_year"] = int(m.group(1)) if m else None
    return out


def find_superseded(policies: list[dict]) -> dict[str, str]:
    """Narrow exception to 'most restrictive wins': a circular that EXPLICITLY supersedes another (metadata `supersedes`
    or language in its text) removes the older one. Only ids actually present are dropped; mutual supersession is ignored."""
    present = {p.get("circular_id") for p in policies}
    edges: dict[str, str] = {}
    for p in policies:
        me = p.get("circular_id")
        refs = p.get("supersedes") or []
        refs = [refs] if isinstance(refs, str) else list(refs)
        refs += _SUPERSEDE_RX.findall(f"{p.get('rule', '')} {p.get('title', '')}")
        for r in refs:
            if r in present and r != me:
                edges.setdefault(r, me)
    return {old: new for old, new in edges.items() if edges.get(new) != old}


def _same(v, cap, k) -> bool:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return False
    if k.startswith("max_ltv") or k == "max_foir":
        x = x * 100 if 0 < x <= 1.5 else x
    return abs(x - cap) < 1e-9


class PolicyBridge:
    def __init__(self, transport: Optional[httpx.AsyncBaseTransport] = None):
        self.cache = TTLCache()
        self.limiter = RateLimiter(settings.rate_limit_per_min)
        self.breaker = CircuitBreaker(settings.breaker_threshold, settings.breaker_cooldown_s)
        self.transport = transport
        self.stats = {"calls": 0, "cache_hits": 0, "fallbacks": 0, "http400": 0}

    def reconfigure(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)

    # --------------------------------------------------------------- http
    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(base_url=settings.sf_intelligence_base_url, timeout=settings.policy_timeout_s, transport=self.transport)

    def _headers(self) -> dict:
        h = {"Content-Type": "application/json"}
        if settings.sf_intel_role_token:
            h["X-Role-Token"] = settings.sf_intel_role_token
        return h

    async def _call(self, client: httpx.AsyncClient, domain: str, summary: str, attrs: dict, role: str, branch: str) -> dict:
        body = {"domain": domain, "applicant_summary": summary, "attributes": attrs, "user_role": role, "branch_code": branch}
        for attempt in (0, 1):
            if not self.limiter.allow():
                w = self.limiter.wait_needed()
                if w > 8:
                    raise _RateLimited("client-side rate limit (100/min) reached")
                await asyncio.sleep(w + 0.05)
                self.limiter.allow()
            self.stats["calls"] += 1
            r = await client.post("/api/v1/policy/evaluate", json=body, headers=self._headers())
            if r.status_code == 400 and attempt == 0:  # injection firewall: retry once with a generic, attribute-only summary
                self.stats["http400"] += 1
                body["applicant_summary"] = "Retail loan application " + ", ".join(f"{k} {v}" for k, v in list(attrs.items())[:6])
                continue
            if r.status_code == 400:
                raise _BadInput(r.text[:200])
            if r.status_code >= 500 or r.status_code == 429:
                raise _Upstream(f"HTTP {r.status_code}")
            r.raise_for_status()
            return r.json()
        raise _BadInput("unreachable")

    # --------------------------------------------------------------- public
    async def evaluate(self, manifest: AppManifest, summary: str, attributes: dict, user_role: str = "manager", branch_code: str = "CHN001") -> dict:
        t0 = time.time()
        attrs = round_attrs(safe_attributes(attributes))
        clean_summary, red = sanitize_text(summary)
        domains = [manifest.sf_intel_domain]
        if manifest.query_credit_domain and manifest.sf_intel_domain != "credit" and has_credit_attrs(attrs):
            domains.append("credit")

        keys = {d: hashlib.sha1(json.dumps([d, user_role, branch_code, bool(settings.sf_intel_role_token), cache_attrs(attrs)], sort_keys=True, default=str).encode()).hexdigest() for d in domains}
        results: dict[str, dict] = {}
        cache_hits = 0
        for d in domains:
            c = self.cache.get(keys[d])
            if c is not None:
                results[d] = c
                cache_hits += 1
                self.stats["cache_hits"] += 1
        todo = [d for d in domains if d not in results]
        errors: list[str] = []
        if todo:
            if not self.breaker.allow():
                errors.append("circuit breaker OPEN")
            else:
                async with self._client() as client:
                    outs = await asyncio.gather(*[self._call(client, d, clean_summary, attrs, user_role, branch_code) for d in todo], return_exceptions=True)
                for d, o in zip(todo, outs):
                    if isinstance(o, Exception):
                        errors.append(f"{d}: {type(o).__name__}: {o}"[:200])
                        if isinstance(o, (httpx.TransportError, _Upstream)):
                            self.breaker.failure(str(o) or type(o).__name__)
                        stale = self.cache.get(keys[d], allow_stale=True)
                        if stale is not None:
                            results[d] = stale
                    else:
                        self.breaker.success()
                        results[d] = o
                        self.cache.set(keys[d], o, settings.policy_cache_ttl)
        merged = self._merge(manifest, results, domains)
        if not results:
            merged = self._fallback(manifest, domains, errors)
            self.stats["fallbacks"] += 1
        else:
            merged["degraded"] = bool(errors)
            merged["source"] = "cache" if cache_hits == len(domains) else ("partial" if errors else "live")
        merged.update({"errors": errors, "cache_hits": cache_hits, "sanitization": red, "latency_ms": round((time.time() - t0) * 1000, 1),
                       "breaker": self.breaker.snapshot(), "role_token_sent": bool(settings.sf_intel_role_token)})
        return merged

    async def health(self) -> dict:
        t0 = time.time()
        try:
            async with self._client() as c:
                r = await c.get("/api/v1/health/policy-bridge", headers=self._headers())
            j = r.json() if r.status_code == 200 else {}
            counts = j.get("domains", {})
            status = "ok" if j.get("status") == "ok" else "degraded"
            if r.status_code != 200:
                status = "degraded"
            out = {"status": status, "reachable": True, "domains": counts, "domain_count": len(counts), "total_circulars": sum(counts.values()),
                   "active_points": j.get("active_points"), "collection": j.get("collection"), "components": j.get("components", {}), "probe": j.get("probe", {})}
        except Exception as e:
            out = {"status": "offline", "reachable": False, "domains": {}, "domain_count": 0, "total_circulars": 0, "error": f"{type(e).__name__}: {e}"[:160]}
        out.update({"breaker": self.breaker.snapshot(), "latency_ms": round((time.time() - t0) * 1000, 1), "checked_at": time.time(), "base_url": settings.sf_intelligence_base_url,
                    "role_token_configured": bool(settings.sf_intel_role_token), "stats": self.stats})
        if self.breaker.state == "open" and out["status"] == "ok":
            out["status"] = "degraded"
        return out

    # --------------------------------------------------------------- merge / fallback
    def _merge(self, manifest: AppManifest, results: dict[str, dict], domains: list[str]) -> dict:
        pf, pa, seen_f, seen_a = [], [], set(), set()
        rbac, confs = [], []
        for d in domains:
            r = results.get(d)
            if not r:
                continue
            rbac.append(bool(r.get("rbac_filtered")))
            if r.get("confidence") is not None:
                confs.append(r["confidence"])
            for p in r.get("policies_for") or []:
                k = (p.get("circular_id"), p.get("rule"))
                if k not in seen_f:
                    seen_f.add(k)
                    pf.append({**p, "domain": d, "generic": str(p.get("circular_id", "")).startswith("DEFAULT/GENERIC"), **circular_meta(p)})
            for p in r.get("policies_against") or []:
                k = (p.get("circular_id"), p.get("rule"))
                if k not in seen_a:
                    seen_a.add(k)
                    pa.append({**p, "domain": d, "generic": str(p.get("circular_id", "")).startswith("DEFAULT/GENERIC"), **circular_meta(p)})
        superseded = find_superseded(pa + pf)
        for p in pa + pf:
            if p.get("circular_id") in superseded:
                p["superseded"], p["superseded_by"] = True, superseded[p["circular_id"]]
        specific_against = [p for p in pa if not p["generic"] and not p.get("superseded")]
        caps, detail = merge_caps(specific_against)
        for p in pa:  # which circular(s) set each enforced cap -> HITL badge
            p["enforces"] = [] if (p["generic"] or p.get("superseded")) else [
                k for k, v in (p.get("hard_caps") or {}).items() if k in caps and _same(v, caps[k], k)]
        auth = next((p["deviation_authority"] for p in pa if p.get("deviation_authority")), "")
        auth_src = "circular" if auth else "none"
        if not auth and pa:
            auth, auth_src = manifest.default_escalation_role, "manifest_default"
        return {"policies_for": pf, "policies_against": pa, "hard_caps": caps, "hard_caps_detail": detail, "deviation_authority": auth, "deviation_authority_source": auth_src,
                "rbac_filtered": any(rbac) if rbac else True, "confidence": round(sum(confs) / len(confs), 3) if confs else None, "domains_queried": domains,
                "generic_only": bool(pa or pf) and not specific_against and all(p["generic"] for p in pa + pf), "empty_for": len(pf) == 0,
                "superseded": [{"circular_id": k, "superseded_by": v} for k, v in superseded.items()]}

    def _fallback(self, manifest: AppManifest, domains: list[str], errors: list[str]) -> dict:
        caps = dict(manifest.fallback_hard_caps)
        if not caps:
            for d in domains:
                for k, v in DEFAULT_FALLBACK.get(d, {}).items():
                    caps[k] = min(caps[k], v) if (k in caps and not k.startswith("min_")) else (max(caps[k], v) if k in caps else v)
        merged_caps, detail = merge_caps([], caps)
        pol = {"circular_id": "FALLBACK/LOCAL/BASELINE", "title": "Local conservative baseline (SF Intelligence unreachable)", "domain": "local", "generic": False,
               "rule": "SF Intelligence is offline; conservative baseline limits applied and every approval requires human sign-off.", "deviation_authority": manifest.default_escalation_role,
               "hard_caps": merged_caps}
        return {"policies_for": [], "policies_against": [pol], "hard_caps": merged_caps, "hard_caps_detail": detail, "deviation_authority": manifest.default_escalation_role,
                "deviation_authority_source": "manifest_default", "rbac_filtered": True, "confidence": None, "domains_queried": domains, "generic_only": False, "empty_for": True,
                "degraded": True, "source": "fallback"}


class _BadInput(Exception):
    pass


class _Upstream(Exception):
    pass


class _RateLimited(Exception):
    pass


_bridge: Optional[PolicyBridge] = None


def get_bridge() -> PolicyBridge:
    global _bridge
    if _bridge is None:
        _bridge = PolicyBridge()
    return _bridge
