"""The Decision Command tools beyond its 32 apps: papers, visit notes, own terms, letters and fees, overview, records, and requests set up on screen."""
import io

import pytest


from saarathi import service as sv
from saarathi.languages import FEE, LANGS
from tests.saarathi.test_flow import as_, clear, form, web  # noqa: F401
from tests.saarathi.test_servicing import later, paid_out


def ready(web, loan="car", **change):
    """A case waiting for the credit manager, with every check cleared."""
    u, _ = form(web, loan, **change)
    cid = web.post(u + "/send").json()["case_id"]
    clear(web, cid)
    return cid


def start(web, loan="home"):
    as_(web, "anitha")
    s = web.post("/api/sessions", json={"language": "en", "loan": loan}).json()
    u = f"/api/sessions/{s['id']}"
    assert web.post(u + "/paper", files={"paper": ("a.csv", b"key,value\nmonthly_income,90000")}).status_code == 409  # no consent yet
    web.post(u + "/consent", data={"agreed": "true", "method": "practice"})
    return u


def xlsx():
    import openpyxl
    b = openpyxl.Workbook()
    for row in (["key", "value"], ["monthly_income", 90000], ["existing_emi", 5000]):
        b.active.append(row)
    f = io.BytesIO()
    b.save(f)
    return f.getvalue()


def word():
    import docx
    d = docx.Document()
    d.add_paragraph("Monthly income: 90000")
    f = io.BytesIO()
    d.save(f)
    return f.getvalue()


# ---------------------------------------------------------------- the customer's papers
@pytest.mark.parametrize("name,data", [("a.csv", b"key,value\nmonthly_income,90000\navg_monthly_balance,30000"), ("a.json", b'{"monthly_income": 90000}'), ("a.txt", b"Monthly income: Rs 90,000\n"), ("a.xlsx", xlsx()), ("a.docx", word())])
def test_papers_fill_empty_boxes_for_the_officer_to_check(web, name, data):  # noqa: F811
    u = start(web)
    r = web.post(u + "/paper", files={"paper": (name, data)})
    assert r.status_code == 200, r.text
    f = next(f for f in r.json()["session"]["fields"] if f["key"] == "monthly_income")
    assert f["value"] == 90000 and f["state"] == "amber" and f["source"] == "paper"  # still has to be confirmed


def test_papers_never_change_a_confirmed_value(web):  # noqa: F811
    u, s = form(web, "car")
    income = next(f["value"] for f in s["fields"] if f["key"] == "monthly_income")
    s = web.post(u + "/practice-paper?good=false").json()["session"]
    assert next(f["value"] for f in s["fields"] if f["key"] == "monthly_income") == income
    row = next(r for r in s["evidence"]["rows"] if r["what"] == "Monthly income")
    assert not row["ok"] and any(f["what"] == "Failed EMIs in six months" and not f["ok"] for f in s["evidence"]["facts"])
    cid = web.post(u + "/send").json()["case_id"]
    assert as_(web, "karthik").get(f"/api/cases/{cid}").json()["evidence"]["rows"]  # the manager sees it too


def test_only_known_figures_are_kept(web):  # noqa: F811
    from config.db import get_db
    u = start(web)
    web.post(u + "/paper", files={"paper": ("a.txt", b"PAN: ABCPE1234F\nAadhaar: 1234 5678 9012\nMonthly income: 90000\n")})
    body = get_db().execute("SELECT body FROM saarathi_sessions WHERE id=?", (u.split("/")[-1],)).fetchone()["body"]
    assert "ABCPE1234F" not in body and "9012" not in body and "90000" in body


@pytest.mark.parametrize("name,data,code", [("a.exe", b"x", 415), ("a.csv", b"nothing,here", 422), ("a.xlsx", b"broken", 422), ("a.json", b"{bad", 422)])
def test_bad_files_are_refused(web, name, data, code):  # noqa: F811
    assert web.post(start(web) + "/paper", files={"paper": (name, data)}).status_code == code


# ---------------------------------------------------------------- the visit note
def test_visit_note_points_out_differences_and_changes_nothing(web):  # noqa: F811
    cid = ready(web)
    before = as_(web, "karthik").get(f"/api/cases/{cid}").json()
    note = web.get(f"/api/cases/{cid}/practice-note").json()["note"]
    c = web.post(f"/api/cases/{cid}/note", json={"note": note}).json()
    n = c["visit_note"]
    assert any(r["what"] == "Credit score" and not r["ok"] for r in n["rows"]) and any("bounce" in f["text"].lower() for f in n["flags"]) and any(f["good"] for f in n["flags"])
    assert c["session"]["eligibility"] == before["session"]["eligibility"] and c["version"] == before["version"]
    assert web.post(f"/api/cases/{cid}/note", json={"note": "short"}).status_code == 422
    assert as_(web, "suresh").post(f"/api/cases/{cid}/note", json={"note": note}).status_code == 403


