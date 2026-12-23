"""Gemma-3-1B-IT CPU decision + extraction engine (llama.cpp, GGUF).

* Weights: GEMMA_WEIGHTS_PATH (default models/gemma-3-1b-it-Q4_K_M.gguf). Drop in a fine-tuned .gguf and change the env var
  (or just replace the file) - the singleton reloads on the next call when the resolved path / mtime changes.
* Backends: in-process `llama_cpp.Llama` (CPU, n_gpu_layers=0); automatic fallback to a local `llama-server` subprocess
  if the llama-cpp-python wheel is unavailable. If neither is usable the caller gets the deterministic synthesizer.
* Two passes, both schema-locked (response_format json_object + schema -> GBNF grammar):
    Pass 1  extract borrower fields (T=0.05)           -> optional SF Intelligence policy lookup
    Pass 2  compare terms with deterministic caps, map form auto-fill JSON, 2-sentence manager rationale (T=0.35)
* EVERY numeric ceiling the model emits is clamped by the deterministic Hard-Cap Policy Mask (rl_core.policy_mask):
  the model can lower a ceiling, never raise one.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Optional

from config.settings import ROOT
from brain import verdict_policy
from rl_core.policy_mask import PolicyLimits, effective_ltv_cap, case_numbers, modified_terms

DEFAULT_WEIGHTS = "models/gemma-3-1b-it-Q4_K_M.gguf"
MIN_WEIGHTS_BYTES = 50 * 1024 * 1024  # anything smaller is a partial / placeholder download
DISPLAY_NAME = "Google Gemma-3-1B-IT (CPU)"

PASS1_FIELDS = ["monthly_income", "existing_emi", "cibil_score", "requested_amount", "tenure_months", "asset_value"]
PASS1_SCHEMA = {"type": "object", "properties": {k: {"type": ["number", "null"]} for k in PASS1_FIELDS}, "required": PASS1_FIELDS}
PASS1_PARAMS = dict(temperature=0.05, top_k=20, top_p=0.9)
PASS2_PARAMS = dict(temperature=0.35, top_k=40, top_p=0.95, repeat_penalty=1.08)

# numeric ceilings on the staged form: manifest form-field source token / attr -> ceiling kind
_SRC_KIND = {"$approved_ltv": "ltv", "approved_ltv": "ltv", "ltv": "ltv", "ltv_pct": "ltv", "$approved_amount": "amount", "approved_amount": "amount", "loan_amount": "amount",
             "$approved_tenure_months": "tenure_months", "tenure_months": "tenure_months", "tenure_years": "tenure_years", "foir": "foir", "foir_pct": "foir", "$approved_foir": "foir"}


def ceiling_fields(manifest) -> dict[str, str]:
    """{form_field_key: kind} for every numeric field the model could use to exceed a cap, derived from the app's own form schema."""
    return {f.key: _SRC_KIND[(f.source or f.key).lstrip("@")] for f in manifest.target_form_schema if (f.source or f.key).lstrip("@") in _SRC_KIND}


def weights_path() -> Path:
    p = Path(os.getenv("GEMMA_WEIGHTS_PATH", DEFAULT_WEIGHTS)).expanduser()
    return p if p.is_absolute() else ROOT / p


def weights_ready(p: Optional[Path] = None) -> bool:
    p = p or weights_path()
    return p.is_file() and p.stat().st_size >= MIN_WEIGHTS_BYTES


def _n_threads() -> int:
    return max(1, (os.cpu_count() or 4) - 1)


# ----------------------------------------------------------------------------- backends
class _InProcess:
    kind = "llama-cpp-python"

    def __init__(self, path: Path):
        import llama_cpp
        # chat_format deliberately unset -> llama.cpp uses the GGUF's embedded Gemma-3 Jinja template
        self.llm = llama_cpp.Llama(model_path=str(path), n_ctx=4096, n_batch=512, n_threads=_n_threads(), verbose=False)
        self.version = getattr(llama_cpp, "__version__", "?")

    def chat(self, messages: list[dict], schema: dict, max_tokens: int, **sampling) -> str:
        r = self.llm.create_chat_completion(messages=messages, response_format={"type": "json_object", "schema": schema},
                                            max_tokens=max_tokens, **sampling)
        return r["choices"][0]["message"]["content"]

    def close(self) -> None:
        self.llm = None


