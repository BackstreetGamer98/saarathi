"""LLM provider router. LLM_PROVIDER = gemma_cpu (default) | typesafe | local | offline_sim.

gemma_cpu  : local Gemma-3-1B-IT GGUF on CPU (brain.gemma_cpu_engine); falls back to the deterministic synthesizer if weights are absent.
typesafe   : optional OpenAI-compatible private endpoint (JEV_API_URL + JEV_API_KEY, set in the environment).
local      : optional Ollama (OLLAMA_URL / OLLAMA_MODEL).
offline_sim: deterministic, rule-grounded synthesizer (no model)."""
from __future__ import annotations

import asyncio
from typing import Optional

import httpx

from config.settings import settings
from engine import jev_client
from engine.jev_client import JevOutput
from registry.app_manifest_engine import AppManifest


def provider() -> str:
    return settings.llm_provider


def fingerprint() -> str:
    """Goes into the pipeline input-hash so swapping weights / provider re-runs (rather than re-serves) cached drafts."""
    if provider() == "gemma_cpu":
        from brain.gemma_cpu_engine import weights_path
        p = weights_path()
        return f"gemma_cpu:{p.name}:{p.stat().st_mtime_ns if p.exists() else 0}"
    return provider()


async def generate(manifest: AppManifest, ctx: dict, transport: Optional[httpx.AsyncBaseTransport] = None) -> JevOutput:
    if provider() == "gemma_cpu":
        from brain.gemma_cpu_engine import GemmaCPUEngine
        base = jev_client._offline(manifest, ctx)
        return await asyncio.to_thread(GemmaCPUEngine.get().generate, manifest, ctx, base)
    return await jev_client.generate(manifest, ctx, transport=transport)


def model_status() -> dict:
    prov = provider()
    if prov == "gemma_cpu":
        from brain.gemma_cpu_engine import GemmaCPUEngine
        st = GemmaCPUEngine.get().status()
        st["active"] = st["weights_present"]
        return st
    labels = {"typesafe": f"Private AI endpoint ({settings.jev_model_name})", "local": f"Ollama ({settings.ollama_model})", "offline_sim": "Built-in rule-grounded assistant"}
    return {"provider": prov, "display_name": labels.get(prov, prov), "model_label": labels.get(prov, prov) + " · Active", "weights_file": None, "active": True, "device": "n/a",
            "override_env": "GEMMA_WEIGHTS_PATH"}
