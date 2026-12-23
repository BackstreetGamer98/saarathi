"""verdict_policy: the deterministic half of the tuned model's "hybrid-extract-then-rule" contract.

The fine-tuned GGUF EXTRACTS figures; this module DECIDES (the model's own `decision` field is never trusted).
Rule (from <weights-stem>.verdict_policy.json, exported by LocalTuner next to the .gguf):
  * a required figure that is null / absent / not present in the input     -> insufficient_data
  * any cap breached (ltv/foir max, cibil min)                              -> reject
  * otherwise                                                               -> approve
The policy file travels with the weights: swap the .gguf (GEMMA_WEIGHTS_PATH) and its sibling policy is picked up automatically."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

DEFAULT_POLICY = {"mode": "hybrid-extract-then-rule", "applies_to": "pass1", "caps": {"ltv": {"max": 75}, "foir": {"max": 55}, "cibil": {"min": 700}},
                  "required_figures": ["applicant", "loan_amount", "ltv", "foir", "cibil"]}
LABEL = {"ltv": "LTV", "foir": "FOIR", "cibil": "CIBIL", "loan_amount": "Loan amount", "applicant": "Applicant name"}


def policy_path(weights: Path) -> Path:
    return weights.with_name(weights.stem + ".verdict_policy.json")


def load_policy(weights: Optional[Path] = None) -> dict:
    if weights is None:
        from brain.gemma_cpu_engine import weights_path
        weights = weights_path()
    p = policy_path(weights)
    try:
        j = json.loads(p.read_text())
        if isinstance(j.get("caps"), dict) and j["caps"]:
            return {**DEFAULT_POLICY, **j, "source": p.name}
    except (OSError, ValueError):
        pass
    return {**DEFAULT_POLICY, "source": "built-in default"}


def _present(v: Any) -> bool:
    return v not in (None, "", []) and not (isinstance(v, float) and v != v)


def decide(figures: dict, grounded: Optional[set[str]] = None, policy: Optional[dict] = None) -> dict:
    """figures: {applicant, loan_amount, ltv, foir, cibil}. `grounded` = fields whose value is traceable to the input text
    (a figure outside it is treated as missing). Returns {decision, reasons, breaches, missing, caps, policy_source}."""
    pol = policy or load_policy()
    caps = pol["caps"]
    need = [k for k in pol.get("required_figures", DEFAULT_POLICY["required_figures"]) if k != "applicant"] + (["applicant"] if "applicant" in pol.get("required_figures", []) else [])
    missing = [k for k in dict.fromkeys(need + list(caps)) if not _present(figures.get(k)) or (grounded is not None and k not in grounded and k != "applicant")]
    out = {"caps": caps, "policy_source": pol.get("source"), "missing": missing, "breaches": [], "reasons": []}
    if missing:
        out.update(decision="insufficient_data", reasons=[f"{LABEL.get(k, k)} not found in the note" for k in missing])
        return out
    for k, rule in caps.items():
        v = float(figures[k])
        if "max" in rule and v > rule["max"]:
            out["breaches"].append({"field": k, "actual": v, "limit": rule["max"], "op": "max"})
        if "min" in rule and v < rule["min"]:
            out["breaches"].append({"field": k, "actual": v, "limit": rule["min"], "op": "min"})
    if out["breaches"]:
        out.update(decision="reject", reasons=[f"{LABEL.get(b['field'], b['field'])} {b['actual']:g} {'above the maximum' if b['op'] == 'max' else 'below the minimum'} {b['limit']:g}" for b in out["breaches"]])
    else:
        out.update(decision="approve", reasons=["LTV, FOIR and CIBIL are all within policy caps"])
    return out


# ----------------------------------------------------------------------------- engine integration (called by GemmaCPUEngine)
def status(weights: Path) -> dict:
    """Shown in /api/model-status: whether a verdict policy travels with the active weights."""
    p = policy_path(weights)
    pol = load_policy(weights)
    return {"file": p.name, "present": p.exists(), "mode": pol.get("mode"), "caps": pol["caps"], "source": pol.get("source")}


def apply(data: dict, prompt_text: str, weights: Path) -> dict:
    """Recompute `decision` (+ canned rationale) of a pass-1 style object from its figures. No-op unless the object has a `decision` AND cap figures,
    or no policy file sits next to the weights. A figure the model emitted that is not present in the prompt counts as missing."""
    pol_file = policy_path(weights)
    if not isinstance(data, dict) or "decision" not in data or not pol_file.exists():
        return data
    pol = load_policy(weights)
    if not any(k in data for k in pol["caps"]):
        return data
    import re
    known = {float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", prompt_text)}
    grounded = {k for k in list(pol["caps"]) + ["loan_amount"] if isinstance(data.get(k), (int, float)) and not isinstance(data.get(k), bool) and any(abs(data[k] - n) < 1e-6 for n in known)}
    figures = {**data, "applicant": data.get("applicant") or "x"}
    res = decide(figures, grounded, pol)
    out = dict(data)
    out["decision"] = res["decision"]
    if "rationale" in out:
        out["rationale"] = {"approve": "All figures are within the stated policy caps (verdict computed by rule from the extracted figures).",
                            "reject": "One or more figures breach the stated policy caps (verdict computed by rule from the extracted figures).",
                            "insufficient_data": "Required inputs are missing, so no figures are asserted."}[res["decision"]]
    return out