# ---------------------------------------------------------------- the manager's own terms
def own(web, cid, user="karthik", want=200, **kw):
    c = as_(web, user).get(f"/api/cases/{cid}").json()
    r = web.post(f"/api/cases/{cid}/decide", json={"action": "OWN_TERMS", "version": c["version"], "reason": "Safer for the family"} | kw)
    assert r.status_code == want, r.text
    return r.json()


def test_own_terms_inside_policy(web):  # noqa: F811
    cid = ready(web)
    c = own(web, cid, amount=700_000, months=48, tags=["Income not fully shown"])
    assert c["stage"] == "terms" and c["sanction"]["sanctioned_amount"] == 700_000 and c["sanction"]["tenure_months"] == 48
    assert "different" in c["terms"]["en"] and "Income not fully shown" in c["reason"]


def test_own_terms_outside_policy_need_two_and_must_match(web):  # noqa: F811
    cid = ready(web)
    c = own(web, cid, amount=900_000, months=96)  # a new car loan may run 84 months
    assert c["stage"] == "senior" and "sanction" not in c
    own(web, cid, "meera", 422, amount=900_000, months=90)  # not what was signed
    c = own(web, cid, "meera", amount=900_000, months=96)
    assert c["stage"] == "terms" and c["sanction"]["tenure_months"] == 96


@pytest.mark.parametrize("terms", [{"amount": 900_001, "months": 60}, {"amount": 0, "months": 60}, {"amount": 500_000}, {"amount": 500_000, "months": 1}, {"amount": 500_000, "months": 60, "reason": ""}])
def test_wrong_own_terms(web, terms):  # noqa: F811
    own(web, ready(web), want=422, **terms)


# ---------------------------------------------------------------- the letter and the fee
def test_fee_is_told_and_taken_off(web):  # noqa: F811
    assert set(FEE) == set(LANGS)
    cid = ready(web, "home")
    c = as_(web, "karthik").get(f"/api/cases/{cid}").json()
    c = web.post(f"/api/cases/{cid}/decide", json={"action": "APPROVE_AS_APPLIED", "version": c["version"]}).json()
    assert c["fee"] == {"pct": 0.5, "fee": 22500, "tax": 4050, "net": 4_500_000 - 26_550} and "₹26,550" in c["terms"]["en"] and "₹44,73,450" in c["terms"]["en"]
    L = web.get(f"/api/cases/{cid}/letter").json()
    assert L["amount"] == 4_500_000 and L["fee"]["net"] == 4_473_450 and L["number"] and L["conditions"] and "approved" in L["sms"]
    assert as_(web, "divya").get(f"/api/cases/{cid}/letter").status_code == 403


def test_no_letter_before_approval(web):  # noqa: F811
    assert as_(web, "karthik").get(f"/api/cases/{ready(web)}/letter").status_code == 404


def test_queues(web):  # noqa: F811
    from tests.saarathi.test_property import approved
    cid = ready(web)
    approved(web, cid)
    row = lambda: next(x for x in as_(web, "suresh").get("/api/cases").json() if x["case_id"] == cid)
    assert row()["queue"] == "Quick"
    big = ready(web, "home", asset_value=11_000_000, loan_amount=7_600_000, monthly_income=300_000)
    approved(web, big)
    u = f"/api/cases/{big}/checks/file"
    k = next(k for k in web.post(u, json=web.get(u + "/practice").json()).json()["checks"] if k["key"] == "file")
    assert [i["circular"] for i in k["result"]["issues"]] == ["PRACTICE/FA/2026/04"]
    assert web.get(f"/api/cases/{big}").json()["queue"] == "Senior checker"


# ---------------------------------------------------------------- overview and records
def test_overview(web):  # noqa: F811
    cid = ready(web)
    d = as_(web, "karthik").get("/api/overview").json()
    assert cid in [c["case_id"] for c in d["cases"]] and [c["urgency"] for c in d["cases"]] == sorted((c["urgency"] for c in d["cases"]), reverse=True)
    before = d["released"]
    done = paid_out(web, "car")
    d = as_(web, "meera").get("/api/overview").json()
    assert d["released"] == before + 900_000 and done not in [c["case_id"] for c in d["cases"]]
    assert as_(web, "anitha").get("/api/overview").status_code == 403


