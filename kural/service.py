"""One used commercial vehicle loan, from the first conversation to the release of money.

The AI fills and checks. People decide:
  field officer    confirms every value and sends the case
  credit manager   approves, changes or rejects
  senior head      must also sign when the choice goes outside policy
  CPC              releases, only after the terms were read out and the papers match"""
from __future__ import annotations

import time

from config.db import get_db
from engine.policy_bridge import get_bridge
from kural import papers, store
from kural.brains import BrainError, RedactionError
from kural.english import INDIC
from kural.extract import FIELDS, REQUIRED, VEHICLES, Found, clean, extract
from kural.languages import ASK, CHANGED, CONSENT, LANGS, TERMS
from policy_brain.ontology import ONTOLOGY
from registry.app_manifest_engine import evaluate_criteria, get_app
from rl_core.policy_mask import PolicyLimits, violations
from workflow import ledger
from workflow import state_machine as sm
from workflow.downstream import indicative_rate

APP = "CV_UNDERWRITING"
CAP_FIELD = {"max_ltv": "Loan to value", "max_foir": "Share of income going to EMIs", "min_credit_score": "Credit score", "max_tenure_years": "Loan period"}


class Problem(Exception):
    """Something the person can fix. The text is shown to them."""

    def __init__(self, text: str, status: int = 409):
        super().__init__(text)
        self.status = status


def inr(v: float) -> str:
    s = str(int(round(v)))
    head, tail, parts = s[:-3], s[-3:], []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    return "₹" + ",".join(([head] if head else []) + parts + [tail])


def emi(amount: float, yearly_rate: float, months: int) -> float:
    r = yearly_rate / 1200
    return amount * r * (1 + r) ** months / ((1 + r) ** months - 1) if r else amount / months


# ---------------------------------------------------------------- the conversation
def start(user: dict, language: str) -> dict:
    if language not in LANGS:
        raise Problem("Choose Tamil, Telugu, Hindi or English.", 422)
    s = store.create(user["id"], language)
    ledger.append(s["id"], "SESSION_STARTED", {"language": language}, actor=user["id"])
    return s


def mine(user: dict, sid: str, editing: bool = True) -> dict:
    s = store.load(sid)
    if not s or s["officer"] != user["id"]:
        raise Problem("That conversation was not found.", 404)
    if editing and s["case_id"]:
        raise Problem("This case has already been sent, so it can't be changed here.")
    return s


def consent(user: dict, s: dict, agreed: bool, method: str, clip: bytes = b"") -> dict:
    if s["status"] != "new":
        raise Problem("The customer's answer is already saved for this conversation.")
    if agreed and method == "voice" and not clip:
        raise Problem("The recording of the customer's answer is missing. Ask again.", 422)
    s["status"] = "listening" if agreed else "manual"
    note = {"agreed": agreed, "language": s["language"]}
    if agreed:
        note |= {"method": method, "question": CONSENT[s["language"]]}
        if clip:
            store.save_clip(s["id"], clip)
            import hashlib
            note["clip_sha256"] = hashlib.sha256(clip).hexdigest()
    store.save(s)  # when the customer says no, the clip is never stored
    ledger.append(s["id"], "CONSENT", note, actor=user["id"])
    return s


def _apply(s: dict, found: list[Found], source: str) -> list[str]:
    changed = []
    for f in found:
        if f.raw:
            s["spoken_name"] = f.raw
        old = s["fields"].get(f.key)
        if old and old["value"] == f.value:
            continue
        if old and old["state"] == "green":  # never overwrite what the officer confirmed; ask instead
            old["heard"] = f.value
        else:
            s["fields"][f.key] = {"value": f.value, "state": "amber", "source": source, "confidence": f.confidence}
        changed.append(f.key)
    return changed


def _move_on(s: dict) -> None:
    s["asked"] = next((k for k in REQUIRED if k not in s["fields"]), None)


