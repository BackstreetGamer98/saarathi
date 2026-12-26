"""One loan of any kind, from the first conversation to the release of money.

The AI fills and checks. People decide:
  field officer    confirms every value and sends the case
  credit manager   approves, changes or rejects
  senior head      must also sign when the choice goes outside policy
  CPC              releases, only after the terms were read out and the papers match"""
from __future__ import annotations

import asyncio
import time

import engine.policy_bridge as bridge
from config.db import get_db
from saarathi import mixed, papers, property as pr, store
from saarathi.brains import BrainError, RedactionError
from saarathi.english import INDIC
from saarathi.extract import Found, clean, extract
from saarathi.recovery import STEPS
from saarathi.servicing import KINDS
from saarathi.languages import CHANGED, CONSENT, FEE, LANGS, TERMS, ask
from saarathi.loans import CHECKS, ENGINE_CHECKS, LOANS, RESIDENTIAL, VEHICLES, Loan, Variant
from policy_brain.ontology import ONTOLOGY
from registry.app_manifest_engine import AppManifest, evaluate_criteria, get_app
from rl_core.policy_mask import PolicyLimits, violations
from workflow import ledger
from workflow import state_machine as sm
from workflow.downstream import indicative_rate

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


def values(s: dict) -> dict:
    return {k: f["value"] for k, f in s["fields"].items()}


def loan_of(s: dict) -> Loan:
    return LOANS[s["loan"]]


def variant_of(s: dict) -> Variant | None:
    return loan_of(s).variant(values(s))


def wanted(s: dict) -> list[str]:
    return loan_of(s).asks(values(s))


# ---------------------------------------------------------------- the conversation
def start(user: dict, language: str, loan: str = "cv") -> dict:
    if language not in LANGS:
        raise Problem("Choose Tamil, Telugu, Hindi or English.", 422)
    if loan not in LOANS:
        raise Problem("Choose a loan from the list.", 422)
    s = store.create(user["id"], language, loan)
    ledger.append(s["id"], "SESSION_STARTED", {"language": language, "loan": loan}, actor=user["id"])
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
    _move_on(s)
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
    """Fills empty lines with what the company already knew, for the officer to confirm, and finds the next question."""
    if s.get("brought") and s["status"] != "new":
        for k in wanted(s):
            if k in s["brought"] and k not in s["fields"]:
                s["fields"][k] = {"value": s["brought"][k], "state": "amber", "source": "company"}
    s["asked"] = next((k for k in wanted(s) if k not in s["fields"]), None)


def _language(user_id: str, s: dict, to: str, by: str) -> None:
    ledger.append(s["id"], "LANGUAGE_CHANGED", {"from": s["language"], "to": to, "by": by}, actor=user_id)
    s["language"] = to


def set_language(user: dict, s: dict, language: str) -> dict:
    """The officer picks the language to read aloud in. After that it no longer changes by itself."""
    if language not in LANGS:
        raise Problem("Choose Tamil, Telugu, Hindi or English.", 422)
    if s["status"] == "new":
        raise Problem("Ask for consent in the language you chose first.")
    if language != s["language"]:
        _language(user["id"], s, language, "officer")
    s["language_fixed"] = True
    store.save(s)
    return s


async def hear(user: dict, s: dict, text: str, brain, spoken: str = "") -> dict:
    if s["status"] != "listening":
        raise Problem("The customer has not agreed to listening, so fill in the form by hand.")
    text = " ".join(text.split())[:600]
    if not text:
        return {"changed": [], "note": "", "understood": []}
    store.add_line(s["id"], text)
    heard = mixed.detect(text) or spoken
    if heard:
        s["heard"] = (s.get("heard") or [])[-3:] + [heard]
        if not s.get("language_fixed") and mixed.follow(s["heard"], s["language"]) != s["language"]:
            _language("saarathi", s, heard, "customer")
    loan = loan_of(s)
    found = extract(text, s["asked"], loan, set(s["fields"]))
    changed, note = _apply(s, found, "spoken"), ""
    missing = [k for k in wanted(s) if k not in s["fields"]]
    if missing and brain.name != "offline":
        name = (s["fields"].get("applicant_name") or {}).get("value")
        try:
            spoken = s.get("spoken_name", "")
            if INDIC.search(text) and not INDIC.search(spoken):
                raise RedactionError("the customer's name was not heard in this language, so it could not be hidden and nothing was sent")
            more = await brain.suggest(text, missing, [n for n in (name, spoken) if n], loan)
            found += more
            changed += _apply(s, more, brain.name)
        except (BrainError, RedactionError) as e:
            note = f"Extra AI help skipped: {e}."
    _move_on(s)
    store.save(s)
    ledger.append(s["id"], "FIELDS_HEARD", {"fields": changed, "brain": brain.name}, actor="saarathi")
    return {"changed": changed, "note": note, "understood": [f"{loan.label_of(f.key)}: {show(loan, f.key, f.value)}" for f in found], "language": heard}


def show(loan: Loan, key: str, value) -> str:
    return inr(value) if loan.spec(key)[1] == "money" else str(value)