def test_history_can_be_searched_and_is_checked(web):  # noqa: F811
    cid = ready(web)
    d = as_(web, "lakshmi").get(f"/api/records/history?q={cid}").json()
    assert d["check"]["valid"] and d["rows"] and all(r["case"] == cid for r in d["rows"])
    assert "KYC cleared" in [r["what"] for r in d["rows"]]
    assert as_(web, "anitha").get("/api/records/history").status_code == 403


def test_results_go_back_to_the_suggestions(web):  # noqa: F811
    cid = paid_out(web, "car")
    before = as_(web, "karthik").get("/api/records/learning").json()
    later(web, cid, 2)
    assert as_(web, "karthik").get("/api/records/learning").json()["results"] == before["results"]
    later(web, cid, 1)
    later(web, cid, 1)
    assert as_(web, "karthik").get("/api/records/learning").json()["results"] == before["results"] + 1  # once, after three months


def test_what_if_changes_nothing(web):  # noqa: F811
    as_(web, "karthik")
    try_ = lambda v: web.post("/api/records/what-if", json={"app": "CAR_NEW", "limit": "max_ltv", "value": v}).json()
    low, high = try_(50), try_(120)
    assert low["now"] == 90 and low["practice"]["then"] < low["practice"]["now"] <= high["practice"]["then"] == high["practice"]["all"]
    assert try_(90)["now"] == 90
    assert web.post("/api/records/what-if", json={"app": "CAR_NEW", "limit": "max_cost_pct", "value": 5}).status_code == 422


def test_system_page(web):  # noqa: F811
    rows = as_(web, "lakshmi").get("/api/records/system").json()
    assert {r["what"] for r in rows} >= {"Policy service", "AI model, for speech and policy answers", "History"} and all(r["ok"] for r in rows if r["what"] in ("Policy service", "History"))


# ---------------------------------------------------------------- requests set up on screen
SOLAR = {"name": "Solar panel loan", "fills": "officer", "decides": "credit", "fields": [{"label": "Cost", "kind": "money0"}, {"label": "Credit score", "kind": "count"}, {"label": "Owns the roof", "kind": "yesno"}],
         "rules": [{"field": "Credit score", "op": ">=", "value": "700", "circular": "PRACTICE/CR/2026/01"}, {"field": "Owns the roof", "op": "==", "value": "Yes", "circular": "PRACTICE/HL/2026/08", "must": True}]}


def make(web, on=True, **change):
    import uuid
    r = as_(web, "lakshmi").post("/api/setups", json=SOLAR | {"name": f"Solar {uuid.uuid4().hex[:6]}"} | change)
    assert r.status_code == 201, r.text
    code = r.json()["code"]
    if on:
        assert as_(web, "meera").post(f"/api/setups/{code}/switch", json={"on": True}).status_code == 200
    return code


def send(web, code, user="anitha", **change):
    return as_(web, user).post("/api/requests", json={"code": code, "about": "Ramesh Naidu", "data": {"cost": 200000, "credit_score": 740, "owns_the_roof": "Yes"} | change})


def say(web, p, code, user, action, reason=""):
    return as_(web, user).post(f"/api/requests/{p['id']}/items/{code}/decide", json={"action": action, "rev": p["rev"], "reason": reason})


def test_new_kind_of_request_from_start_to_finish(web):  # noqa: F811
    code = make(web)
    assert code in [s["code"] for s in as_(web, "anitha").get("/api/setups").json()["setups"]]
    p = send(web, code).json()
    assert p["items"][code]["result"]["status"] == "pass" and p["turn"] == "credit"
    assert say(web, p, code, "anitha", "APPROVE").status_code == 403
    p = say(web, p, code, "karthik", "APPROVE").json()
    assert p["state"] == "approved" and p["turn"] is None


def test_its_rules_are_kept(web):  # noqa: F811
    code = make(web)
    p = send(web, code, credit_score=650).json()
    assert [i["circular"] for i in p["items"][code]["result"]["issues"]] == ["PRACTICE/CR/2026/01"]
    p = say(web, p, code, "karthik", "APPROVE", "Old customer").json()
    assert p["turn"] == "senior" and say(web, p, code, "meera", "AGREE").json()["state"] == "approved"
    p = send(web, code, owns_the_roof="No").json()
    assert say(web, p, code, "karthik", "APPROVE", "Please").status_code == 409