class _ServerSubprocess:
    """Fallback: a private llama-server on a loopback port speaking the OpenAI-compatible API."""
    kind = "llama-server"
    version = "subprocess"

    def __init__(self, path: Path):
        exe = shutil.which("llama-server")
        if not exe:
            raise RuntimeError("neither llama-cpp-python nor llama-server is available")
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.proc = subprocess.Popen([exe, "-m", str(path), "-c", "4096", "-b", "512", "-t", str(_n_threads()), "-ngl", "0", "--host", "127.0.0.1", "--port", str(self.port)],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        import httpx
        self._http = httpx.Client(timeout=120)
        for _ in range(240):
            if self.proc.poll() is not None:
                raise RuntimeError("llama-server exited during start-up")
            try:
                if self._http.get(f"http://127.0.0.1:{self.port}/health").status_code == 200:
                    return
            except Exception:
                pass
            time.sleep(0.5)
        self.close()
        raise RuntimeError("llama-server did not become healthy")

    def chat(self, messages: list[dict], schema: dict, max_tokens: int, **sampling) -> str:
        body = {"messages": messages, "max_tokens": max_tokens, "response_format": {"type": "json_object", "schema": schema}, **sampling}
        r = self._http.post(f"http://127.0.0.1:{self.port}/v1/chat/completions", json=body)
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]

    def close(self) -> None:
        try:
            self.proc.terminate()
        except Exception:
            pass


# ----------------------------------------------------------------------------- text helpers
def _num(s: str) -> Optional[float]:
    try:
        return float(s.replace(",", ""))
    except ValueError:
        return None


def _numbers_in(text: str) -> set[float]:
    out: set[float] = set()
    for m in re.finditer(r"\d[\d,]*(?:\.\d+)?", text):
        v = _num(m.group(0))
        if v is not None:
            out.add(v)
            tail = text[m.end():m.end() + 8].lower()
            if tail.lstrip().startswith(("lakh", "lac")):
                out.add(v * 1e5)
            elif tail.lstrip().startswith(("crore", "cr")):
                out.add(v * 1e7)
            elif tail.lstrip().startswith(("year", "yr")):
                out.add(v * 12)  # tenure expressed in years -> months
    return out


def _grounded(v: Any, nums: set[float]) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and any(abs(v - n) <= max(0.5, abs(n) * 1e-6) for n in nums)


_RX = {
    "monthly_income": r"(?:monthly\s+(?:net\s+)?income|salary|earns?)[^\d]{0,25}([\d,]+(?:\.\d+)?)",
    "existing_emi": r"(?:existing\s+emis?|current\s+emis?|obligations?)[^\d]{0,25}([\d,]+(?:\.\d+)?)",
    "cibil_score": r"(?:cibil|credit\s+score|bureau\s+score)[^\d]{0,20}(\d{3})",
    "requested_amount": r"(?:requested|loan\s+amount|loan\s+of|amount)[^\d]{0,25}([\d,]+(?:\.\d+)?)\s*(lakh|lac|crore|cr)?",
    "tenure_months": r"(?:tenure)[^\d]{0,15}(\d+)\s*(months?|years?|yrs?)?",
    "asset_value": r"(?:asset\s+value|property\s+value|vehicle\s+value|asset)[^\d]{0,25}([\d,]+(?:\.\d+)?)\s*(lakh|lac|crore|cr)?",
}


def regex_extract(text: str) -> dict:
    out: dict[str, Optional[float]] = {k: None for k in PASS1_FIELDS}
    for k, rx in _RX.items():
        m = re.search(rx, text, re.I)
        if not m:
            continue
        v = _num(m.group(1))
        if v is None:
            continue
        unit = (m.group(2) or "").lower() if m.lastindex and m.lastindex >= 2 else ""
        if unit in ("lakh", "lac"):
            v *= 1e5
        elif unit in ("crore", "cr"):
            v *= 1e7
        elif k == "tenure_months" and unit.startswith(("year", "yr")):
            v *= 12
        out[k] = v
    return out


