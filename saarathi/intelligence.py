"""SF Intelligence, the policy brain that runs inside Saarathi (sf_intelligence/): questions, circulars, uploads, expert review and
blocked attempts. It answers only Saarathi, with keys made on this computer. Saarathi decides who may do what before calling it."""
from __future__ import annotations

import asyncio
import json
import os
import secrets
import time
from pathlib import Path
from urllib.parse import quote

import httpx

import engine.policy_bridge as bridge
from config.settings import ROOT, settings
from policy_brain.classifier import _split_sentences
from policy_brain.local import DOMAINS, PACK
from workflow import ledger

KEYS = ROOT / "data" / "sf_intelligence.env"
NAMES = ("SAARATHI_SFI_KEY", "SAARATHI_SFI_ADMIN", "SAARATHI_SFI_MANAGER", "SAARATHI_SFI_LITELLM")
AREAS = [v["area"] for v in DOMAINS.values()] + ["Operations"]
READS_MANAGER = ("credit", "senior", "expert")
OFF = "The policy service is not running. Open Docker Desktop, then start Saarathi again."


def make_keys(path: Path = KEYS) -> None:
    if not path.exists():
        path.parent.mkdir(exist_ok=True)
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            f.writelines(f"{n}={secrets.token_urlsafe(32)}\n" for n in NAMES)


def keys() -> dict:
    saved = dict(x.split("=", 1) for x in KEYS.read_text().split() if "=" in x) if KEYS.exists() else {}
    return saved | {n: os.environ[n] for n in NAMES if os.environ.get(n)}


def base_url() -> str:
    return f"http://127.0.0.1:{os.environ.get('SAARATHI_SFI_PORT', '8610')}"


def mode() -> str:
    """auto: the built-in SF Intelligence once it has been set up, else the practice circulars. After it has been set up Saarathi
    never slips back to the practice circulars, because the policy expert may have changed the rules since."""
    m = os.environ.get("POLICY_MODE", "auto")
    if m not in ("auto", "practice", "built_in", "sf_intelligence"):
        raise RuntimeError("POLICY_MODE must be auto, practice, built_in or sf_intelligence")
    if m in ("auto", "practice") and os.environ.get("SAARATHI_MODE", "").strip().lower() == "company":
        return "built_in"  # made-up circulars must never decide on the company's own customers
    return m if m != "auto" else "built_in" if KEYS.exists() else "practice"


class Transport(httpx.AsyncBaseTransport):
    """Adds Saarathi's key to every call the policy bridge makes."""

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        request.headers["X-Saarathi-Key"] = keys().get("SAARATHI_SFI_KEY", "")
        async with httpx.AsyncHTTPTransport() as t:
            r = await t.handle_async_request(request)
            return httpx.Response(r.status_code, headers=r.headers, content=await r.aread())


def use() -> None:
    settings.sf_intelligence_base_url = base_url()
    settings.policy_cache_ttl = 20  # a new circular reaches loan checks within seconds


class Refused(Exception):
    def __init__(self, text: str, status: int):
        super().__init__(text)
        self.status = status


def _headers(user: dict) -> dict:
    k = keys()
    h = {"X-Saarathi-Key": k.get("SAARATHI_SFI_KEY", ""), "X-User-Email": f"{user['id']}@saarathi.local", "X-User-Role": user["role"], "X-Branch-Code": "CHN001"}
    if user["role"] in READS_MANAGER:
        h["X-Role-Token"] = k.get("SAARATHI_SFI_MANAGER", "")
    if user["role"] == "expert":
        h["X-SME-Admin-Key"] = k.get("SAARATHI_SFI_ADMIN", "")
    return h


