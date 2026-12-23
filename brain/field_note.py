"""Unstructured RM / field-visit note -> structured underwriting fields.

The tuned Gemma model (schema-locked JSON, same prompt layout it was trained on) extracts applicant, loan_amount, ltv, foir, cibil.
Guards for a 1B model:  a labelled figure in the note (regex) is authoritative; a model figure is accepted only if that exact number
occurs in the note and is not a copy of another field; LTV is derived from loan/asset value when the note gives both. Anything else is
null -> verdict_policy answers insufficient_data. Risk flags and the applicant summary are built from the note text itself."""
from __future__ import annotations

import json
import re
from typing import Any, Optional

from brain import gemma_cpu_engine as g
from brain import verdict_policy

SCHEMA = {"type": "object", "required": ["applicant", "loan_amount", "ltv", "foir", "cibil", "decision", "rationale"],
          "properties": {"applicant": {"type": "string"}, "loan_amount": {"type": ["number", "null"]}, "ltv": {"type": ["number", "null"]}, "foir": {"type": ["number", "null"]},
                         "cibil": {"type": ["integer", "null"]}, "decision": {"type": "string", "enum": ["approve", "refer", "reject", "insufficient_data"]}, "rationale": {"type": "string"}}}
FIELDS = ["loan_amount", "ltv", "foir", "cibil"]
_RULES = ("Sundaram Finance Credit Decisioning — Gemma-3-1B-IT\nRules:\nPurpose: SF Decision Command runs two passes. Pass 1 extracts LTV, FOIR, CIBIL and loan amount from a loan application. "
          "Pass 2 compares policy circulars: the newest circular supersedes older ones, and any circular marked RATIONALE_REJECTED is eliminated. Every figure must come from the input; never invent numbers.\n"
          "Use only numbers present in the input.\nIf a required figure is missing, answer decision=insufficient_data and leave it null.\nNever approve when a policy cap is breached.\n"
          "Newest non-rejected circular supersedes older circulars; RATIONALE_REJECTED circulars are eliminated.\nReply with JSON only.\n")


def build_prompt(note: str, pol: dict) -> str:
    c = pol["caps"]
    caps = f"Policy caps: ltv must not exceed {c['ltv']['max']:g}; foir must not exceed {c['foir']['max']:g}; cibil must be at least {c['cibil']['min']:g}.\n"
    return _RULES + caps + "Output JSON schema:\n" + json.dumps(SCHEMA) + "\nInput:\n" + note.strip()[:3000] + "\nJSON:"


_AMT = r"(?:rs\.?|inr|₹)?\s*([\d,]+(?:\.\d+)?)\s*(lakh|lac|crore|cr)?"
_RX = {
    "ltv": r"\bltv\b[^\d.;\n]{0,25}(\d{1,3}(?:\.\d+)?)",
    "foir": r"\bfoir\b[^\d.;\n]{0,25}(\d{1,3}(?:\.\d+)?)",
    "cibil": r"\b(?:cibil|bureau|credit)\s*(?:score)?[^\d.;\n]{0,22}(\d{3})\b",
    "loan_amount": r"(?:seeking|requested|requests|asking(?:\s+for)?|loan\s+(?:of|amount)|needs?|wants?|ask(?:s|ed)?\s+for)[^\d;\n]{0,25}" + _AMT,
    "asset": r"(?:vehicle|asset|collateral|property|truck|tipper|machine)\s+(?:value|valued|worth|cost)[^\d;\n]{0,20}" + _AMT + r"|(?:worth|valued\s+at)[^\d;\n]{0,10}" + _AMT,
}


def _scale(v: float, unit: Optional[str]) -> float:
    u = (unit or "").lower()
    return v * 1e5 if u in ("lakh", "lac") else v * 1e7 if u in ("crore", "cr") else v


def _amount(m: re.Match) -> Optional[float]:
    groups = [x for x in m.groups() if x is not None]
    nums = [x for x in groups if re.fullmatch(r"[\d,]+(?:\.\d+)?", x)]
    if not nums:
        return None
    unit = next((x for x in groups if x.lower() in ("lakh", "lac", "crore", "cr")), None)
    v = g._num(nums[0])
    return _scale(v, unit) if v is not None else None


def regex_fields(note: str) -> dict:
    out: dict[str, Any] = {k: None for k in FIELDS}
    for k in ("ltv", "foir", "cibil"):
        m = re.search(_RX[k], note, re.I)
        if m:
            out[k] = float(m.group(1)) if k != "cibil" else int(m.group(1))
    m = re.search(_RX["loan_amount"], note, re.I)
    if m:
        out["loan_amount"] = _amount(m)
    m = re.search(_RX["asset"], note, re.I)
    out["_asset"] = _amount(m) if m else None
    am = re.search(r"(?i:applicant|customer|borrower|met|mr\.?|mrs\.?|ms\.?|shri|smt)\.?\s+((?:[A-Z][\w.]*\s?){1,4})", note)
    out["applicant"] = re.sub(r"^(?:Mr|Mrs|Ms|Shri|Smt)\.?\s+", "", am.group(1).strip()) if am else ""
    return out