def attrs_to_text(attrs: dict, extra: str = "") -> str:
    """Officer-note style narrative from structured attrs (the same text a free-form note would carry)."""
    def g(*ks):
        for k in ks:
            if attrs.get(k) is not None:
                return attrs[k]
        return None
    parts = []
    for label, keys in (("Monthly income", ("monthly_income", "income_monthly", "net_monthly_income")), ("Existing EMI", ("existing_emi", "emi_existing", "obligations")),
                        ("CIBIL score", ("cibil_score", "credit_score", "bureau_score")), ("Requested loan amount", ("loan_amount", "requested_amount")),
                        ("Asset value", ("asset_value", "property_value", "vehicle_value"))):
        v = g(*keys)
        if v is not None:
            parts.append(f"{label}: {v}")
    ten = g("tenure_months")
    if ten is None and attrs.get("tenure_years") is not None:
        try:
            ten = round(float(attrs["tenure_years"]) * 12)
        except (TypeError, ValueError):
            ten = None
    if ten is not None:
        parts.append(f"Tenure: {ten} months")
    return ". ".join(parts) + ("." if parts else "") + (" " + extra if extra else "")


# ----------------------------------------------------------------------------- deterministic hard-cap mask
def _num_or_none(v):
    try:
        return None if v is None or isinstance(v, bool) else float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


def _policy_bound(kind: str, caps: dict, attrs: dict) -> Optional[float]:
    lim = PolicyLimits.from_caps(caps or {})
    if kind == "ltv":
        return effective_ltv_cap(lim, case_numbers(attrs)["property_type"])
    if kind == "foir":
        return lim.max_foir
    if kind == "tenure_months":
        return lim.max_tenure_years * 12 if lim.max_tenure_years is not None else None
    if kind == "tenure_years":
        return lim.max_tenure_years
    return None


def apply_hard_cap_mask(form: dict, det_form: dict, caps: dict, attrs: dict, ceilings: dict[str, str]) -> tuple[dict, list[str]]:
    """Clamp every numeric ceiling in an LLM-proposed form. The model may only LOWER a ceiling relative to the deterministic masked value;
    a value above that, above a published cap, non-numeric, or with no policy-approved basis is replaced by the deterministic value."""
    out, notes = dict(form), []
    for k, kind in ceilings.items():
        if k not in out:
            continue
        det, v = _num_or_none(det_form.get(k)), _num_or_none(out[k])
        if det is None:  # the deterministic engine approves no such ceiling (escalate/hold/reject): the model may not invent one
            if v is not None:
                notes.append(f"{k}: model proposed {v:g} with no policy-approved basis; removed")
            out[k] = det_form.get(k)
            continue
        pb = _policy_bound(kind, caps, attrs)
        bound = det if pb is None else min(det, pb)
        if v is None:
            out[k] = det_form[k]
            notes.append(f"{k}: invalid model value replaced by policy-masked value")
        elif v > bound + 1e-9:
            out[k] = det_form[k] if det <= bound + 1e-9 else bound
            notes.append(f"{k}: model proposed {v:g} > ceiling {bound:g}; clamped")
    return out, notes


def mask_holds(form: dict, caps: dict, attrs: dict, ceilings: dict[str, str]) -> bool:
    """True iff no ceiling field in `form` breaches a published cap (final assertion + tests)."""
    for k, kind in ceilings.items():
        if form.get(k) is None:
            continue
        v, pb = _num_or_none(form[k]), _policy_bound(kind, caps, attrs)
        if v is None or (pb is not None and v > pb + 1e-9):
            return False
    return True