def set_field(user: dict, s: dict, key: str, value) -> dict:
    if s["status"] == "new":
        raise Problem("Ask the customer for consent first.")
    if key not in loan_of(s).fields:
        raise Problem("That field does not exist.", 422)
    try:
        value = clean(key, value, loan_of(s))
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


def found_customer(user: dict, s: dict, number: str, known: dict | None) -> int:
    """What the company's backend knows about this customer. It fills empty lines only, and the officer confirms every one."""
    if s["status"] == "new":
        raise Problem("Ask the customer for consent first.")
    if known is None:
        raise Problem("There is no customer with that number.", 404)
    loan, had, s["brought"] = loan_of(s), len(s["fields"]), dict(s.get("brought") or {})
    for k in loan.fields:
        if known.get(k) not in (None, ""):
            try:
                s["brought"][k] = clean(k, known[k], loan)
            except ValueError:
                continue
    s["customer_number"] = number
    _move_on(s)
    store.save(s)
    ledger.append(s["id"], "CUSTOMER_FOUND", {"fields": sorted(s["brought"])}, actor=user["id"])
    return len(s["fields"]) - had


def bureau_score(user: dict, s: dict, score) -> dict:
    """A score that came from the company's backend."""
    if isinstance(score, bool) or not isinstance(score, (int, float)) or not 300 <= score <= 900:
        raise Problem("Your backend gave no credit score between 300 and 900 for this customer.")
    s["bureau"] = {"score": int(score), "practice": False}
    store.save(s)
    ledger.append(s["id"], "CREDIT_SCORE_RECEIVED", {"score": int(score)}, actor=user["id"])
    return s


def attributes(s: dict) -> dict:
    v = values(s)
    if s.get("valued") and v.get("asset_value"):
        v["asset_value"] = min(v["asset_value"], s["valued"])  # the accepted valuation, when it is lower than we were told
    a: dict = {}
    if v.get("applicant_name"):
        a["applicant_name"] = v["applicant_name"]
    if v.get("vehicle"):
        a["vehicle_category"] = VEHICLES.get(v["vehicle"], v["vehicle"])
    if v.get("condition") == "New":
        a["vehicle_age_years"] = 0
    elif v.get("vehicle_year"):
        a["vehicle_age_years"] = max(0, time.localtime().tm_year - v["vehicle_year"])
    if v.get("property_kind"):
        a["property_type"] = RESIDENTIAL.get(v["property_kind"], "residential")
    for k in ("loan_amount", "asset_value", "experience_years", "yearly_sales", "land_acres", "owns_home", "purpose", "work", "business_kind", "home_use", "old_balance", "months_paid"):
        if v.get(k) is not None:
            a[k] = v[k]
    if s["bureau"]:
        a |= {"cibil_score": s["bureau"]["score"], "dpd_24m_max": 0}
    if v.get("tenure_months"):
        a["tenure_years"] = round(v["tenure_months"] / 12, 2)
    if a.get("loan_amount") and a.get("asset_value"):
        behind = v.get("old_balance") or 0 if s["loan"] == "topup" else 0  # a top-up sits on top of the loan already there
        a["ltv"] = round(100 * (a["loan_amount"] + behind) / a["asset_value"], 1)
    if a.get("loan_amount"):
        a["loan_lakh"] = round(a["loan_amount"] / 100_000, 2)
        if v.get("work_cost"):
            a["cost_pct"] = round(100 * a["loan_amount"] / v["work_cost"], 1)
        if s["loan"] == "takeover" and v.get("old_balance"):
            a["over_balance_pct"] = max(0, round(100 * a["loan_amount"] / v["old_balance"] - 100, 1))
        if a.get("yearly_sales"):
            a["turnover_pct"] = round(100 * a["loan_amount"] / a["yearly_sales"], 1)
    if a.get("tenure_years"):
        if "vehicle_age_years" in a:
            a["asset_age_at_end"] = round(a["vehicle_age_years"] + a["tenure_years"], 1)
        if v.get("age_years"):
            a["age_at_maturity"] = round(v["age_years"] + a["tenure_years"], 1)
    if a.get("loan_amount") and v.get("tenure_months") and v.get("monthly_income") and v.get("existing_emi") is not None and ("joint_income" not in loan_of(s).fields or v.get("joint_income") is not None):
        new = emi(a["loan_amount"], indicative_rate(a), v["tenure_months"])
        a["foir"] = round(100 * (v["existing_emi"] + new) / (v["monthly_income"] + (v.get("joint_income") or 0)), 1)
    return a


def subsidy_note(s: dict) -> str:
    """A pointer for the officer, from the public PMAY-U 2.0 figures. It is not a check and changes nothing."""
    v = values(s)
    if s["loan"] != "affordable" or any(v.get(k) is None for k in ("monthly_income", "joint_income", "loan_amount", "asset_value", "owns_home")):
        return ""
    fits = 12 * (v["monthly_income"] + v["joint_income"]) <= 900_000 and v["loan_amount"] <= 2_500_000 and v["asset_value"] <= 3_500_000 and v["owns_home"] == "No"
    return "This family may qualify for the PMAY home subsidy. Check the current scheme rules, the town and the carpet area." if fits else ""


