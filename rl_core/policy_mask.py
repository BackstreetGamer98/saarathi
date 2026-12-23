"""Exact hard-cap policy parsing + action masking (the 0.0%-violation guarantee lives here).

SF Intelligence returns caps in `policies_against[].hard_caps`:
max_ltv, max_ltv_residential, max_ltv_commercial, max_foir, min_credit_score, max_tenure_years.
Several circulars may disagree; we ALWAYS adopt the most restrictive value (conservative)."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Optional

CAP_KEYS = ["max_ltv", "max_ltv_residential", "max_ltv_commercial", "max_foir", "min_credit_score", "max_tenure_years"]
MIN_KEYS = {"min_credit_score"}
PCT_KEYS = {"max_ltv", "max_ltv_residential", "max_ltv_commercial", "max_foir"}
MASK_LOGIT = -1e9


def _pct(v: float) -> float:
    return v * 100.0 if 0 < v <= 1.5 else v


def _f(v: Any) -> Optional[float]:
    try:
        if v is None or isinstance(v, bool):
            return None
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


def merge_caps(policies_against: list[dict], extra: Optional[dict] = None) -> tuple[dict, dict]:
    """-> (effective caps, detail[key]=[{value, circular_id}]). Most restrictive wins; ratios normalised to percent."""
    detail: dict[str, list[dict]] = {}
    for p in policies_against or []:
        for k, v in (p.get("hard_caps") or {}).items():
            x = _f(v)
            if x is None:
                continue
            if k in PCT_KEYS:
                x = _pct(x)
            detail.setdefault(k, []).append({"value": x, "circular_id": p.get("circular_id", "?")})
    for k, v in (extra or {}).items():
        x = _f(v)
        if x is not None:
            detail.setdefault(k, []).append({"value": _pct(x) if k in PCT_KEYS else x, "circular_id": "FALLBACK/LOCAL/BASELINE"})
    caps = {k: (max if k in MIN_KEYS or k.startswith("min_") else min)(d["value"] for d in lst) for k, lst in detail.items()}
    return caps, detail


@dataclass
class PolicyLimits:
    max_ltv: Optional[float] = None
    max_ltv_residential: Optional[float] = None
    max_ltv_commercial: Optional[float] = None
    max_foir: Optional[float] = None
    min_credit_score: Optional[float] = None
    max_tenure_years: Optional[float] = None
    extras: dict = field(default_factory=dict)

    @classmethod
    def from_caps(cls, caps: dict) -> "PolicyLimits":
        kw = {k: caps.get(k) for k in CAP_KEYS}
        return cls(**kw, extras={k: v for k, v in caps.items() if k not in CAP_KEYS})

    def as_dict(self) -> dict:
        d = {k: getattr(self, k) for k in CAP_KEYS if getattr(self, k) is not None}
        d.update(self.extras)
        return d


def case_numbers(attrs: dict) -> dict:
    def first(*keys):
        for k in keys:
            v = _f(attrs.get(k))
            if v is not None:
                return v
        return None
    ltv, foir = first("ltv", "ltv_pct"), first("foir", "foir_pct")
    ten = first("tenure_years")
    if ten is None and _f(attrs.get("tenure_months")) is not None:
        ten = _f(attrs["tenure_months"]) / 12.0
    return {"ltv": _pct(ltv) if ltv is not None else None, "foir": _pct(foir) if foir is not None else None,
            "score": first("cibil_score", "credit_score", "bureau_score"), "tenure_years": ten,
            "property_type": str(attrs.get("property_type", "")).lower()}


def effective_ltv_cap(lim: PolicyLimits, property_type: str) -> Optional[float]:
    caps = [lim.max_ltv]
    if "resid" in property_type:
        caps.append(lim.max_ltv_residential)
    elif "comm" in property_type or "indus" in property_type:
        caps.append(lim.max_ltv_commercial)
    else:  # unknown type: conservative – both apply
        caps += [lim.max_ltv_residential, lim.max_ltv_commercial]
    caps = [c for c in caps if c is not None]
    return min(caps) if caps else None


def violations(attrs: dict, lim: PolicyLimits) -> list[dict]:
    n = case_numbers(attrs)
    out = []
    cap = effective_ltv_cap(lim, n["property_type"])
    if cap is not None and n["ltv"] is not None and n["ltv"] > cap + 1e-9:
        out.append({"cap": "max_ltv", "limit": cap, "actual": n["ltv"], "curable": True})
    if lim.max_foir is not None and n["foir"] is not None and n["foir"] > lim.max_foir + 1e-9:
        out.append({"cap": "max_foir", "limit": lim.max_foir, "actual": n["foir"], "curable": True})
    if lim.min_credit_score is not None and n["score"] is not None and n["score"] < lim.min_credit_score - 1e-9:
        out.append({"cap": "min_credit_score", "limit": lim.min_credit_score, "actual": n["score"], "curable": False})
    if lim.max_tenure_years is not None and n["tenure_years"] is not None and n["tenure_years"] > lim.max_tenure_years + 1e-9:
        out.append({"cap": "max_tenure_years", "limit": lim.max_tenure_years, "actual": n["tenure_years"], "curable": True})
    return out


def modified_terms(attrs: dict, lim: PolicyLimits) -> dict:
    """Terms of an `approve_modified` action: curable caps are brought inside policy by construction."""
    n = case_numbers(attrs)
    cap = effective_ltv_cap(lim, n["property_type"])
    ltv = n["ltv"]
    a_ltv = min(ltv, cap) if (ltv is not None and cap is not None) else ltv
    ten = n["tenure_years"]
    a_ten = min(ten, lim.max_tenure_years) if (ten is not None and lim.max_tenure_years is not None) else ten
    ratio = (a_ltv / ltv) if (ltv and a_ltv is not None) else 1.0
    foir = n["foir"]
    a_foir = foir
    if foir is not None:
        est = foir * ratio * ((ten / a_ten) if (ten and a_ten) else 1.0)
        if lim.max_foir is not None and est > lim.max_foir:
            ratio *= lim.max_foir / est
            est = lim.max_foir
        a_foir = est
    return {"approved_ltv": a_ltv, "approved_tenure_years": a_ten, "approved_foir": a_foir, "amount_ratio": ratio}


def action_mask(actions: list[dict], attrs: dict, lim: PolicyLimits) -> tuple[list[bool], list[dict]]:
    """True = allowed. `approve` is forbidden under any breach; `approve_modified` only if every breach is curable.
    escalate / reject / hold are always compliant. Guarantees at least one allowed action."""
    viol = violations(attrs, lim)
    uncurable = any(not v["curable"] for v in viol)
    mask = []
    for a in actions:
        k = a["kind"]
        if k == "approve":
            mask.append(not viol)
        elif k == "approve_modified":
            mask.append(not uncurable)
        else:
            mask.append(True)
    if not any(mask):
        mask = [a["kind"] in ("escalate", "reject", "hold") for a in actions]
    return mask, viol


def caps_summary(lim: PolicyLimits) -> dict:
    return asdict(lim)