async def call(user: dict, method: str, path: str, **kw) -> httpx.Response:
    if mode() != "built_in":
        raise Refused(OFF, 503)
    try:
        async with httpx.AsyncClient(base_url=base_url(), timeout=75, headers=_headers(user)) as c:
            r = await c.request(method, "/api/v1" + path, **kw)
    except httpx.TransportError:
        raise Refused(OFF, 503) from None
    if r.status_code >= 400:
        try:
            d = r.json().get("detail")
        except ValueError:
            d = None
        raise Refused(d if isinstance(d, str) else "Check what you entered and try again.", r.status_code if r.status_code < 500 else 502)
    return r


async def running() -> bool:
    if mode() != "built_in":
        return False
    try:
        async with httpx.AsyncClient(base_url=base_url(), timeout=2) as c:
            return (await c.get("/health/live")).status_code == 200
    except httpx.HTTPError:
        return False


def tier(user: dict) -> str:
    return "manager" if user["role"] in READS_MANAGER else "general"


async def ask(user: dict, question: str) -> dict:
    r = await call(user, "POST", "/chat", json={"query": question, "access_tier": tier(user)})
    text, last = "", {}
    for line in r.text.splitlines():
        if line.startswith("data: "):
            last = json.loads(line[6:])
            text += last.get("token", "")
    status = {"answered": "sure" if last.get("tier") == "verified" else "unsure", "escalated": "sent", "out_of_scope": "outside", "blocked": "blocked"}.get(last.get("status"))
    if not status:
        raise Refused("No full answer came back. Ask again.", 502)
    out = {"status": status, "answer": "", "circulars": []}
    if status in ("sure", "unsure"):
        out |= {"answer": text.replace("**Per verified internal policy:**\n\n", ""), "circulars": last["citations"], "confidence": last["confidence"], "ai": bool(last.get("model")) and last["model"] != "grounded-local"}
    elif status == "blocked":
        out["by_expert"] = not last.get("escalated_to_manager")
    return out


def changed(user: dict, what: str, detail: dict) -> None:
    """The rules may be different now: record who did it and forget remembered policy answers."""
    ledger.append(None, what, detail, actor=user["id"])
    bridge.get_bridge().cache.clear()
    _RULES.clear()


_RULES: dict[str, tuple[float, list[dict]]] = {}
KEEP = 300  # seconds. A change made in Saarathi clears it at once
_READER = {"id": "saarathi", "role": "officer"}  # reads only what every member of staff may read
_WORDS = "encumbrance certificate search report plan income papers bank statements mandatory covering years"


async def rules(domain: str) -> list[dict]:
    """Every sentence of every circular in force in one area, word for word. The policy check returns only its best eight rules for an area;
    this is for finding a rule that must not be missed, and for proving that a quoted rule is really in its circular."""
    kept = _RULES.get(domain)
    if kept and time.monotonic() - kept[0] < KEEP:
        return kept[1]
    parts = [domain, *DOMAINS.get(domain, {}).get("also", [])]
    if mode() == "practice":
        texts = [(c["id"], c["title"], "", c["text"]) for d in parts for c in PACK.get(d, []) if c.get("tier") != "manager"]
    else:
        areas = {a for d in parts for a in (DOMAINS.get(d, {}).get("area"), *DOMAINS.get(d, {}).get("old_areas", [])) if a}
        ids = [c["circular_number"] for c in (await call(_READER, "GET", "/circulars")).json()["circulars"] if c["department"] in areas and c["status"] == "ACTIVE" and c["access_tier"] == "general"]
        gate = asyncio.Semaphore(6)

        async def one(cid: str) -> dict:
            async with gate:
                return (await call(_READER, "GET", "/circulars/" + quote(cid, safe="/"), params={"q": _WORDS})).json()
        texts = [(c["circular_id"], c["title"], x["clause"] if c["total_chunks"] > 1 else "", x["text"]) for c in await asyncio.gather(*map(one, ids)) for x in c["clauses"]]
    out = [{"circular": cid, "title": title, "clause": clause, "rule": sent, "sentence": n} for cid, title, clause, text in texts for n, sent in enumerate(_split_sentences(text), 1)]
    _RULES[domain] = (time.monotonic(), out)
    return out


if __name__ == "__main__":
    make_keys()