def not_covered(policy: dict, needs: tuple | list) -> list[str]:
    """The checks no real circular sets a limit for. Default and backup limits don't count: a missing rule is never a pass."""
    found = {k for p in policy["policies_against"] if not p.get("superseded") and not str(p.get("circular_id", "")).startswith(("DEFAULT/", "FALLBACK/")) for k in p.get("hard_caps") or {}}
    return [CHECKS[cap][0] for cap in needs if cap not in found]


def breaches(a: dict, caps: dict) -> list[dict]:
    """Every limit this loan breaks: the engine's four, then the ones circulars state but the engine doesn't look at."""
    out = [{"cap": v["cap"], "actual": v["actual"], "limit": v["limit"]} for v in violations(a, PolicyLimits.from_caps(caps))]
    for cap, limit in caps.items():
        if cap in CHECKS and cap not in ENGINE_CHECKS and a.get(CHECKS[cap][1]) is not None:
            actual = a[CHECKS[cap][1]]
            if actual > limit if cap.startswith("max_") else actual < limit:
                out.append({"cap": cap, "actual": actual, "limit": limit})
    return out


async def judge(app: str, label: str, domain: str, needs: tuple, figures, basics: tuple = (), look: tuple = ()) -> dict:
    """Checks figures against one policy area. `figures` may be a function of the limits, for a figure that depends on one."""
    m = AppManifest(app_code=app, app_name=label, cluster="Servicing", sf_intel_domain=domain, query_credit_domain=False, candidate_actions=["APPROVE"])
    policy = await bridge.get_bridge().evaluate(m, label, {} if callable(figures) else figures, "employee")
    caps = {k: v for k, v in policy["hard_caps"].items() if k in needs}
    a = figures(caps) if callable(figures) else figures
    issues = []
    for b in breaches(a, caps):
        what, _, unit = CHECKS[b["cap"]]
        src = next((p for p in policy["policies_against"] if p.get("hard_caps", {}).get(b["cap"]) == b["limit"]), {})
        issues.append({"what": what, "actual": b["actual"], "limit": b["limit"], "unit": unit, "circular": src.get("circular_id", ""), "rule": src.get("rule", ""), "fix": ""})
    gaps, hard = not_covered(policy, needs), [text for text, fig in basics if not a[fig]]
    return {"status": "blocked" if hard else "approval" if issues else "uncovered" if gaps else "pass", "issues": issues, "not_covered": gaps, "hard": hard,
            "look": [text for text, fig in look if not a[fig]], "caps": caps, "policy_source": "fallback" if policy.get("source") == "fallback" else "circulars"}


def two_signatures(c: dict, s: dict, action: dict, papers_outside: list[str]) -> bool:
    """Outside policy by the form or by the customer's documents, or not covered by a circular. Rejecting never needs a second person."""
    if action["kind"] == "reject":
        return False
    if papers_outside:
        return True
    res = c["result"]
    extra = [b for b in breaches(res["attrs"], res["caps"]) if b["cap"] not in ENGINE_CHECKS]  # a smaller loan is no cure we can be sure of
    return not action["allowed"] or bool(extra or not_covered(res["policy"], variant_of(s).needs))


async def eligibility(s: dict) -> dict:
    a, loan, v = attributes(s), loan_of(s), variant_of(s)
    m = get_app((v or next(iter(loan.variants.values()))).app)
    if not v:  # new or used is not known yet: only the rules shared by both apply so far
        m = m.model_copy(update={"sf_intel_domain": loan.domain})
    policy = await bridge.get_bridge().evaluate(m, loan.label, a, "employee")
    caps, issues, rules = policy["hard_caps"], [], policy["policies_against"]
    for b in breaches(a, caps):
        cap, (what, _, unit) = b["cap"], CHECKS[b["cap"]]
        src = next((p for p in rules if p.get("hard_caps", {}).get(cap) == b["limit"]), {})
        issue = {"what": what, "actual": round(b["actual"], 1), "limit": b["limit"], "unit": unit, "circular": src.get("circular_id", ""), "rule": src.get("rule", ""), "fix": ""}
        worth = {"max_ltv": (a.get("asset_value") or 0) * b["limit"] / 100, "max_turnover_pct": (a.get("yearly_sales") or 0) * b["limit"] / 100, "max_loan_lakh": b["limit"] * 100_000, "max_cost_pct": (s["fields"].get("work_cost") or {}).get("value", 0) * b["limit"] / 100}.get(cap)
        if cap == "max_ltv" and s["loan"] == "topup":
            worth = max(0, worth - (a.get("old_balance") or 0))
        if worth:
            issue["fix"] = f"A loan of {inr(worth // 1000 * 1000)} or less would pass this check."
        issues.append(issue)
    results = evaluate_criteria(m, a)["results"]
    hard = [r["label"] for r in results if r["status"] == "FAIL"]
    look = [r["label"] for r in results if r["status"] == "FLAG" and r["actual"] is not None]
    missing = [loan.label_of(k) for k in wanted(s) if k not in s["fields"]] + ([] if s["bureau"] else ["Credit score"])
    gaps = not_covered(policy, v.needs) if v else []
    status = "blocked" if hard else "approval" if issues else "uncovered" if gaps else "incomplete" if missing else "pass"
    return {"status": status, "issues": issues, "not_covered": gaps, "hard": hard, "look": look, "missing": missing, "ltv": a.get("ltv"), "foir": a.get("foir"), "turnover_pct": a.get("turnover_pct"), "subsidy": subsidy_note(s),
            "policy_source": "fallback" if policy.get("source") == "fallback" else "circulars",
            "why": ONTOLOGY.explain(policy, a, (s["fields"].get("vehicle") or {}).get("value"), v.product if v else next(iter(loan.variants.values())).product)}  # explains only; status above never reads it


