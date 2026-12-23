"""Practice policy source with the same request and reply shape as SF Intelligence, so the engine cannot tell them apart.
Used when POLICY_MODE=practice. The built-in SF Intelligence starts with the same circulars."""
from __future__ import annotations

import json
from pathlib import Path

import httpx

from policy_brain.classifier import classify_hits

DOMAINS = {k: v for k, v in json.loads((Path(__file__).parent / "domains.json").read_text(encoding="utf-8")).items() if k != "note"}
PACK = json.loads((Path(__file__).parent / "practice_circulars.json").read_text(encoding="utf-8"))


def evaluate(domain: str) -> dict:
    rows = [c for d in (domain, *DOMAINS.get(domain, {}).get("also", [])) for c in PACK.get(d, [])]
    hits = [{"text": f"{c['title']}\n{c['text']}", "circular_number": c["id"]} for c in rows if c.get("tier") != "manager"]
    pol_for, pol_against = classify_hits(hits, set())
    return {"policies_for": pol_for, "policies_against": pol_against, "confidence": 1.0 if hits else 0.0, "rbac_filtered": len(hits) < len(rows)}


def _handle(request: httpx.Request) -> httpx.Response:
    if request.url.path.endswith("/policy/evaluate"):
        return httpx.Response(200, json=evaluate(json.loads(request.content)["domain"]))
    return httpx.Response(200, json={"status": "ok", "domains": {k: len(v) for k, v in PACK.items() if k != "note"}})


def transport() -> httpx.MockTransport:
    return httpx.MockTransport(_handle)