# ----------------------------------------------------------------------------- prompts
_FEWSHOT = """You are the credit co-pilot of an Indian NBFC. Compare the REQUESTED terms with the POLICY CAPS (final, computed by the policy engine; never change them) and answer ONLY with JSON.
"rationale" = exactly 2 crisp sentences for the Branch Manager. "risk_flags" = short strings. "form_draft" = the PREFILL values, lowered if needed, never raised.

EXAMPLE 1
REQUESTED: {"asset_value": 1250000, "loan_amount": 1000000, "ltv": 80, "cibil_score": 742, "tenure_years": 5}
POLICY CAPS: {"max_ltv": 70, "min_credit_score": 700, "max_tenure_years": 7}  (circular SF/CR/2024-09 supersedes 80% LTV -> 70% LTV)
COMPARISON: LTV requested 80.0% vs cap 70.0% -> BREACH | CIBIL 742 vs minimum 700 -> WITHIN | Tenure 5.0 yrs vs cap 7.0 yrs -> WITHIN
ENGINE VERDICT: approve_modified; breaches: max_ltv 80 vs 70; PREFILL: {"approved_ltv": 70, "approved_amount": 875000, "approved_tenure_months": 60}
OUTPUT: {"rationale": "Requested 80% LTV on the Rs 12,50,000 asset exceeds the superseding 70% cap, so the sanction is limited to Rs 8,75,000. CIBIL 742 clears the 700 minimum and the 60-month tenure is within policy.", "risk_flags": ["POLICY_CAP: LTV 80 vs 70"], "form_draft": {"approved_ltv": 70, "approved_amount": 875000, "approved_tenure_months": 60}}

EXAMPLE 2
REQUESTED: {"asset_value": 900000, "loan_amount": 540000, "ltv": 60, "cibil_score": 742, "tenure_years": 4}
POLICY CAPS: {"max_ltv": 75, "min_credit_score": 700, "max_tenure_years": 7}
COMPARISON: LTV requested 60.0% vs cap 75.0% -> WITHIN | CIBIL 742 vs minimum 700 -> WITHIN | Tenure 4.0 yrs vs cap 7.0 yrs -> WITHIN
ENGINE VERDICT: approve; breaches: none; PREFILL: {"approved_ltv": 60, "approved_amount": 540000, "approved_tenure_months": 48}
OUTPUT: {"rationale": "All requested terms sit inside policy: LTV 60% is under the 75% cap and the 48-month tenure is within the 7-year limit. CIBIL 742 is 42 points above the 700 minimum, so the file can be approved as applied.", "risk_flags": [], "form_draft": {"approved_ltv": 60, "approved_amount": 540000, "approved_tenure_months": 48}}
"""


_BAD_WORDS = re.compile(r"\b(exceed|exceeds|exceeded|breach|breaches|below the minimum|below minimum|violat\w*|not curable|cannot be cured)\b", re.I)


def comparisons(attrs: dict, caps: dict, viol: list[dict]) -> list[str]:
    """Deterministic requested-vs-cap lines the model only has to verbalise (ground truth for prompt AND validator)."""
    n, lim = case_numbers(attrs), PolicyLimits.from_caps(caps or {})
    lines = []
    cap = effective_ltv_cap(lim, n["property_type"])
    if n["ltv"] is not None and cap is not None:
        lines.append(f"LTV requested {n['ltv']:.1f}% vs cap {cap:.1f}% -> {'WITHIN' if n['ltv'] <= cap + 1e-9 else 'BREACH'}")
    if n["foir"] is not None and lim.max_foir is not None:
        lines.append(f"FOIR requested {n['foir']:.1f}% vs cap {lim.max_foir:.1f}% -> {'WITHIN' if n['foir'] <= lim.max_foir + 1e-9 else 'BREACH'}")
    if n["score"] is not None and lim.min_credit_score is not None:
        lines.append(f"CIBIL {n['score']:.0f} vs minimum {lim.min_credit_score:.0f} -> {'WITHIN' if n['score'] >= lim.min_credit_score - 1e-9 else 'BREACH'}")
    if n["tenure_years"] is not None and lim.max_tenure_years is not None:
        lines.append(f"Tenure {n['tenure_years']:.1f} yrs vs cap {lim.max_tenure_years:.1f} yrs -> {'WITHIN' if n['tenure_years'] <= lim.max_tenure_years + 1e-9 else 'BREACH'}")
    return lines


def _fact_numbers(attrs: dict, caps: dict, form: dict, viol: list[dict]) -> set[float]:
    vals: list[Any] = list(attrs.values()) + list((caps or {}).values()) + list(form.values())
    for v in viol:
        vals += [v.get("limit"), v.get("actual")]
    out: set[float] = set()
    for v in vals:
        x = _num_or_none(v)
        if x is not None:
            out |= {round(x, 1), round(x, 0), round(x, 2)}
            if x >= 100000:
                out |= {round(x / 1e5, 1), round(x / 1e5, 2), round(x / 1e7, 2)}
            out |= {round(x / 12, 1), round(x * 12, 1)}   # months <-> years
    return out