async def hear(user: dict, s: dict, text: str, brain) -> dict:
    if s["status"] != "listening":
        raise Problem("The customer has not agreed to listening, so fill in the form by hand.")
    text = " ".join(text.split())[:600]
    if not text:
        return {"changed": [], "note": "", "understood": []}
    store.add_line(s["id"], text)
    found = extract(text, s["asked"])
    changed, note = _apply(s, found, "spoken"), ""
    missing = [k for k in REQUIRED if k not in s["fields"]]
    if missing and brain.name != "offline":
        name = (s["fields"].get("applicant_name") or {}).get("value")
        try:
            spoken = s.get("spoken_name", "")
            if INDIC.search(text) and not INDIC.search(spoken):
                raise RedactionError("the customer's name was not heard in this language, so it could not be hidden and nothing was sent")
            more = await brain.suggest(text, missing, [n for n in (name, spoken) if n])
            found += more
            changed += _apply(s, more, brain.name)
        except (BrainError, RedactionError) as e:
            note = f"Extra AI help skipped: {e}."
    _move_on(s)
    store.save(s)
    ledger.append(s["id"], "FIELDS_HEARD", {"fields": changed, "brain": brain.name}, actor="kural")
    return {"changed": changed, "note": note, "understood": [f"{FIELDS[f.key][0]}: {show(f.key, f.value)}" for f in found]}


def show(key: str, value) -> str:
    return inr(value) if FIELDS[key][1] == "money" else str(value)


def set_field(user: dict, s: dict, key: str, value) -> dict:
    if s["status"] == "new":
        raise Problem("Ask the customer for consent first.")
    if key not in FIELDS:
        raise Problem("That field does not exist.", 422)
    try:
        value = clean(key, value)
    except ValueError as e:
        raise Problem(str(e), 422) from None
    old = s["fields"].get(key) or {}
    source = old["source"] if old.get("value") == value else "typed"
    s["fields"][key] = {"value": value, "state": "green", "source": source}
    _move_on(s)
    store.save(s)
    ledger.append(s["id"], "FIELD_CONFIRMED", {"field": key, "source": source}, actor=user["id"])
    return s


def practice_bureau(user: dict, s: dict, score: int) -> dict:
    if not 300 <= score <= 900:
        raise Problem("A credit score is between 300 and 900.", 422)
    s["bureau"] = {"score": score, "practice": True}
    store.save(s)
    ledger.append(s["id"], "PRACTICE_BUREAU_SCORE", {"score": score}, actor=user["id"])
    return s


def attributes(s: dict) -> dict:
    v = {k: f["value"] for k, f in s["fields"].items()}
    a: dict = {}
    if v.get("applicant_name"):
        a["applicant_name"] = v["applicant_name"]
    if v.get("vehicle"):
        a["vehicle_category"] = VEHICLES[v["vehicle"]]
    if v.get("vehicle_year"):
        a["vehicle_age_years"] = max(0, time.localtime().tm_year - v["vehicle_year"])
    for k in ("loan_amount", "asset_value", "experience_years"):
        if v.get(k) is not None:
            a[k] = v[k]
    if s["bureau"]:
        a |= {"cibil_score": s["bureau"]["score"], "dpd_24m_max": 0}
    if v.get("tenure_months"):
        a["tenure_years"] = round(v["tenure_months"] / 12, 2)
    if a.get("loan_amount") and a.get("asset_value"):
        a["ltv"] = round(100 * a["loan_amount"] / a["asset_value"], 1)
    if a.get("loan_amount") and v.get("tenure_months") and v.get("monthly_income") and v.get("existing_emi") is not None:
        new = emi(a["loan_amount"], indicative_rate(a), v["tenure_months"])
        a["foir"] = round(100 * (v["existing_emi"] + new) / v["monthly_income"], 1)
    return a


def not_covered(policy: dict) -> list[str]:
    """The checks no real circular sets a limit for. Default and backup limits don't count: a missing rule is never a pass."""
    found = {k for p in policy["policies_against"] if not p.get("superseded") and not str(p.get("circular_id", "")).startswith(("DEFAULT/", "FALLBACK/")) for k in p.get("hard_caps") or {}}
    return [label for cap, label in CAP_FIELD.items() if cap not in found]


