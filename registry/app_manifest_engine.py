"""Universal N-App Metadata Engine.

Any Sundaram Finance application is described by an `AppManifest` (pure data). Onboarding a new
app = POST a manifest; no Python changes. The same manifest drives: Oracle history queries, OKF
required entities, criteria rules (safe evaluator, no eval()), SF Intelligence routing, RL candidate
actions, write-back mode and the auto-filled target form.
"""
from __future__ import annotations

import json
import re
import time
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from config.db import get_db

CLUSTERS = ["Origination", "Credit", "Legal & Tech", "CPC & Ops", "Servicing", "Collections"]
ACTION_KINDS = ["approve", "approve_modified", "escalate", "reject", "hold"]
OPS = ["==", "!=", "<", "<=", ">", ">=", "in", "not_in"]


# ----------------------------------------------------------------------------- models
class CandidateAction(BaseModel):
    name: str
    kind: Literal["approve", "approve_modified", "escalate", "reject", "hold"]
    label: str = ""


class CriteriaRule(BaseModel):
    id: str
    label: str = ""
    field: Optional[str] = None
    op: Optional[Literal["==", "!=", "<", "<=", ">", ">=", "in", "not_in"]] = None
    value: Any = None  # literal, list, or "@other_field"
    expr: Optional[str] = None  # alternative: "foir <= 55"
    on_fail: Literal["FAIL", "FLAG"] = "FLAG"
    message: str = ""

    @model_validator(mode="after")
    def _resolve(self):
        if self.expr and not (self.field and self.op):
            self.field, self.op, self.value = parse_expr(self.expr)
        if not (self.field and self.op):
            raise ValueError(f"rule {self.id}: need either field+op+value or a parseable expr")
        if not self.label:
            self.label = f"{self.field} {self.op} {self.value}"
        return self


class FormField(BaseModel):
    key: str
    label: str = ""
    type: Literal["text", "number", "select", "textarea", "boolean", "date"] = "text"
    source: Optional[str] = None  # attribute key, "@attr", or "$token" (decision, rationale, ...)
    options: list[str] = Field(default_factory=list)
    unit: str = ""
    required: bool = False
    min: Optional[float] = None
    max: Optional[float] = None

    @model_validator(mode="after")
    def _label(self):
        if not self.label:
            self.label = self.key.replace("_", " ").title()
        return self


class AppManifest(BaseModel):
    app_code: str = Field(pattern=r"^[A-Z][A-Z0-9_]{2,40}$")
    app_name: str
    cluster: Literal["Origination", "Credit", "Legal & Tech", "CPC & Ops", "Servicing", "Collections"]
    oracle_query_template: str = "SELECT * FROM borrower_loans WHERE borrower_id = :borrower_id"
    okf_required_entities: list[str] = Field(default_factory=list)
    criteria_rules: list[CriteriaRule] = Field(default_factory=list)
    sf_intel_domain: str = "credit"
    query_credit_domain: bool = True
    default_escalation_role: str = "Branch Manager"
    candidate_actions: list[CandidateAction] = Field(min_length=1)
    write_back_mode: Literal["ORACLE_STAGING", "PROXY_DRAWER", "REST_API"] = "PROXY_DRAWER"
    target_form_schema: list[FormField] = Field(default_factory=list)
    # optional extras
    description: str = ""
    portal_host: str = ""  # e.g. los.sf.internal – used by the co-pilot drawer preview
    fallback_hard_caps: dict[str, float] = Field(default_factory=dict)  # used only if SF Intelligence is down
    seed_profile: dict[str, list] = Field(default_factory=dict)  # synthetic-history generator (optional)
    amount_field: str = "loan_amount"
    sla_hours: int = 48

    @field_validator("candidate_actions", mode="before")
    @classmethod
    def _norm_actions(cls, v):
        out = []
        for a in v or []:
            if isinstance(a, str):
                a = {"name": a, "kind": infer_kind(a)}
            out.append(a)
        return out


def infer_kind(name: str) -> str:
    n = name.upper()
    if any(t in n for t in ("REJECT", "DECLINE", "DENY")):
        return "reject"
    if any(t in n for t in ("ESCALAT", "REFER", "DEVIAT")):
        return "escalate"
    if any(t in n for t in ("HOLD", "DEFER", "REQUEST", "PEND", "WAIT", "RETURN")):
        return "hold"
    if any(t in n for t in ("REDUC", "MODIF", "CONDITION", "REVISE", "RESCHED", "PARTIAL", "RESTRUCT", "TRANCHE_CUT")):
        return "approve_modified"
    return "approve"


# ----------------------------------------------------------------------------- safe evaluator
_EXPR = re.compile(r"^\s*([A-Za-z_][\w.]*)\s*(==|!=|<=|>=|<|>|not_in|in)\s*(.+?)\s*$")


def parse_expr(expr: str) -> tuple[str, str, Any]:
    m = _EXPR.match(expr)
    if not m:
        raise ValueError(f"unparseable expression: {expr!r}")
    field, op, raw = m.groups()
    try:
        val: Any = json.loads(raw)
    except Exception:
        val = raw.strip("'\"")
    return field, op, val


