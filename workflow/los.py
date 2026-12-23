"""Live LOS write-back: packages the manager's approved data for the Sundaram LOS application screen.
`payload_for` is a pure read of the committed case + audit ledger; `sync` records the auto-fill hand-off (idempotent)."""
from __future__ import annotations

import json
import time
from typing import Optional

from config.db import get_db, locked
from workflow import ledger
from workflow import state_machine as sm

DECISION_LABEL = {"approve": "Approve", "approve_modified": "Approve with Conditions", "reject": "Decline", "hold": "Hold", "escalate": "Escalate"}
APPROVING = ("approve", "approve_modified")


def _kind(c: dict) -> str:
    kinds = {a["name"]: a["kind"] for a in c["result"]["rl"]["actions"]}
    return kinds.get(c["committed"]["final_action"], "escalate")


def _audit(case_id: str) -> dict:
    for e in ledger.entries(case_id, 80):  # newest first
        if e["event_type"] in ("HUMAN_APPROVE", "HUMAN_OVERRIDE"):
            return {"audit_hash": e["hash"], "audit_id": "AUD-" + e["hash"][:12].upper(), "audit_seq": e["seq"]}
    return {"audit_hash": "", "audit_id": "", "audit_seq": None}


def payload_for(case_id: str) -> dict:
    c = sm.get_case(case_id)
    if not c["committed"]:
        raise sm.ConflictError("no LOS payload yet: the case has not been decided by the Branch Manager")
    res, com = c["result"], c["committed"]
    attrs = res["attrs"]
    kind = _kind(c)
    L = (c.get("sanction_letter_summary") or {})
    fn = (c["stage_meta"] or {}).get("field_note") or {}
    fig = fn.get("figures") or {}
    approved = kind in APPROVING
    ltv = L.get("ltv_pct") if approved and L.get("ltv_pct") is not None else attrs.get("ltv")
    foir = attrs.get("foir", fig.get("foir"))
    cibil = attrs.get("cibil_score", fig.get("cibil"))
    when = com["committed_at"]
    audit = _audit(case_id)
    p = {"case_id": case_id, "customer_id": c["customer"]["customer_id"], "applicant": c["applicant_name"], "app_code": c["app_code"], "branch_code": c["branch_code"],
         "decision": DECISION_LABEL.get(kind, "Escalate"), "decision_kind": kind, "final_action": com["final_action"],
         "sanctioned_amount": L.get("sanctioned_amount") if approved else 0, "tenure_months": L.get("tenure_months"), "rate_pct": L.get("rate_pct"),
         "ltv": ltv, "foir": foir, "cibil": cibil, "conditions": L.get("conditions") or "", "credit_rationale": (res.get("jev") or {}).get("rationale", ""),
         "approved_by": com["reviewer"], "approved_at": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(when)), "commit_ref_id": c.get("commit_ref_id"), "letter_no": L.get("letter_no"),
         **audit, "field_note_used": bool(fn), "los_application_no": "LOS-" + (c.get("commit_ref_id") or case_id).split("-")[-1] + "-" + case_id[-4:],
         "autofill_source": "SF Decision Command", "sync": com.get("los_sync") or {"status": "PENDING"}}
    return p


def sync(case_id: str, actor: str = "system") -> dict:
    p = payload_for(case_id)
    if p["sync"].get("status") == "SYNCED":
        return p
    now = time.time()
    st = {"status": "SYNCED", "synced_at": now, "los_ref": p["los_application_no"], "target": "los.sf.internal", "mode": "AUTOFILL_PAYLOAD_PUBLISHED (simulated)"}
    with locked() as db:
        r = db.execute("SELECT committed FROM cases WHERE case_id=?", (case_id,)).fetchone()
        com = json.loads(r["committed"])
        com["los_sync"] = st
        db.execute("UPDATE cases SET committed=?, updated_at=? WHERE case_id=?", (json.dumps(com, default=str), now, case_id))
        ledger.append(case_id, "LOS_AUTOFILL_SYNC", {"los_ref": st["los_ref"], "audit_id": p["audit_id"], "decision": p["decision"], "sanctioned_amount": p["sanctioned_amount"],
                                                     "fields": ["decision", "sanctioned_amount", "ltv", "foir", "cibil", "conditions", "credit_rationale", "approved_by", "approved_at", "audit_hash"]}, actor=actor)
    p["sync"] = st
    return p