def test_a_rule_without_a_circular_is_never_a_pass(web):  # noqa: F811
    for rules in ([], [{"field": "Credit score", "op": ">=", "value": "600", "circular": ""}]):
        code = make(web, rules=rules)
        p = send(web, code).json()
        assert p["items"][code]["result"]["status"] == "uncovered"
        assert say(web, p, code, "karthik", "APPROVE", "Looks fine").json()["turn"] == "senior"


def test_two_people_to_start_using_it(web):  # noqa: F811
    code = make(web, on=False)
    assert send(web, code).status_code == 409
    assert as_(web, "lakshmi").post(f"/api/setups/{code}/switch", json={"on": True}).status_code == 403
    assert as_(web, "karthik").post("/api/setups", json=SOLAR).status_code == 403
    assert as_(web, "meera").post(f"/api/setups/{code}/test", json={"cost": 1, "credit_score": 650, "owns_the_roof": "Yes"}).json()["status"] == "approval"


def test_a_request_keeps_the_rules_it_started_with(web):  # noqa: F811
    code = make(web)
    p = send(web, code).json()
    assert as_(web, "lakshmi").post(f"/api/setups/{code}/switch", json={"on": False}).status_code == 200
    assert send(web, code).status_code == 409 and say(web, p, code, "karthik", "APPROVE").status_code == 200


@pytest.mark.parametrize("change", [{"name": "ab"}, {"fills": "karthik"}, {"decides": "officer"}, {"fills": "legal", "decides": "legal"}, {"fields": []}, {"fields": [{"label": "A", "kind": "rocket"}], "rules": []}, {"fields": [{"label": "A", "kind": "choice", "options": "one"}], "rules": []},
                                    {"fields": [{"label": "A", "kind": "text"}, {"label": "a", "kind": "text"}], "rules": []}, {"rules": [{"field": "Nothing", "op": ">=", "value": "1"}]}, {"rules": [{"field": "Cost", "op": ">=", "value": "lots"}]},
                                    {"rules": [{"field": "Owns the roof", "op": ">=", "value": "Yes"}]}, {"rules": [{"field": "Cost", "op": "<=", "value": "5", "circular": "MADE/UP/1"}]}])
def test_wrong_setups_are_refused(web, change):  # noqa: F811
    assert as_(web, "lakshmi").post("/api/setups", json=SOLAR | {"name": "Another one"} | change).status_code == 422


def test_requests_are_only_seen_by_the_people_on_them(web):  # noqa: F811
    code = make(web)
    p = send(web, code).json()
    assert as_(web, "divya").get(f"/api/requests/{p['id']}").status_code == 403 and p["id"] not in [x["id"] for x in web.get("/api/requests").json()]
    assert send(web, code, user="kavya").status_code == 403
    web.cookies.clear()
    assert web.get("/api/requests").status_code == 401


def test_own_terms_use_the_accepted_valuation(web):  # noqa: F811
    from saarathi import store
    cid = ready(web, "home")
    c, s = sv._case(cid)
    s["valued"] = 4_500_000  # the valuer came in lower than the customer said
    store.save(s)
    assert "Loan to value" in sv._own_terms(c, s, 4_000_000, 240)["breaks"] and not sv._own_terms(c, s, 3_000_000, 240)["breaks"]


def test_every_loan_can_have_own_terms():
    from saarathi.loans import LOANS
    from registry.app_manifest_engine import get_app
    for x in LOANS.values():
        for v in x.variants.values():
            assert "approve_modified" in [a.kind for a in get_app(v.app).candidate_actions], v.app


def test_overview_never_calls_a_loan_inside_policy_by_mistake(web, monkeypatch):  # noqa: F811
    from saarathi import overview
    from saarathi import service as sv
    good, big = ready(web), ready(web, loan_amount=1_190_000)
    seen = lambda: {c["case_id"]: c["policy"] for c in as_(web, "karthik").get("/api/overview").json()["cases"]}
    assert seen()[good] == "within" and seen()[big] == "outside"
    v = web.get(f"/api/cases/{big}").json()["version"]
    body = {"action": "APPROVE_AS_APPLIED", "version": v, "reason": "Long record"}
    web.post(f"/api/cases/{big}/decide", json=body)
    as_(web, "meera").post(f"/api/cases/{big}/decide", json=body)
    assert seen()[big] == "outside"  # approved by two people, and still outside
    monkeypatch.setattr(sv, "not_covered", lambda policy, needs: ["Credit score"])
    assert seen()[good] == "uncovered" and overview