async def policy_map() -> dict:
    apps = [get_app(v.app) for x in LOANS.values() for v in x.variants.values()]
    apps += [apps[0].model_copy(update={"sf_intel_domain": d}) for d in dict.fromkeys(("credit", *(k.domain for k in pr.CHECKS.values()), *(k.domain for k in KINDS.values()), *(k.domain for k in STEPS.values()), "builder_project", "after_payout", "dealer"))]
    found = await asyncio.gather(*(bridge.get_bridge().evaluate(m, "Loan", {}, "employee") for m in apps))
    return ONTOLOGY.map(found) | {"policy_source": "fallback" if any(p.get("source") == "fallback" for p in found) else "circulars"}


async def view(s: dict) -> dict:
    loan = loan_of(s)
    fields = [{"key": k, "label": loan.label_of(k), "kind": loan.spec(k)[1], "options": loan.options(k), **(s["fields"].get(k) or {"value": None, "state": "grey"})} for k in wanted(s)]
    question = ask(loan.key, s["asked"])
    return {"id": s["id"], "loan": loan.label, "language": s["language"], "mixes": [LANGS[k] for k in dict.fromkeys(s.get("heard") or [])], "status": s["status"], "case_id": s["case_id"], "bureau": s["bureau"], "fields": fields,
            "evidence": evidence().compare(s), "match": await evidence().match.match(s), "next": {"key": s["asked"], "text": question.get("en", ""), "say": question.get(s["language"], "")}, "eligibility": await eligibility(s)}


async def send(user: dict, s: dict) -> str:
    unsure = [loan_of(s).label_of(k) for k in wanted(s) if (s["fields"].get(k) or {}).get("state") != "green" or "heard" in s["fields"][k]]
    if unsure:
        raise Problem("Confirm these first: " + ", ".join(unsure) + ".")
    if not s["bureau"]:
        raise Problem("Add the credit score first.")
    a = attributes(s)
    c = sm.create_case(variant_of(s).app, "CHN001", a, a["applicant_name"], user_role="employee")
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


def desk():
    from saarathi import property_desk  # it builds on this file, so it is loaded when first needed
    return property_desk


def accounts():
    from saarathi import service_desk
    return service_desk


def evidence():
    from saarathi import evidence as e
    return e


def queue(c: dict, s: dict) -> str:
    """Which pile a file goes to at the CPC desk."""
    if stage(c) not in ("terms", "final"):
        return ""
    check = c["stage_meta"].get("check_file") or {}
    big = "Size of the file in lakh" in [i["what"] for i in (check.get("result") or {}).get("issues", [])]
    if big or check.get("state") == "first":
        return "Senior checker"
    plain = not c["stage_meta"].get("first_signature") and not check.get("reason") and not desk().conditions(c, s) and all(not (c["stage_meta"].get(f"check_{k.key}") or {}).get("second") for k in pr.needed(loan_of(s), s))
    return "Quick" if plain else "Normal"


def stage(c: dict) -> str:
    done = c["committed"]
    if not done:
        return "senior" if c["stage_meta"].get("first_signature") else "credit"
    d = done["downstream"]
    if d["downstream_status"] == "DISBURSED_AND_ACTIVE":
        return "released"
    if d["downstream_status"] != "PENDING_CPC_RELEASE":
        return "rejected"
    if c["stage_meta"].get("part_0_paid"):
        return "building"
    return "final" if c["stage_meta"].get("terms_heard") else "terms"


def cases() -> list[dict]:
    out = []
    for r in get_db().execute("SELECT case_id FROM saarathi_sessions WHERE case_id IS NOT NULL ORDER BY updated_at DESC LIMIT 200"):
        c, s = _case(r["case_id"])
        out.append({"case_id": c["case_id"], "name": c["applicant_name"], "loan": loan_of(s).label, "amount": c["base_attrs"].get("loan_amount"), "stage": stage(c), "at": c["created_at"],
                    "waiting_for": desk().waiting_for(c, s), "queue": queue(c, s), "account_waiting_for": accounts().waiting_for(c["case_id"]) if stage(c) == "released" else [], "officer": s["officer"], "check_roles": sorted({k.role for k in pr.needed(loan_of(s), s)}), "checks_left": bool(desk().left(c, s)) and not c["committed"]})
    return out