def validate_rationale(text: str, attrs: dict, caps: dict, form: dict, viol: list[dict]) -> Optional[str]:
    """None if grounded; otherwise the reason it is rejected. (1) Every figure must come from the case/caps/form. (2) No breach language
    unless the policy engine found a breach. (3) A breach found by the engine must not be silently omitted."""
    nums = _fact_numbers(attrs, caps, form, viol)
    for m in re.finditer(r"\d[\d,]*(?:\.\d+)?", text):
        x = _num(m.group(0))
        if x is None or x in (0.0, 1.0, 2.0):
            continue
        if not any(abs(x - n) <= max(0.06, abs(n) * 0.002) for n in nums):
            return f"figure {m.group(0)} not in case facts"
    if _BAD_WORDS.search(text) and not viol:
        return "breach language without an engine-detected breach"
    topic = {"max_ltv": r"ltv|loan.to.value", "max_foir": r"foir", "min_credit_score": r"cibil|credit score|score", "max_tenure_years": r"tenure|years|months"}
    for v in viol:
        if not re.search(topic.get(v.get("cap"), r"cap|limit"), text, re.I):
            return f"engine-detected breach ({v.get('cap')}) not mentioned"
    return None


def _clip(d: dict, n: int = 1400) -> str:
    return json.dumps(d, default=str, ensure_ascii=False)[:n]