async def eligibility(s: dict) -> dict:
    a = attributes(s)
    m = get_app(APP)
    policy = await get_bridge().evaluate(m, "Used commercial vehicle loan", a, "employee")
    caps, issues = policy["hard_caps"], []
    rules = policy["policies_against"]
    for v in violations(a, PolicyLimits.from_caps(caps)):
        cap = v["cap"]
        src = next((p for p in rules if p.get("hard_caps", {}).get(cap) == v["limit"]), {})
        issue = {"what": CAP_FIELD[cap], "actual": round(v["actual"], 1), "limit": v["limit"], "circular": src.get("circular_id", ""), "rule": src.get("rule", ""), "fix": ""}
        if cap == "max_ltv" and a.get("asset_value"):
            issue["fix"] = f"A loan of {inr(a['asset_value'] * v['limit'] / 100 // 1000 * 1000)} or less would pass."
        issues.append(issue)
    hard = [r["label"] for r in evaluate_criteria(m, a)["results"] if r["status"] == "FAIL"]
    look = [r["label"] for r in evaluate_criteria(m, a)["results"] if r["status"] == "FLAG" and r["actual"] is not None and r["field"] not in ("ltv", "tenure_years")]
    missing = [FIELDS[k][0] for k in REQUIRED if k not in s["fields"]] + ([] if s["bureau"] else ["Credit score"])
    gaps = not_covered(policy)
    status = "blocked" if hard else "approval" if issues else "uncovered" if gaps else "incomplete" if missing else "pass"
    return {"status": status, "issues": issues, "not_covered": gaps, "hard": hard, "look": look, "missing": missing, "ltv": a.get("ltv"), "foir": a.get("foir"),
            "policy_source": "fallback" if policy.get("source") == "fallback" else "circulars",
            "why": ONTOLOGY.explain(policy, a, (s["fields"].get("vehicle") or {}).get("value"))}  # explains only; status above never reads it


async def policy_map() -> dict:
    m = get_app(APP)
    found = [await get_bridge().evaluate(x, "Used commercial vehicle loan", {}, "employee") for x in (m, m.model_copy(update={"sf_intel_domain": "credit"}))]
    return ONTOLOGY.map(found) | {"policy_source": "fallback" if any(p.get("source") == "fallback" for p in found) else "circulars"}


async def view(s: dict) -> dict:
    fields = [{"key": k, "label": FIELDS[k][0], "kind": FIELDS[k][1], **(s["fields"].get(k) or {"value": None, "state": "grey"})} for k in REQUIRED]
    ask = ASK.get(s["asked"] or "", {})
    return {"id": s["id"], "language": s["language"], "status": s["status"], "case_id": s["case_id"], "bureau": s["bureau"], "fields": fields, "vehicles": list(VEHICLES),
            "next": {"key": s["asked"], "text": ask.get("en", ""), "say": ask.get(s["language"], "")}, "eligibility": await eligibility(s)}


async def send(user: dict, s: dict) -> str:
    unsure = [FIELDS[k][0] for k in REQUIRED if (s["fields"].get(k) or {}).get("state") != "green" or "heard" in s["fields"][k]]
    if unsure:
        raise Problem("Confirm these first: " + ", ".join(unsure) + ".")
    if not s["bureau"]:
        raise Problem("Add the credit score first.")
    a = attributes(s)
    c = sm.create_case(APP, "CHN001", a, a["applicant_name"], user_role="employee")
    s["case_id"], s["status"] = c["case_id"], "sent"
    s.pop("spoken_name", None)
    store.save(s)
    store.drop_transcript(s["id"])  # only the values stay
    ledger.append(c["case_id"], "SENT_BY_OFFICER", {"session": s["id"]}, actor=user["id"])
    await sm.run_pipeline(c["case_id"])
    sm.submit_case(c["case_id"], actor=user["id"])
    return c["case_id"]


# ---------------------------------------------------------------- the decision
def _case(case_id: str) -> tuple[dict, dict]:
    s = store.for_case(case_id)
    if not s:
        raise Problem("That case was not found.", 404)
    return sm.get_case(case_id, include_docs=False), s