async def case_view(case_id: str) -> dict:
    c, s = _case(case_id)
    rl, session = (c["result"] or {}).get("rl") or {}, await view(s)
    actions = [{"name": a["name"], "label": a.get("label") or a["name"].replace("_", " ").capitalize(), "kind": a["kind"], "outside_policy": two_signatures(c, s, a, session["match"]["outside"])}
               for a in rl.get("actions", []) if a["kind"] != "escalate"]
    rec = rl.get("recommended") or {}
    out = {"case_id": case_id, "name": c["applicant_name"], "stage": stage(c), "version": c["version"], "session": session, "actions": actions,
           "suggested": None if rec.get("kind") == "escalate" else rec.get("name"), "suggest_senior": rec.get("kind") == "escalate",
           "similar": [{"action": p["action"].replace("_", " ").lower(), "similarity": p["similarity"], "outcome": p.get("outcome_summary", "")} | {"differences": [{"what": x["field"].replace("_", " ").capitalize(), "then": x["precedent"], "now": x.get("current")} for x in p.get("delta", []) if x.get("significant") and isinstance(x.get("precedent"), (int, float))][:3]} for p in ((c["result"] or {}).get("precedents") or [])[:3]],
           "first_signature": c["stage_meta"].get("first_signature"), "terms_heard": c["stage_meta"].get("terms_heard"), "papers": papers.check(c["stage_meta"].get("papers"), s) | {"shape": papers.shape(s)},
           "history": [{"at": e["ts"], "who": e["actor"], "what": e["event_type"].replace("_", " ").capitalize()} for e in ledger.entries(case_id, 60)]}
    out |= {"checks": desk().view(c, s), "checks_left": [k.label for k in desk().left(c, s)], "conditions": desk().conditions(c, s), "parts": desk().parts(c, s), "valued": s.get("valued"),
            "project": desk().pd().load(c["stage_meta"]["project"])["name"] if c["stage_meta"].get("project") else None, "project_problem": desk().project_problem(c), "can_link": desk().can_link(c, s),
            "evidence": out["session"]["evidence"], "match": out["session"]["match"], "visit_note": c["stage_meta"].get("visit_note"), "queue": queue(c, s), "reasons": REASONS, "asked": {"amount": values(s)["loan_amount"], "months": values(s)["tenure_months"]}}
    if c["committed"]:
        d = c["committed"]["downstream"]
        out |= {"sanction": d["sanction_letter_summary"], "checklist": checklist(c, s), "decided_by": c["committed"]["reviewer"], "reason": c["committed"]["reason_text"], "release_ref": d.get("disbursement_ref") and (c["stage_meta"].get("payout_ref") or d["disbursement_ref"])}
        if d["pre_disbursement_checklist"]:
            out["terms"] = terms(c, s)
            out["fee"] = c["stage_meta"].get("fee")
    from saarathi import explain
    given = c["committed"] and out["sanction"].get("sanctioned_amount")  # after approval, explain the loan that was approved
    a = attributes({**s, "fields": {**s["fields"], "loan_amount": {"value": out["sanction"]["sanctioned_amount"]}, "tenure_months": {"value": out["sanction"]["tenure_months"]}}}) if given else attributes(s)
    from saarathi import credit_note
    out |= {"story": explain.case(out, inr), "numbers": explain.numbers(a, (c["result"] or {}).get("caps") or {})}
    kept = c["stage_meta"].get("credit_note")
    return out | {"grade": kept["grade"] if kept else credit_note.grade(out)}  # explains only


OWN = "OWN_TERMS"


def _documents(s: dict) -> list[str]:
    return [p["sha"] for p in s.get("papers_read", [])] + [p["sha"] for p in s.get("papers_removed", [])]


def _own_terms(c: dict, s: dict, amount: int | None, months: int | None) -> dict:
    """The manager's own amount and period, checked against the same limits as the customer's request."""
    asked, loan = values(s), loan_of(s)
    if not amount or not months or not 1000 <= amount <= asked["loan_amount"]:
        raise Problem(f"Enter an amount up to {inr(asked['loan_amount'])}, which is what the customer asked for.", 422)
    try:
        clean("tenure_months", months, loan)
    except ValueError as e:
        raise Problem(str(e), 422) from None
    a = attributes({**s, "fields": {**s["fields"], "loan_amount": {"value": amount}, "tenure_months": {"value": months}}})
    return {"amount": amount, "months": months, "attrs": a, "breaks": [CHECKS[b["cap"]][0] for b in breaches(a, c["result"]["caps"])]}


REASONS = ["Strong security", "Repeat customer", "Income not fully shown", "Something wrong in the papers", "Risk is too high", "Policy exception"]


