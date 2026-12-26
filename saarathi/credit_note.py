"""The credit note: a short paper on one loan for the people who sign it, with a risk grade and its reasons. Everything comes from the record.
The grade only explains. No limit, decision or signature may read it. It is kept as it stood when the loan was decided."""
from __future__ import annotations

import json
import time
from pathlib import Path

from saarathi import service as sv
from saarathi.explain import end
from workflow import state_machine as sm
from workflow.downstream import indicative_rate

RULES = json.loads((Path(__file__).parents[1] / "policy_brain" / "risk_grade.json").read_text(encoding="utf-8"))
SOURCE = {"typed": "Typed by the officer", "paper": "Read from a document", "page": "Taken from the other system"}
CHECK = {"todo": "Not started", "checked": "Not decided", "waiting": "Waiting for more", "first": "Needs the senior credit head", "cleared": "Cleared", "rejected": "Not acceptable"}
_low = lambda t: t if t.split()[0].isupper() else t[0].lower() + t[1:]


def grade(v: dict) -> dict:
    """{grade, says, good, care, outside}. No letter at all when the circulars could not be read: that is never a good sign, and never a grade."""
    e, m = v["session"]["eligibility"], v["match"]
    good, care, outside = [], [], []
    if e["policy_source"] == "fallback" or m["source"] == "backup":
        return {"grade": "", "says": "The policy service is not answering, so there is no grade.", "good": [], "care": [], "outside": []}
    for n in v["numbers"]:
        if not n["ok"]:
            outside.append(f"{n['says']} {n['rule']}")
            continue
        close = RULES["close"].get(n["key"])
        if close is None:
            continue
        room = n["limit"] - n["actual"] if n["most"] else n["actual"] - n["limit"]
        if room < close:
            care.append(f"{n['says']} {n['rule']} That is close to the limit.")
        elif room >= RULES["strong"][n["key"]]:
            good.append(f"{n['says']} {n['rule']}")
    outside += [f"No circular covers {_low(x)}." for x in e["not_covered"]] + [f"Not met: {_low(x)}." for x in e["hard"]] + [f"{r['what']}: {_low(r['says'])}" for r in m["rows"] if m["status"] != "none" and (r["state"] == "bad" and r["cite"] and r["proof"] or r["state"] == "nocover")] + [f"A {x}. It was against policy." for x in m["outside"] if x.endswith("that was removed")]
    care += [f"{r['what']}. {r['says']}" for r in m["rows"] if r["state"] == "bad" and not r["cite"]] + [f"{o['file']} is in another name: {o['name']}." for o in m["others"]]
    care += [f"{f['what']}: {f['value']}." for f in v["evidence"]["facts"] if not f["ok"]] + [f"{_cap(x)}." for x in e["look"]]
    note = v.get("visit_note") or {}
    care += [f"Visit note: {r['what'].lower()} is {r['note']} there and {r['form']} on the form." for r in note.get("rows", []) if not r["ok"]] + [f"Visit note: {end(f['text'])}" for f in note.get("flags", []) if not f["good"]]
    good += [f"Visit note: {end(f['text'])}" for f in note.get("flags", []) if f["good"]]
    open_ = [_low(r["what"]) for r in m["rows"] if r["state"] == "ask"]
    if m["status"] == "none":
        care.append("No documents were added, so nothing on the form is proved.")
    elif open_:
        care.append(f"Not proved by a document yet: {', '.join(open_)}.")
    elif m["status"] == "ok":
        good.append("The documents agree with the form and with every circular they were compared with.")
    if v["checks"] and all(k["state"] == "cleared" for k in v["checks"] if k["before_approval"]):
        good.append("Every check that comes before approval is cleared.")
    elif v["checks_left"]:
        care.append(f"Still to be checked: {', '.join(_low(x) for x in v['checks_left'])}.")
    letter = "D" if outside else "A" if not care else "B" if len(care) == 1 else "C"
    return {"grade": letter, "says": RULES["grades"][letter] + ".", "good": good, "care": care, "outside": outside}


def _cap(t: str) -> str:
    return t[0].upper() + t[1:]


def make(v: dict) -> dict:
    """The note for the case as it stands now."""
    s, done = v["session"], v.get("sanction") or {}
    amount, months = v["asked"]["amount"], v["asked"]["months"]
    fields = {f["key"]: f["value"] for f in s["fields"]}
    rate = indicative_rate({"cibil_score": (s["bureau"] or {}).get("score")})
    rows = [{"what": r["what"], "form": r["form"], "paper": r["paper"], "limit": r["limit"], "circular": (r["cite"] or {}).get("circular", ""), "rule": (r["cite"] or {}).get("rule", ""), "state": r["state"]} for r in v["match"]["rows"] if not r["key"].startswith("form_")]
    return {"case_id": v["case_id"], "name": v["name"], "loan": s["loan"], "at": time.time(), "grade": grade(v),
            "ask": {"amount": amount, "months": months, "rate": rate, "emi": round(sv.emi(amount, rate, months)), "value": fields.get("asset_value"), "purpose": fields.get("home_use") or fields.get("purpose") or ""},
            "customer": [{"what": f["label"], "value": sv.inr(f["value"]) if f["kind"] == "money" else str(f["value"]), "from": SOURCE.get(f.get("source"), "Said by the customer")} for f in s["fields"] if f["value"] is not None and f["key"] != "applicant_name"]
            + [{"what": "Credit score", "value": str(s["bureau"]["score"]), "from": "Credit report (practice)"}],
            "policy": rows, "documents": [{"label": d["label"], "name": d["name"], "whose": d["whose"]} for d in v["evidence"]["documents"]],
            "checks": [{"what": k["label"], "state": CHECK[k["state"]], "by": k.get("decided_by") or "", "reason": k.get("reason") or "", "before": k["before_approval"]} for k in v["checks"]],
            "second": any(a["outside_policy"] for a in v["actions"] if a["name"] == "APPROVE_AS_APPLIED") or bool(v.get("first_signature")), "approved": bool(done)}


def keep(case_id: str, note: dict) -> None:
    sm.set_meta(case_id, {"credit_note": note})


async def note(case_id: str) -> dict:
    """The kept note once the loan is decided, else the note as it stands now. The decision itself is always added from the record."""
    v = await sv.case_view(case_id)
    kept = sv._case(case_id)[0]["stage_meta"].get("credit_note")
    out, first = kept or make(v), v.get("first_signature")
    decided = v["stage"] not in ("credit", "senior")
    signed = [{"who": first["by"], "as": "Credit manager", "reason": first["reason"]}] if first else []
    if decided:
        signed.append({"who": v["decided_by"], "as": "Senior credit head" if first else "Credit manager", "reason": v.get("reason") or ""})
    terms = v.get("sanction") or {}
    return out | {"decided": decided, "result": "" if not decided else "Not approved" if v["stage"] == "rejected" else "Approved", "terms": {"amount": terms.get("sanctioned_amount"), "months": terms.get("tenure_months"), "rate": terms.get("rate_pct")} if decided and v["stage"] != "rejected" else None,
                  "signed": signed, "conditions": [c["label"] for c in v["conditions"]], "kept": bool(kept), "made_up": "How close counts as close is made up for this demo."}