def stage(c: dict) -> str:
    done = c["committed"]
    if not done:
        return "senior" if c["stage_meta"].get("first_signature") else "credit"
    d = done["downstream"]
    if d["downstream_status"] == "DISBURSED_AND_ACTIVE":
        return "released"
    if d["downstream_status"] != "PENDING_CPC_RELEASE":
        return "rejected"
    return "final" if c["stage_meta"].get("terms_heard") else "terms"


def cases() -> list[dict]:
    out = []
    for r in get_db().execute("SELECT case_id FROM kural_sessions WHERE case_id IS NOT NULL ORDER BY updated_at DESC LIMIT 200"):
        c = sm.get_case(r["case_id"], include_docs=False)
        out.append({"case_id": c["case_id"], "name": c["applicant_name"], "amount": c["base_attrs"].get("loan_amount"), "stage": stage(c), "at": c["created_at"]})
    return out


async def case_view(case_id: str) -> dict:
    c, s = _case(case_id)
    rl = (c["result"] or {}).get("rl") or {}
    gaps = not_covered(c["result"]["policy"]) if rl else []
    actions = [{"name": a["name"], "label": a.get("label") or a["name"].replace("_", " ").capitalize(), "kind": a["kind"], "outside_policy": not a["allowed"] or bool(gaps and a["kind"] != "reject")}
               for a in rl.get("actions", []) if a["kind"] != "escalate"]
    rec = rl.get("recommended") or {}
    out = {"case_id": case_id, "name": c["applicant_name"], "stage": stage(c), "version": c["version"], "session": await view(s), "actions": actions,
           "suggested": None if rec.get("kind") == "escalate" else rec.get("name"), "suggest_senior": rec.get("kind") == "escalate",
           "similar": [{"action": p["action"].replace("_", " ").lower(), "similarity": p["similarity"], "outcome": p.get("outcome_summary", "")} for p in ((c["result"] or {}).get("precedents") or [])[:3]],
           "first_signature": c["stage_meta"].get("first_signature"), "terms_heard": c["stage_meta"].get("terms_heard"), "papers": papers.check(c["stage_meta"].get("papers"), s),
           "history": [{"at": e["ts"], "who": e["actor"], "what": e["event_type"].replace("_", " ").capitalize()} for e in ledger.entries(case_id, 60)]}
    if c["committed"]:
        d = c["committed"]["downstream"]
        out |= {"sanction": d["sanction_letter_summary"], "checklist": d["pre_disbursement_checklist"], "decided_by": c["committed"]["reviewer"], "reason": c["committed"]["reason_text"], "release_ref": d.get("disbursement_ref")}
        if d["pre_disbursement_checklist"]:
            out["terms"] = terms(c, s)
    return out


def decide(user: dict, case_id: str, action: str, version: int, reason: str) -> None:
    c, s = _case(case_id)
    if c["committed"]:
        raise Problem("This case is already decided.")
    if user["id"] == s["officer"]:
        raise Problem("The person who sent a case can't approve it.", 403)
    rl = c["result"]["rl"]
    chosen = next((a for a in rl["actions"] if a["name"] == action and a["kind"] != "escalate"), None)
    if not chosen:
        raise Problem("Choose one of the listed decisions.", 422)
    if version != c["version"]:
        raise Problem("This case changed while you were looking at it. Reload and check it again.")
    first, reason = c["stage_meta"].get("first_signature"), " ".join(reason.split())[:400]
    outside = not chosen["allowed"] or bool(chosen["kind"] != "reject" and not_covered(c["result"]["policy"]))  # no circular: two people sign
    if not first and user["role"] != "credit":
        raise Problem("The credit manager decides first.", 403)
    if first and user["role"] != "senior":
        raise Problem("This case is waiting for the senior credit head.", 403)
    if (outside or chosen["kind"] == "reject") and not reason:
        raise Problem("Write a short reason first.", 422)
    if first and outside and action != first["action"]:
        raise Problem("The senior head can agree with the credit manager's choice, or pick one that is inside policy.", 422)
    if outside and not first:
        sm.set_meta(case_id, {"first_signature": {"by": user["id"], "action": action, "reason": reason, "version": version}})
        ledger.append(case_id, "FIRST_SIGNATURE_OUTSIDE_POLICY", {"action": action, "reason": reason}, actor=user["id"])
        return
    tags = ["POLICY_DEVIATION"] if outside else ["MANAGER_DECISION"]
    if action == rl["recommended"]["name"] and not first:
        sm.approve(case_id, version, user["id"])
        return
    m = get_app(APP)
    tokens = sm.decision_tokens(m, c["result"]["attrs"], {"name": action, "kind": chosen["kind"]}, c["result"]["caps"], c["result"]["policy"], reason)
    sm.override(case_id, version, user["id"], action, sm.fill_form(m, c["result"]["attrs"], tokens), tags, reason)