async def decide(user: dict, case_id: str, action: str, version: int, reason: str, amount: int | None = None, months: int | None = None, tags: list[str] | None = None) -> None:
    _, s = _case(case_id)
    terms = {"loan_amount": {"value": amount}, "tenure_months": {"value": months}} if action == OWN and amount and months else {}  # the documents are checked against the loan being signed
    papers_outside = (await evidence().match.match({**s, "fields": {**s["fields"], **terms}}))["outside"]
    seen = _documents(s)
    c, s = _case(case_id)
    if _documents(s) != seen:
        raise Problem("A document was added or removed while you were deciding. Reload and look again.")
    if c["committed"]:
        raise Problem("This case is already decided.")
    if user["id"] == s["officer"]:
        raise Problem("The person who sent a case can't approve it.", 403)
    rl = c["result"]["rl"]
    own = _own_terms(c, s, amount, months) if action == OWN else None
    engine_action = next(a["name"] for a in rl["actions"] if a["kind"] == "approve_modified") if own else action  # the engine knows it as a changed approval
    chosen = next((a for a in rl["actions"] if a["name"] == engine_action and a["kind"] != "escalate"), None)
    if not chosen:
        raise Problem("Choose one of the listed decisions.", 422)
    if version != c["version"]:
        raise Problem("This case changed while you were looking at it. Reload and check it again.")
    if chosen["kind"] != "reject" and desk().project_problem(c):
        raise Problem(desk().project_problem(c))
    waiting = desk().left(c, s)
    if waiting and chosen["kind"] != "reject":
        raise Problem("These checks must be cleared first: " + ", ".join(k.label.lower() if k.key != "rera" else k.label for k in waiting) + ".")
    first, reason = c["stage_meta"].get("first_signature"), " ".join(reason.split())[:400]
    outside = bool(own["breaks"] or papers_outside or not_covered(c["result"]["policy"], variant_of(s).needs)) if own else two_signatures(c, s, chosen, papers_outside)
    said = [t for t in tags or [] if t in REASONS]
    if said:
        reason = " ".join(filter(None, [", ".join(said) + ".", reason]))[:400]
    if not first and user["role"] != "credit":
        raise Problem("The credit manager decides first.", 403)
    if first and user["role"] != "senior":
        raise Problem("This case is waiting for the senior credit head.", 403)
    if (outside or chosen["kind"] == "reject") and not reason:
        raise Problem("Write a short reason first.", 422)
    if first and outside and (action != first["action"] or own and (amount, months) != (first.get("amount"), first.get("months"))):
        raise Problem("The senior head can agree with the credit manager's choice, or pick one that is inside policy.", 422)
    if outside and not first:
        sm.set_meta(case_id, {"first_signature": {"by": user["id"], "action": action, "reason": reason, "version": version, "documents": papers_outside} | ({"amount": amount, "months": months} if own else {})})
        ledger.append(case_id, "FIRST_SIGNATURE_OUTSIDE_POLICY", {"action": action, "reason": reason, "documents": papers_outside}, actor=user["id"])
        return
    engine_tags = ["POLICY_DEVIATION"] if outside else ["MANAGER_DECISION"]
    if own and not reason:
        raise Problem("Write a short reason first.", 422)
    if action == rl["recommended"]["name"] and not first and not said:
        sm.approve(case_id, version, user["id"])
        return
    m = get_app(c["app_code"])
    tokens = sm.decision_tokens(m, c["result"]["attrs"], {"name": engine_action, "kind": chosen["kind"]}, c["result"]["caps"], c["result"]["policy"], reason)
    form = sm.fill_form(m, c["result"]["attrs"], tokens)
    if own:
        form |= {"sanction_amount": amount, "tenure_months": months} | ({"sanctioned_ltv": own["attrs"]["ltv"]} if "sanctioned_ltv" in form and own["attrs"].get("ltv") is not None else {})
    sm.override(case_id, version, user["id"], engine_action, form, engine_tags if chosen["allowed"] else ["POLICY_DEVIATION"], reason)


# ---------------------------------------------------------------- after approval
async def work_out_fee(case_id: str) -> None:
    """The processing fee from the circulars, fixed when the loan is approved and taken off the first payment."""
    c, s = _case(case_id)
    if stage(c) not in ("terms", "final") or "fee" in c["stage_meta"]:
        return
    v = variant_of(s)
    got = await judge(v.app, loan_of(s).label, v.domain, ("max_processing_fee_pct",), {})
    pct, amount = got["caps"].get("max_processing_fee_pct"), c["committed"]["downstream"]["sanction_letter_summary"]["sanctioned_amount"]
    fee = None if pct is None else round(amount * pct / 100)
    sm.set_meta(case_id, {"fee": None if fee is None else {"pct": pct, "fee": fee, "tax": round(fee * 0.18), "net": round(amount - fee - round(fee * 0.18))}})