FLAGS = [(r"over[- ]?leverag|multiple (?:running )?loans|\b[2-9] (?:running|existing|active) loans|existing (?:emi|loans?|obligation)s? (?:of|rs|₹)", "Existing obligations / over-leverage mentioned"),
         (r"cheque bounce|bounced|ecs return|emi bounce|nach return", "Repayment bounce history"), (r"\bdpd\b|overdue|delay(?:ed)? in (?:payment|repay)", "Delayed payments / DPD mentioned"),
         (r"seasonal|irregular income|cash (?:income|business)|no itr|itr not|informal", "Income is seasonal / informal"), (r"litigation|court case|legal dispute|\bnpa\b|written off|settled", "Litigation / NPA / settlement mentioned"),
         (r"not (?:yet )?(?:pulled|available|checked)|pending|awaited|to be collected|not submitted", "Documents / bureau check pending"), (r"guarantor|co-?applicant|margin money", "Support structure: guarantor / margin noted"),
         (r"clean (?:track|repayment)|no (?:overdue|defaults?)|regular repay|repeat customer", "Positive repayment track noted")]


def risk_flags(note: str, fig: dict, verdict: dict) -> list[str]:
    out = [lab for rx, lab in FLAGS if re.search(rx, note, re.I)]
    for b in verdict.get("breaches", []):
        out.append(f"POLICY: {verdict_policy.LABEL.get(b['field'], b['field'])} {b['actual']:g} {'exceeds' if b['op'] == 'max' else 'below'} {b['limit']:g}")
    for k in verdict.get("missing", []):
        if k != "applicant":
            out.append(f"MISSING: {verdict_policy.LABEL.get(k, k)} not stated in the note")
    return list(dict.fromkeys(out))


def inr(v: float) -> str:
    s = str(int(round(v)))
    if len(s) <= 3:
        return "₹" + s
    head, tail, parts = s[:-3], s[-3:], []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    return "₹" + ",".join(([head] if head else []) + parts + [tail])


def summarize(note: str, fig: dict) -> str:
    flat = re.sub(r"\b(Mr|Mrs|Ms|Dr|Shri|Smt|St)\.", lambda m: m.group(1) + "\u2024", " ".join(note.split()))
    flat = re.sub(r"\b([A-Z])\.(?=\s?[A-Z])", lambda m: m.group(1) + "\u2024", flat)
    first = re.split(r"(?<=[.!?])\s+", flat)[0][:190].replace("\u2024", ".")
    bits = [f"Loan {inr(fig['loan_amount'])}" if fig.get("loan_amount") else None, f"LTV {fig['ltv']:g}%" if fig.get("ltv") is not None else None,
            f"FOIR {fig['foir']:g}%" if fig.get("foir") is not None else None, f"CIBIL {fig['cibil']}" if fig.get("cibil") is not None else "CIBIL not stated"]
    return first.rstrip(".") + ". " + " · ".join(b for b in bits if b)


def extract(note: str, use_model: bool = True) -> dict:
    note = (note or "").strip()
    pol = verdict_policy.load_policy()
    rx = regex_fields(note)
    nums = g._numbers_in(note)
    model: dict = {}
    eng = g.GemmaCPUEngine.get()
    engine = "regex"
    if use_model and eng.available():
        try:
            model = eng._chat([{"role": "user", "content": build_prompt(note, pol)}], SCHEMA, 220, **g.PASS1_PARAMS)
            engine = f"gemma_cpu:{g.weights_path().name}"
        except Exception as e:
            eng.last_error = f"note-extract: {type(e).__name__}: {str(e)[:100]}"
    fig: dict[str, Any] = {}
    src: dict[str, str] = {}
    for k in FIELDS:
        v, r = model.get(k), rx.get(k)
        if r is not None:
            fig[k], src[k] = r, "note"
        elif g._grounded(v, nums) and not any(rx.get(o) == v for o in FIELDS if o != k) and not (k == "cibil" and not (300 <= v <= 900)) \
                and not (k in ("ltv", "foir") and not (0 < v <= 150)):
            fig[k], src[k] = v, "model"
        else:
            fig[k] = None
    if fig["ltv"] is None and fig["loan_amount"] and rx.get("_asset"):
        fig["ltv"], src["ltv"] = round(100 * fig["loan_amount"] / rx["_asset"], 1), "derived"
    app = (model.get("applicant") or "").strip() if isinstance(model.get("applicant"), str) else ""
    fig["applicant"] = rx["applicant"] or (app if app and app in note else "")
    grounded = {k for k in FIELDS if fig.get(k) is not None}
    verdict = verdict_policy.decide(fig, grounded, pol)
    return {"engine": engine, "figures": {k: fig[k] for k in ["applicant"] + FIELDS}, "sources": src, "applicant_summary": summarize(note, fig), "risk_flags": risk_flags(note, fig, verdict),
            "verdict": verdict, "model_decision": model.get("decision"), "decision_overridden": bool(model) and model.get("decision") != verdict["decision"], "note_chars": len(note)}
