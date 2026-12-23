"""Criteria evaluation + Episodic precedents + Situation Delta (field-by-field diff vs. past precedent)."""
from __future__ import annotations

from typing import Any

from engine import episodic_memory
from registry.app_manifest_engine import AppManifest, evaluate_criteria
from rl_core.features import ID_KEYS

SKIP = ID_KEYS | {"notes", "remarks"}


def situation_delta(past: dict, current: dict, tol_pct: float = 10.0) -> list[dict]:
    rows = []
    for k in sorted((set(past) | set(current)) - SKIP):
        a, b = past.get(k), current.get(k)
        if isinstance(a, (dict, list)) or isinstance(b, (dict, list)):
            continue
        row: dict[str, Any] = {"field": k, "precedent": a, "current": b}
        if a is None or b is None:
            row.update(change="MISSING_IN_PRECEDENT" if a is None else "MISSING_IN_CURRENT", significant=False)
        elif isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
            d = b - a
            pct = (d / abs(a) * 100) if a else (0.0 if d == 0 else 100.0)
            row.update(diff=round(d, 4), pct=round(pct, 1), change="SAME" if abs(pct) < 1e-9 else ("HIGHER" if d > 0 else "LOWER"), significant=abs(pct) >= tol_pct)
        else:
            same = str(a).lower() == str(b).lower()
            row.update(change="SAME" if same else "DIFFERENT", significant=not same)
        rows.append(row)
    rows.sort(key=lambda r: (not r["significant"], r["field"]))
    return rows


def outcome_text(p: dict) -> str:
    bits = []
    if p.get("ftr_7d") is not None:
        bits.append("T+7d FTR " + ("PASS" if p["ftr_7d"] else "FAIL"))
    if p.get("dpd_90d") is not None:
        bits.append("T+90d " + ("clean repayment" if p["dpd_90d"] == 0 else f"max DPD {p['dpd_90d']}"))
    return " · ".join(bits) or "outcome pending"


def precedents(manifest: AppManifest, attrs: dict, case_id: str | None = None, k: int = 3) -> list[dict]:
    out = []
    for p in episodic_memory.top_k(manifest.app_code, attrs, k, exclude_case=case_id):
        p["outcome_summary"] = outcome_text(p)
        p["delta"] = situation_delta(p["attrs"], attrs)
        p["significant_changes"] = sum(1 for r in p["delta"] if r["significant"])
        out.append(p)
    return out


def analyze(manifest: AppManifest, attrs: dict, case_id: str | None = None) -> dict:
    return {"criteria": evaluate_criteria(manifest, attrs), "precedents": precedents(manifest, attrs, case_id)}