def letter(case_id: str) -> dict:
    """The sanction letter, ready to print."""
    c, s = _case(case_id)
    if stage(c) not in ("terms", "final", "building", "released"):
        raise Problem("There is no sanction letter, because this loan is not approved.", 404)
    d = c["committed"]["downstream"]
    x, v = d["sanction_letter_summary"], values(s)
    return {"case_id": case_id, "number": x["letter_no"], "reference": d["commit_ref_id"], "date": c["committed"]["committed_at"], "name": c["applicant_name"], "loan": loan_of(s).label, "asked": v["loan_amount"], "amount": x["sanctioned_amount"], "months": x["tenure_months"], "rate": x["rate_pct"],
            "emi": round(emi(x["sanctioned_amount"], x["rate_pct"], x["tenure_months"])), "fee": c["stage_meta"].get("fee"), "conditions": [y["label"] for y in desk().conditions(c, s)] + [i["label"] for i in checklist(c, s)], "stages": [{"name": p["name"], "amount": p["amount"], "work": p["work_needed"]} for p in desk().parts(c, s)],
            "sms": f"Dear {c['applicant_name']}, your {loan_of(s).label.lower()} of {inr(x['sanctioned_amount'])} for {x['tenure_months']} months is approved. Ref {d['commit_ref_id']}. Sundaram Finance"}


def checklist(c: dict, s: dict) -> list[dict]:
    """The engine keeps the ticks; the words come from the loan, because a home has no RC."""
    return [i | {"label": label} for i, label in zip(c["committed"]["downstream"]["pre_disbursement_checklist"], loan_of(s).checklist, strict=True)] if c["committed"]["downstream"]["pre_disbursement_checklist"] else []


def terms(c: dict, s: dict) -> dict:
    letter = c["committed"]["downstream"]["sanction_letter_summary"]
    amount, rate, months = letter["sanctioned_amount"], letter["rate_pct"], letter["tenure_months"]
    values = {"name": c["applicant_name"], "amount": inr(amount), "rate": rate, "months": months, "emi": inr(emi(amount, rate, months))}
    differs = amount != c["base_attrs"].get("loan_amount")
    fee = c["stage_meta"].get("fee")
    say = lambda k: FEE[k].format(fee=inr(fee["fee"] + fee["tax"]), net=inr(fee["net"])) if fee and fee["fee"] else ""
    return {k: TERMS[k].format(**values, conditions=(CHANGED[k] if differs else "") + say(k)) for k in LANGS} | {"language": s["language"]}


def terms_heard(user: dict, case_id: str, language: str = "") -> None:
    c, s = _case(case_id)
    if stage(c) != "terms":
        raise Problem("There are no terms waiting to be read for this case.")
    if user["id"] != s["officer"]:
        raise Problem("The field officer who met the customer confirms this.", 403)
    if language and language not in LANGS:
        raise Problem("Choose Tamil, Telugu, Hindi or English.", 422)
    if language and language != s["language"]:
        _language(user["id"], s, language, "officer")
        store.save(s)
    sm.set_meta(case_id, {"terms_heard": {"by": user["id"], "at": time.time(), "language": s["language"]}})
    ledger.append(case_id, "TERMS_READ_TO_CUSTOMER", {"language": s["language"]}, actor=user["id"])


def save_papers(user: dict, case_id: str, data: dict) -> dict:
    c, s = _case(case_id)
    if stage(c) not in ("terms", "final"):
        raise Problem("Papers are checked after approval and before the money is released.")
    data = papers.tidy(data, s)
    result = papers.check(data, s)
    sm.set_meta(case_id, {"papers": data})
    ledger.append(case_id, "PAPERS_CHECKED", {"passed": result["passed"], "problems": [p["what"] for p in result["checks"] if not p["ok"]]}, actor=user["id"])
    return result


def tick(user: dict, case_id: str, item: str, done: bool) -> None:
    c, _ = _case(case_id)
    if stage(c) not in ("terms", "final"):
        raise Problem("The checklist is closed, because money has already been released.")
    sm.toggle_check(case_id, item, done)
    ledger.append(case_id, "CHECKLIST", {"item": item, "done": done}, actor=user["id"])


async def pay(user: dict, case_id: str, part: int | None = None) -> None:
    """Releases the money. With a payment system connected, it is asked to pay only after every check has passed, and the release is recorded only after it has.
    The payment number never changes for one payment, so that asking twice can't pay twice."""
    from saarathi import company
    async with _paying.setdefault(case_id, asyncio.Lock()):
        due = release(user, case_id, part, dry=True)
        if part == 0:  # the fee and its tax come off the first stage
            fee = _case(case_id)[0]["stage_meta"].get("fee") or {}
            due -= (fee.get("fee") or 0) + (fee.get("tax") or 0)
        if "pay_out" not in company.ready():
            release(user, case_id, part)
            return
        _, s = _case(case_id)
        given = {"payment_id": f"{case_id}/{'full' if part is None else part}", "case_id": case_id, "customer_number": s.get("customer_number", ""), "applicant_name": values(s)["applicant_name"], "loan": s["loan"], "amount": due}
        ledger.append(case_id, "PAYMENT_ASKED", {"payment_id": given["payment_id"], "amount": due}, actor=user["id"])
        try:
            ref = str(await asyncio.to_thread(company.ask, "pay_out", given) or "")[:80]
        except company.BackendError as e:
            raise Problem(f"The money was not recorded as released. {e}. You can try again: the same payment is never made twice.", 502) from None
        if not ref:
            raise Problem("Your backend gave no payment reference, so the release was not recorded. Check there before you try again.", 502)
        sm.set_meta(case_id, {"payout_ref": ref})
        ledger.append(case_id, "PAYMENT_MADE", {"payment_id": given["payment_id"], "reference": ref}, actor=user["id"])
        release(user, case_id, part)