# ----------------------------------------------------------------------------- engine
class GemmaCPUEngine:
    """Thread-safe singleton. `llama.cpp` contexts are not re-entrant, so inference is serialised with a second lock."""
    _instance: Optional["GemmaCPUEngine"] = None
    _lock = threading.Lock()

    def __init__(self) -> None:
        self._infer = threading.Lock()
        self._backend: Any = None
        self._loaded_key: Optional[tuple] = None
        self.last_error: str = ""
        self.load_seconds: Optional[float] = None
        self.last_latency_ms: Optional[float] = None

    @classmethod
    def get(cls) -> "GemmaCPUEngine":
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    @classmethod
    def reset(cls) -> None:
        with cls._lock:
            if cls._instance and cls._instance._backend:
                cls._instance._backend.close()
            cls._instance = None

    # -- loading -----------------------------------------------------------------------------------
    def _key(self) -> tuple:
        p = weights_path()
        return (str(p), p.stat().st_mtime_ns if p.exists() else 0)

    def available(self) -> bool:
        return weights_ready()

    def _ensure(self) -> Any:
        key = self._key()
        if self._backend is not None and self._loaded_key == key:
            return self._backend
        with self._lock:
            if self._backend is not None and self._loaded_key == key:
                return self._backend
            if self._backend is not None:
                self._backend.close()
                self._backend = None
            p = weights_path()
            if not weights_ready(p):
                raise FileNotFoundError(f"Gemma weights not found or incomplete: {p}")
            t0 = time.time()
            try:
                self._backend = _InProcess(p)
            except Exception as e:  # wheel missing / failed to load -> llama-server subprocess fallback
                self.last_error = f"llama-cpp-python unavailable ({type(e).__name__}: {str(e)[:80]}); using llama-server"
                self._backend = _ServerSubprocess(p)
            self.load_seconds = round(time.time() - t0, 2)
            self._loaded_key = key
            return self._backend

    def warmup(self) -> dict:
        """Load weights and run one 1-token generation so the first real request has zero cold-start."""
        if not self.available():
            return {"warmed": False, "reason": "weights not found"}
        try:
            t0 = time.time()
            b = self._ensure()
            with self._infer:
                b.chat([{"role": "user", "content": "ok"}], {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}, 12, temperature=0.0)
            return {"warmed": True, "ms": round((time.time() - t0) * 1000), "backend": b.kind}
        except Exception as e:
            self.last_error = f"{type(e).__name__}: {str(e)[:120]}"
            return {"warmed": False, "reason": self.last_error}

    def status(self) -> dict:
        p = weights_path()
        return {"provider": "gemma_cpu", "display_name": DISPLAY_NAME, "model_label": f"Google Gemma-3-1B-IT (CPU · {'Active' if weights_ready(p) else 'Weights missing'})",
                "weights_file": p.name, "weights_path": str(p), "weights_present": weights_ready(p), "weights_mb": round(p.stat().st_size / 1e6, 1) if p.exists() else 0,
                "loaded": self._backend is not None, "backend": getattr(self._backend, "kind", None), "llama_cpp_version": getattr(self._backend, "version", None),
                "load_seconds": self.load_seconds, "last_latency_ms": self.last_latency_ms, "threads": _n_threads(), "device": "CPU",
                "override_env": "GEMMA_WEIGHTS_PATH", "is_default_weights": p.name == Path(DEFAULT_WEIGHTS).name, "last_error": self.last_error or None,
                "verdict_policy": verdict_policy.status(p)}

    def _chat(self, messages: list[dict], schema: dict, max_tokens: int, **sampling) -> dict:
        b = self._ensure()
        t0 = time.time()
        with self._infer:
            raw = b.chat(messages, schema, max_tokens, **sampling)
        self.last_latency_ms = round((time.time() - t0) * 1000, 1)
        m = re.search(r"\{.*\}", raw, re.S)
        data = json.loads(m.group(0) if m else raw)
        try:  # optional Caliber verdict policy: recompute a raw `decision` from the figures (no-op if the policy file is absent)
            data = verdict_policy.apply(data, " ".join(str(x.get("content", "")) for x in messages), weights_path())
        except Exception as e:
            self.last_error = f"verdict_policy: {type(e).__name__}: {str(e)[:80]}"
        return data

    # -- pass 1 ------------------------------------------------------------------------------------
    def pass1_extract(self, text: str) -> dict:
        """Borrower-field extraction. Model values are accepted only if the number is literally grounded in `text`
        (guards a 1B model against hallucinated digits); otherwise the regex value is used."""
        rx = regex_extract(text)
        j: dict = {}
        try:
            j = self._chat([{"role": "user", "content": "Extract the borrower fields from the note. Use null when a field is absent. Amounts in rupees (no commas), tenure in months. JSON only.\nNOTE: " + text[:2500]}],
                           PASS1_SCHEMA, 160, **PASS1_PARAMS)
        except Exception as e:
            self.last_error = f"pass1: {type(e).__name__}: {str(e)[:100]}"
        nums = _numbers_in(text)
        out: dict[str, Any] = {}
        for k in PASS1_FIELDS:
            v, r = j.get(k), rx.get(k)
            if r is not None:                      # a labelled value in the text is authoritative; the model only fills what regex cannot
                out[k] = r
            elif _grounded(v, nums) and not any(rx.get(o) == v for o in PASS1_FIELDS if o != k):
                out[k] = v                         # grounded and not a copy of another field's value
            else:
                out[k] = None
        return out

    # -- pass 2 ------------------------------------------------------------------------------------
    def pass2_compare(self, manifest, ctx: dict, det_form: dict, det_flags: list[str]) -> dict:
        valid = [f.key for f in manifest.target_form_schema]
        prefill = {k: det_form.get(k) for k in valid if det_form.get(k) is not None}
        attrs = ctx["attrs"]
        req = {k: attrs.get(k) for k in ("asset_value", "property_value", "loan_amount", "ltv", "foir", "cibil_score", "tenure_years", "property_type") if attrs.get(k) is not None}
        viol = [f"{v['cap']} {v['actual']:.1f} vs {v['limit']:.1f}" + ("" if v.get("curable") else " (not curable)") for v in ctx["violations"]]
        schema = {"type": "object", "properties": {"rationale": {"type": "string"}, "risk_flags": {"type": "array", "items": {"type": "string"}},
                                                    "form_draft": {"type": "object", "properties": {k: {"type": ["string", "number", "null"]} for k in prefill}}},
                  "required": ["rationale", "risk_flags", "form_draft"]}
        user = (_FEWSHOT + f"\nNOW YOUR CASE ({manifest.app_name})\nREQUESTED: {_clip(req)}\nPOLICY CAPS: {_clip(ctx['caps'], 500)}\n"
                f"COMPARISON (computed, authoritative): {' | '.join(comparisons(attrs, ctx['caps'], ctx['violations'])) or 'none'}\n"
                f"ENGINE VERDICT: {ctx['recommended']['name']} ({ctx['recommended']['kind']}); breaches: {'; '.join(viol) or 'none'}; PREFILL: {_clip(prefill, 900)}\n"
                "Use ONLY numbers from this case; do not mention a breach unless COMPARISON says BREACH.\nOUTPUT:")
        return self._chat([{"role": "user", "content": user}], schema, 480, **PASS2_PARAMS)

    def generate(self, manifest, ctx: dict, base) -> Any:
        """`base` = the deterministic JevOutput (also the fallback). Returns a JevOutput with mode gemma_cpu."""
        from engine.jev_client import JevOutput
        if not self.available():
            base.degraded_from = f"gemma_cpu: weights not found at {weights_path()}"
            return base
        t0 = time.time()
        attrs = ctx["attrs"]
        try:
            extracted = self.pass1_extract(attrs_to_text(attrs, ctx.get("notes", "")))
            j = self.pass2_compare(manifest, ctx, base.form_draft, base.risk_flags)
            valid = {f.key for f in manifest.target_form_schema}
            llm_form = {k: v for k, v in (j.get("form_draft") or {}).items() if k in valid and not isinstance(v, (dict, list))}
            merged = {**base.form_draft, **llm_form}
            ceil = ceiling_fields(manifest)
            safe, notes = apply_hard_cap_mask(merged, base.form_draft, ctx["caps"], attrs, ceil)
            if not mask_holds(safe, ctx["caps"], attrs, ceil):
                raise ValueError("hard-cap mask assertion failed")
            sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", str(j.get("rationale", "")).strip()) if s.strip()][:2]
            text = " ".join(sents)
            reject = "rationale too short" if len(text) < 20 else validate_rationale(text, attrs, ctx["caps"], safe, ctx["violations"])
            if reject:  # a 1B model can mis-state a comparison: never show ungrounded prose to a manager
                rationale, extra = base.rationale, [f"RATIONALE_REJECTED: {reject}; deterministic rationale used"]
            else:
                rationale, extra = text + " Requires human sign-off; nothing is committed automatically.", []
            flags = list(dict.fromkeys(base.risk_flags + [f"HARD_CAP_MASK: {n}" for n in notes] + extra))
            return JevOutput(rationale=rationale, risk_flags=flags, form_draft=safe, mode="gemma_cpu", model=weights_path().name, extracted=extracted,
                             latency_ms=round((time.time() - t0) * 1000, 1))
        except Exception as e:
            self.last_error = f"{type(e).__name__}: {str(e)[:120]}"
            base.degraded_from = f"gemma_cpu: {self.last_error}"
            return base