# ---------------------------------------------------------------- after approval
def terms(c: dict, s: dict) -> dict:
    letter = c["committed"]["downstream"]["sanction_letter_summary"]
    amount, rate, months = letter["sanctioned_amount"], letter["rate_pct"], letter["tenure_months"]
    values = {"name": c["applicant_name"], "amount": inr(amount), "rate": rate, "months": months, "emi": inr(emi(amount, rate, months))}
    differs = amount != c["base_attrs"].get("loan_amount")
    return {k: TERMS[k].format(**values, conditions=CHANGED[k] if differs else "") for k in dict.fromkeys((s["language"], "en"))} | {"language": s["language"]}


def terms_heard(user: dict, case_id: str) -> None:
    c, s = _case(case_id)
    if stage(c) != "terms":
        raise Problem("There are no terms waiting to be read for this case.")
    if user["id"] != s["officer"]:
        raise Problem("The field officer who met the customer confirms this.", 403)
    sm.set_meta(case_id, {"terms_heard": {"by": user["id"], "at": time.time(), "language": s["language"]}})
    ledger.append(case_id, "TERMS_READ_TO_CUSTOMER", {"language": s["language"]}, actor=user["id"])


def save_papers(user: dict, case_id: str, data: dict) -> dict:
    c, s = _case(case_id)
    if stage(c) not in ("terms", "final"):
        raise Problem("Papers are checked after approval and before the money is released.")
    data = papers.tidy(data)
    result = papers.check(data, s)
    sm.set_meta(case_id, {"papers": data})
    ledger.append(case_id, "PAPERS_CHECKED", {"passed": result["passed"], "problems": [p["what"] for p in result["checks"] if not p["ok"]]}, actor=user["id"])
    return result


def tick(user: dict, case_id: str, item: str, done: bool) -> None:
    _case(case_id)
    sm.toggle_check(case_id, item, done)
    ledger.append(case_id, "CHECKLIST", {"item": item, "done": done}, actor=user["id"])


def release(user: dict, case_id: str) -> None:
    c, s = _case(case_id)
    if stage(c) == "released":
        raise Problem("This loan has already been released.")
    if stage(c) != "final":
        raise Problem("The loan must be approved and the terms read to the customer first.")
    if user["id"] in (s["officer"], c["committed"]["reviewer"], (c["stage_meta"].get("first_signature") or {}).get("by")):
        raise Problem("Someone who sent or approved this loan can't also release it.", 403)
    if not papers.check(c["stage_meta"].get("papers"), s)["passed"]:
        raise Problem("The papers don't match yet, so the money can't be released.")
    left = [i["label"] for i in c["committed"]["downstream"]["pre_disbursement_checklist"] if not i["done"]]
    if left:
        raise Problem("Still to finish: " + ", ".join(left) + ".")
    sm.complete_downstream(case_id, actor=user["id"])


# ---------------------------------------------------------------- the plug-in
async def plugin_fields(case_id: str) -> list[dict]:
    c, s = _case(case_id)
    v = {k: f["value"] for k, f in s["fields"].items()}
    a = attributes(s)
    rows = [(FIELDS[k][0], k, v.get(k)) for k in REQUIRED] + [("Credit score", "credit_score", s["bureau"]["score"]), ("Loan to value %", "ltv", a.get("ltv")), ("Case number", "case_id", case_id)]
    return [{"label": label, "key": k, "value": "" if value is None else str(value)} for label, k, value in rows]