_paying: dict[str, asyncio.Lock] = {}


def release(user: dict, case_id: str, part: int | None = None, dry: bool = False) -> int:
    """Every check before money may go. `dry` only checks. Returns the amount."""
    c, s = _case(case_id)
    if stage(c) == "released":
        raise Problem("This loan has already been released.")
    if stage(c) not in ("final", "building"):
        raise Problem("The loan must be approved and the terms read to the customer first.")
    if user["id"] in (s["officer"], c["committed"]["reviewer"], (c["stage_meta"].get("first_signature") or {}).get("by")):
        raise Problem("Someone who sent or approved this loan can't also release it.", 403)
    if not papers.check(c["stage_meta"].get("papers"), s)["passed"]:
        raise Problem("The papers don't match yet, so the money can't be released.")
    left = [i["label"] for i in checklist(c, s) if not i["done"]]
    if left:
        raise Problem("Still to finish: " + ", ".join(left) + ".")
    unmet = [x["label"] for x in desk().conditions(c, s) if not x["done"]]
    if unmet:
        raise Problem("These conditions are not met yet: " + "; ".join(unmet) + ".")
    if desk().project_problem(c):
        raise Problem(desk().project_problem(c))
    unchecked = desk().before_release(c, s)
    if unchecked:
        raise Problem("Before the money is released, these must be cleared: " + ", ".join(k.label.lower() if k.key != "mortgage" else k.label for k in unchecked) + ".")
    plan = desk().parts(c, s)
    if plan:
        due = next(p for p in plan if not p["paid"])
        if part != due["part"]:
            raise Problem("That stage is not the next one to pay. Reload and look again.")
        if not due["ready"]:
            raise Problem(f"The technical officer must certify that {due['work_needed']}% of the work is done before this payment.")
        if user["id"] == due["work"]["by"]:
            raise Problem("The person who certified the work can't also release the money.", 403)
        if dry:
            return due["amount"]
        sm.set_meta(case_id, {f"part_{part}_paid": {"at": time.time(), "by": user["id"], "amount": due["amount"]}})
        ledger.append(case_id, "STAGE_PAYMENT_RELEASED", {"stage": due["name"], "amount": due["amount"]}, actor=user["id"])
        if part < len(plan) - 1:
            return due["amount"]
    fee = c["stage_meta"].get("fee") or {}
    amount = round(fee.get("net") or c["committed"]["downstream"]["sanction_letter_summary"]["sanctioned_amount"])
    if not dry:
        sm.complete_downstream(case_id, actor=user["id"])
    return amount


# ---------------------------------------------------------------- the plug-in
def plugin_rows(s: dict) -> list[dict]:
    """What Saarathi knows about one customer, for typing into another system. A value nobody has confirmed yet is marked, and is not typed."""
    v, a, loan = values(s), attributes(s), loan_of(s)
    rows = [("Loan", "loan", loan.label)] + [(loan.label_of(k), k, v.get(k)) for k in wanted(s)] + [("Credit score", "credit_score", (s["bureau"] or {}).get("score")), ("Loan to value %", "ltv", a.get("ltv")), ("Case number", "case_id", s["case_id"])]
    sure = lambda k: (s["fields"].get(k) or {"state": "green"})["state"] == "green" and "heard" not in (s["fields"].get(k) or {})
    return [{"label": label, "key": k, "value": "" if value is None else str(value), "sure": sure(k)} for label, k, value in rows]


def unsent(user: dict) -> list[dict]:
    """This officer's forms that are not finished, newest first. Only those where something is known about the customer."""
    out = []
    for r in get_db().execute("SELECT id FROM saarathi_sessions WHERE officer=? AND case_id IS NULL ORDER BY updated_at DESC LIMIT 30", (user["id"],)):
        s = store.load(r["id"])
        if s["status"] != "new" and values(s).get("applicant_name"):
            out.append({"id": s["id"], "name": values(s)["applicant_name"], "about": f"{loan_of(s).label}, not sent yet", "with": []})
    return out[:10]


def from_page(user: dict, s: dict, given: dict) -> list[str]:
    """Details the officer already typed into the other system. They fill empty lines only, and wait to be confirmed."""
    if s["status"] == "new":
        raise Problem("Ask the customer for consent first.")
    loan, filled = loan_of(s), []
    for k in wanted(s):
        if k in given and k not in s["fields"]:
            try:
                value = clean(k, str(given[k])[:80], loan)
            except ValueError:
                continue
            s["fields"][k] = {"value": value, "state": "amber", "source": "page"}
            filled.append(loan.label_of(k))
    _move_on(s)
    store.save(s)
    ledger.append(s["id"], "TAKEN_FROM_OTHER_SYSTEM", {"fields": filled}, actor=user["id"])
    return filled