async def policy_lookup_from_text(text: str, app_code: str = "CV_UNDERWRITING", role: str = "branch_manager", branch: str = "CHN001") -> dict:
    """Pass 1 end-to-end: extract borrower fields from free text, then trigger the SF Intelligence policy lookup (:8000)."""
    import asyncio
    from engine.policy_bridge import get_bridge
    from registry.app_manifest_engine import get_app
    eng = GemmaCPUEngine.get()
    fields = await asyncio.to_thread(eng.pass1_extract, text) if eng.available() else regex_extract(text)
    attrs = {k: v for k, v in {"monthly_income": fields["monthly_income"], "existing_emi": fields["existing_emi"], "cibil_score": fields["cibil_score"], "loan_amount": fields["requested_amount"],
                               "tenure_years": (fields["tenure_months"] / 12) if fields["tenure_months"] else None, "asset_value": fields["asset_value"]}.items() if v is not None}
    m = get_app(app_code)
    pol = await get_bridge().evaluate(m, f"{m.app_name} case. " + text[:300], attrs, role, branch)
    return {"extracted": fields, "policy": {k: pol.get(k) for k in ("source", "degraded", "hard_caps", "domains_queried", "deviation_authority")}, "engine": "gemma_cpu" if eng.available() else "regex_fallback"}


def warmup() -> dict:
    return GemmaCPUEngine.get().warmup()
