"""Post-approval artifacts: core write-back row, sanction letter, next-department screen and checklist.
Pure builders – no I/O – so they are deterministic and unit-testable."""
from __future__ import annotations

import time
from typing import Any

SCREEN_BY_CLUSTER = {"Credit": "CPC_DISBURSEMENT", "Origination": "CPC_DISBURSEMENT", "CPC & Ops": "CPC_DISBURSEMENT",
                     "Legal & Tech": "CREDIT_HANDOVER", "Servicing": "LMS_MANDATE_NOTICE", "Collections": "LMS_MANDATE_NOTICE"}
SCREEN_TITLE = {"CPC_DISBURSEMENT": "CPC Sanction & Disbursement Desk", "CREDIT_HANDOVER": "Credit Handover", "LMS_MANDATE_NOTICE": "LMS Mandate & Notice"}
CHECKLIST = {
    "CPC_DISBURSEMENT": ["e-NACH Mandate Verified", "RC Hypothecation / MODT", "Margin Money Receipt", "Insurance Endorsement Received"],
    "CREDIT_HANDOVER": ["Title Opinion Signed Off", "Encumbrance Certificate Attached", "Handover Note Acknowledged by Credit"],
    "LMS_MANDATE_NOTICE": ["e-NACH Mandate Registered", "Customer Notice Dispatched", "LMS Schedule Updated"],
}
OUTCOME_BY_KIND = {"approve": "SANCTIONED", "approve_modified": "SANCTIONED_WITH_CONDITIONS", "reject": "DECLINED", "hold": "ON_HOLD", "escalate": "ESCALATED"}
SANCTIONED = ("SANCTIONED", "SANCTIONED_WITH_CONDITIONS")


def _first(m, form: dict, source: str, fallback: Any = None):
    for f in m.target_form_schema:
        if f.source == source and form.get(f.key) not in (None, ""):
            return form[f.key]
    return fallback


RATES: list[tuple[float, float]] = []  # the company's own, as (score from, rate a year), lowest score first. Empty: the made-up rate below


def indicative_rate(attrs: dict) -> float:
    score = attrs.get("cibil_score") or 720
    if RATES:
        return round(next((rate for low, rate in reversed(RATES) if float(score) >= low), RATES[0][1]), 2)
    return round(9.0 + max(0, 780 - float(score)) / 100 * 0.5, 2)


def build(m, case: dict, res: dict, committed: dict, seq: int, now: float | None = None) -> dict:
    now = now or time.time()
    year = time.strftime("%Y", time.localtime(now))
    ref = f"SF-CMT-{year}-{1000 + seq:04d}"
    form, attrs = committed["final_form"], res["attrs"]
    kinds = {a["name"]: a["kind"] for a in res["rl"]["actions"]}
    kind = kinds.get(committed["final_action"], "escalate")
    outcome = OUTCOME_BY_KIND.get(kind, "ESCALATED")
    sanctioned = outcome in SANCTIONED
    name = case.get("applicant_name") or "Customer"
    amount = _first(m, form, "$approved_amount", res.get("amount")) if sanctioned else 0
    try:
        amount = float(amount or 0)
    except (TypeError, ValueError):
        amount = 0.0
    tenure = _first(m, form, "$approved_tenure_months", None)
    if tenure is None:
        tenure = attrs.get("tenure_months") or (attrs.get("tenure_years") or 0) * 12
    ltv = _first(m, form, "$approved_ltv", attrs.get("ltv"))
    conditions = str(_first(m, form, "$conditions", "") or "") or ("Standard sanction conditions apply" if sanctioned else "")
    rate = indicative_rate(attrs)
    amt_txt = f"Rs {amount:,.0f}"
    if sanctioned:
        term = f" for {int(tenure)} months" if tenure else ""
        sms = f"Dear {name}, your {m.app_name} is sanctioned: {amt_txt}{term} at {rate}% p.a. Ref {ref}. - Sundaram Finance"
        mail = f"Subject: Sanction confirmation {ref}\nDear {name}, we are pleased to confirm your sanction of {amt_txt}. Disbursement follows completion of the pre-disbursement checklist."
    else:
        verb = {"DECLINED": "could not be approved", "ON_HOLD": "is on hold pending more information", "ESCALATED": "has been referred for senior review"}[outcome]
        sms = f"Dear {name}, your {m.app_name} request {verb}. Ref {ref}. - Sundaram Finance"
        mail = f"Subject: Update on your request {ref}\nDear {name}, your request {verb}. Our team will contact you."
    screen = SCREEN_BY_CLUSTER.get(m.cluster, "CPC_DISBURSEMENT")
    row = {"draft_id": f"STG-{ref[-9:]}", "table": "ai_draft_staging", "case_id": case["case_id"], "app_code": m.app_code, "case_version": case["version"] + 1,
           "status": "COMMITTED_TO_CORE", "reviewer": committed["reviewer"], "committed_at": now,
           "payload": {"commit_ref_id": ref, "decision": committed["decision"], "final_action": committed["final_action"], "form": form}}
    return {
        "commit_ref_id": ref, "oracle_staging_row": row, "downstream_screen_type": screen, "downstream_title": SCREEN_TITLE[screen],
        "sanction_letter_summary": {"outcome": outcome, "letter_no": f"SF-SAN-{year}-{1000 + seq:04d}", "sanctioned_amount": amount, "rate_pct": rate if sanctioned else None,
                                    "tenure_months": int(tenure or 0) if sanctioned else None, "ltv_pct": ltv if sanctioned else None, "conditions": conditions,
                                    "customer_sms": sms, "customer_email": mail},
        "pre_disbursement_checklist": [{"id": f"chk{i + 1}", "label": l, "done": False} for i, l in enumerate(CHECKLIST[screen])] if sanctioned else [],
        "downstream_status": "PENDING_CPC_RELEASE" if sanctioned else "CLOSED_NO_DISBURSEMENT",
        "approved_by": committed["reviewer"], "synced_at": now,
    }