def _num(x: Any):
    if isinstance(x, bool):
        return x
    if isinstance(x, (int, float)):
        return float(x)
    if isinstance(x, str):
        try:
            return float(x.replace(",", ""))
        except ValueError:
            return x
    return x


def apply_op(actual: Any, op: str, expected: Any) -> bool:
    if op in ("in", "not_in"):
        seq = expected if isinstance(expected, (list, tuple, set)) else [expected]
        hit = any(_eq(actual, e) for e in seq)
        return hit if op == "in" else not hit
    if op == "==":
        return _eq(actual, expected)
    if op == "!=":
        return not _eq(actual, expected)
    a, e = _num(actual), _num(expected)
    if isinstance(a, str) or isinstance(e, str) or isinstance(a, bool) or isinstance(e, bool):
        raise TypeError("non-numeric ordering comparison")
    return {"<": a < e, "<=": a <= e, ">": a > e, ">=": a >= e}[op]


def _eq(a: Any, b: Any) -> bool:
    na, nb = _num(a), _num(b)
    if isinstance(na, float) and isinstance(nb, float):
        return abs(na - nb) < 1e-9
    return str(a).strip().lower() == str(b).strip().lower()


def get_path(attrs: dict, key: str):
    cur: Any = attrs
    for part in key.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


def evaluate_rule(rule: CriteriaRule | dict, attrs: dict) -> dict:
    r = rule if isinstance(rule, CriteriaRule) else CriteriaRule(**rule)
    actual = get_path(attrs, r.field)
    expected = r.value
    if isinstance(expected, str) and expected.startswith("@"):
        expected = get_path(attrs, expected[1:])
    base = {"id": r.id, "label": r.label, "field": r.field, "op": r.op, "expected": expected, "actual": actual,
            "severity_if_fail": r.on_fail}
    if actual is None or (isinstance(expected, str) and expected is None):
        return {**base, "status": "FLAG", "detail": f"'{r.field}' not available in evidence – verify manually"}
    try:
        ok = apply_op(actual, r.op, expected)
    except Exception:
        return {**base, "status": "FLAG", "detail": f"cannot compare {actual!r} {r.op} {expected!r}"}
    if ok:
        return {**base, "status": "PASS", "detail": r.message or "criterion satisfied"}
    return {**base, "status": r.on_fail, "detail": r.message or f"{r.field}={actual} violates {r.op} {expected}"}


def evaluate_criteria(manifest: AppManifest, attrs: dict) -> dict:
    """Sequential checklist. Overall = FAIL if any FAIL, else FLAG if any FLAG, else PASS."""
    results = [evaluate_rule(r, attrs) for r in manifest.criteria_rules]
    st = [r["status"] for r in results]
    overall = "FAIL" if "FAIL" in st else "FLAG" if "FLAG" in st else "PASS"
    return {"overall": overall, "results": results,
            "counts": {k: st.count(k) for k in ("PASS", "FLAG", "FAIL")}}


# ----------------------------------------------------------------------------- persistence
def _init() -> None:
    get_db().execute(
        """CREATE TABLE IF NOT EXISTS app_manifests(
             app_code TEXT PRIMARY KEY, cluster TEXT NOT NULL, manifest_json TEXT NOT NULL,
             builtin INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL, updated_at REAL NOT NULL)""")


def manifest_schema() -> dict:
    return AppManifest.model_json_schema()


def validate_manifest(data: dict) -> AppManifest:
    return AppManifest(**data)


def register_app(data: dict | AppManifest, builtin: bool = False, overwrite: bool = False) -> AppManifest:
    _init()
    m = data if isinstance(data, AppManifest) else AppManifest(**data)
    db = get_db()
    exists = db.execute("SELECT 1 FROM app_manifests WHERE app_code=?", (m.app_code,)).fetchone()
    if exists and not overwrite:
        raise ValueError(f"app_code {m.app_code} already registered")
    now = time.time()
    db.execute(
        "INSERT INTO app_manifests(app_code,cluster,manifest_json,builtin,created_at,updated_at) VALUES(?,?,?,?,?,?) "
        "ON CONFLICT(app_code) DO UPDATE SET manifest_json=excluded.manifest_json, cluster=excluded.cluster, updated_at=excluded.updated_at",
        (m.app_code, m.cluster, m.model_dump_json(), int(builtin), now, now))
    return m


def get_app(app_code: str) -> AppManifest:
    _init()
    row = get_db().execute("SELECT manifest_json FROM app_manifests WHERE app_code=?", (app_code,)).fetchone()
    if not row:
        raise KeyError(app_code)
    return AppManifest(**json.loads(row["manifest_json"]))


def list_apps() -> list[AppManifest]:
    _init()
    rows = get_db().execute("SELECT manifest_json FROM app_manifests ORDER BY cluster, app_code").fetchall()
    out = [AppManifest(**json.loads(r["manifest_json"])) for r in rows]
    order = {c: i for i, c in enumerate(CLUSTERS)}
    return sorted(out, key=lambda m: (order.get(m.cluster, 99), m.app_code))


def ensure_catalog() -> int:
    from registry.catalog import CATALOG
    _init()
    n = 0
    for m in CATALOG:
        if not get_db().execute("SELECT 1 FROM app_manifests WHERE app_code=?", (m.app_code,)).fetchone():
            register_app(m, builtin=True)
            n += 1
    return n
