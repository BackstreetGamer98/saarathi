import json

import pytest
from fastapi.testclient import TestClient

import engine.policy_bridge as bridge
from saarathi import app as kapp
from saarathi.english import INDIC
from saarathi.languages import EXAMPLE, SAMPLES, sample
from saarathi.loans import LOANS


@pytest.fixture(scope="module")
def web():
    before = bridge._bridge
    with TestClient(kapp.app) as c:
        yield c
    bridge._bridge = before


def as_(web, user):
    web.cookies.clear()
    assert web.post("/api/login", json={"user": user}).status_code == 200
    return web


def talk(web, lang="te", loan=1400000):
    as_(web, "anitha")
    s = web.post("/api/sessions", json={"language": lang}).json()
    u = f"/api/sessions/{s['id']}"
    assert web.post(u + "/said", json={"text": "hello"}).status_code == 409  # no consent yet
    assert web.post(u + "/consent", data={"agreed": "true", "method": "practice"}).status_code == 200
    for line in SAMPLES[lang]:
        s = web.post(u + "/said", json={"text": line}).json()["session"]
    assert all(f["state"] == "amber" for f in s["fields"])
    seen = json.dumps({k: v for k, v in s.items() if k != "next"} | {"q": s["next"]["text"]}, ensure_ascii=False)
    assert not INDIC.search(seen)  # the screen is English only
    assert web.post(u + "/send").status_code == 409  # nothing confirmed yet
    for f in s["fields"]:
        s = web.post(u + "/field", json={"key": f["key"], "value": loan if f["key"] == "loan_amount" else f["value"]}).json()
    s = web.post(u + "/bureau", json={"score": 742}).json()
    return u, s


def sent(web, **kw):
    u, s = talk(web, **kw)
    r = web.post(u + "/send")
    assert r.status_code == 200, r.text
    clear(web, r.json()["case_id"])
    return as_(web, "anitha") and r.json()["case_id"], s


@pytest.mark.parametrize("lang", ["ta", "te", "hi", "en"])
def test_live_meter_flags_then_passes(web, lang):
    u, s = talk(web, lang)
    e = s["eligibility"]
    assert e["status"] == "approval" and e["issues"][0]["circular"] == "PRACTICE/CV/2026/01" and "₹13,87,000" in e["issues"][0]["fix"]
    e = web.post(u + "/field", json={"key": "loan_amount", "value": 1350000}).json()["eligibility"]
    assert e["status"] == "pass", e


def test_whole_loan(web):
    cid, _ = sent(web, loan=1350000)
    c = as_(web, "karthik").get(f"/api/cases/{cid}").json()
    assert c["stage"] == "credit"
    r = web.post(f"/api/cases/{cid}/decide", json={"action": "APPROVE_AS_APPLIED", "version": c["version"]})
    assert r.status_code == 200, r.text
    assert r.json()["stage"] == "terms" and r.json()["sanction"]["sanctioned_amount"] == 1350000
    assert "₹13,50,000" in r.json()["terms"]["te"]
    assert as_(web, "suresh").post(f"/api/cases/{cid}/release").status_code == 409
    assert as_(web, "anitha").post(f"/api/cases/{cid}/heard").json()["stage"] == "final"
    as_(web, "suresh")
    bad = web.post(f"/api/cases/{cid}/practice-papers?matching=false").json()
    assert web.post(f"/api/cases/{cid}/papers", json=bad).json()["papers"]["passed"] is False
    assert "papers" in web.post(f"/api/cases/{cid}/release").json()["detail"]
    good = web.post(f"/api/cases/{cid}/practice-papers?matching=true").json()
    c = web.post(f"/api/cases/{cid}/papers", json=good).json()
    assert c["papers"]["passed"] is True
    assert "Still to finish" in web.post(f"/api/cases/{cid}/release").json()["detail"]
    for i in c["checklist"]:
        web.post(f"/api/cases/{cid}/tick", json={"item": i["id"], "done": True})
    assert "file check" in web.post(f"/api/cases/{cid}/release").json()["detail"]
    clear(web, cid, before=False)
    assert as_(web, "suresh").post(f"/api/cases/{cid}/release").json()["stage"] == "released"
    assert web.post(f"/api/cases/{cid}/release").status_code == 409
    assert web.get("/api/audit").json()["valid"] is True


def test_outside_policy_needs_two_people(web):
    cid, _ = sent(web)
    v = as_(web, "meera").get(f"/api/cases/{cid}").json()["version"]
    body = {"action": "APPROVE_AS_APPLIED", "version": v, "reason": "Long repayment record"}
    assert web.post(f"/api/cases/{cid}/decide", json=body).status_code == 403  # senior can't go first
    as_(web, "karthik")
    assert web.post(f"/api/cases/{cid}/decide", json={**body, "reason": ""}).status_code == 422
    assert web.post(f"/api/cases/{cid}/decide", json=body).json()["stage"] == "senior"
    assert web.post(f"/api/cases/{cid}/decide", json=body).status_code == 403  # same person can't sign twice
    c = as_(web, "meera").post(f"/api/cases/{cid}/decide", json=body).json()
    assert c["stage"] == "terms" and c["sanction"]["sanctioned_amount"] == 1400000


def test_reduced_amount_stays_inside_policy(web):
    cid, _ = sent(web)
    v = as_(web, "karthik").get(f"/api/cases/{cid}").json()["version"]
    c = web.post(f"/api/cases/{cid}/decide", json={"action": "APPROVE_REDUCED_LTV", "version": v, "reason": ""}).json()
    assert c["sanction"]["sanctioned_amount"] <= 1387500 and "different" in c["terms"]["en"]


def test_reject_and_stale_screen(web):
    cid, _ = sent(web)
    v = as_(web, "karthik").get(f"/api/cases/{cid}").json()["version"]
    assert web.post(f"/api/cases/{cid}/decide", json={"action": "REJECT", "version": v - 1, "reason": "x"}).status_code == 409
    c = web.post(f"/api/cases/{cid}/decide", json={"action": "REJECT", "version": v, "reason": "Income not shown"}).json()
    assert c["stage"] == "rejected"
    assert as_(web, "suresh").post(f"/api/cases/{cid}/release").status_code == 409


def test_roles_and_sign_in(web):
    cid, _ = sent(web)
    assert web.post(f"/api/cases/{cid}/decide", json={"action": "APPROVE_AS_APPLIED", "version": 1}).status_code == 403
    web.cookies.clear()
    assert web.get("/api/cases").status_code == 401
    web.cookies.set("saarathi", "karthik.forged")
    assert web.get("/api/cases").status_code == 401


def test_customer_says_no(web):
    as_(web, "anitha")
    s = web.post("/api/sessions", json={"language": "ta"}).json()
    u = f"/api/sessions/{s['id']}"
    r = web.post(u + "/consent", data={"agreed": "false", "method": "voice"}, files={"clip": ("a.webm", b"voice")})
    assert r.json()["status"] == "manual"
    from config.db import get_db
    assert get_db().execute("SELECT clip FROM saarathi_sessions WHERE id=?", (s["id"],)).fetchone()["clip"] is None
    assert web.post(u + "/said", json={"text": "14 lakhs loan"}).status_code == 409
    assert web.post(u + "/audio", files={"audio": ("a.webm", b"voice")}).status_code == 409
    assert web.post(u + "/field", json={"key": "loan_amount", "value": "14,00,000"}).status_code == 200


def test_clip_is_encrypted_and_transcript_goes(web):
    from config.db import get_db
    from saarathi import store
    as_(web, "anitha")
    s = web.post("/api/sessions", json={"language": "en"}).json()
    u = f"/api/sessions/{s['id']}"
    assert web.post(u + "/consent", data={"agreed": "true", "method": "voice"}).status_code == 422
    web.post(u + "/consent", data={"agreed": "true", "method": "voice"}, files={"clip": ("a.webm", b"yes you may")})
    raw = get_db().execute("SELECT clip FROM saarathi_sessions WHERE id=?", (s["id"],)).fetchone()["clip"]
    assert b"yes you may" not in raw and store.unseal(raw) == b"yes you may"
    web.post(u + "/said", json={"text": "I need a loan of 14 lakhs"})
    assert store.transcript(s["id"]) and b"14 lakhs" not in get_db().execute("SELECT transcript FROM saarathi_sessions WHERE id=?", (s["id"],)).fetchone()["transcript"]
    store.drop_transcript(s["id"])
    assert store.transcript(s["id"]) == []


def test_confirmed_value_is_not_overwritten(web):
    u, _ = talk(web, "en")
    s = web.post(u + "/said", json={"text": "actually I need a loan of 16 lakhs"}).json()["session"]
    f = next(x for x in s["fields"] if x["key"] == "loan_amount")
    assert f["value"] == 1400000 and f["heard"] == 1600000
    assert "Loan needed" in web.post(u + "/send").json()["detail"]


def test_policy_service_down_is_not_shown_as_a_pass(web, monkeypatch):
    import httpx
    import engine.policy_bridge as b

    def down(_):
        raise httpx.ConnectError("down")
    monkeypatch.setattr(b, "_bridge", b.PolicyBridge(transport=httpx.MockTransport(down)))
    _, s = talk(web, "en")
    assert s["eligibility"]["policy_source"] == "fallback"


def test_paper_reading():
    from saarathi.papers import read
    assert read("rc.txt", b"Registration No: TN 09 BX 4521\nChassis No: MAT448206M7P13579\nEngine No: B591803211M63847\n") == {
        "registration": "TN09BX4521", "chassis": "MAT448206M7P13579", "engine": "B591803211M63847"}
    for name, data in (("photo.jpg", b"x"), ("rc.pdf", b"not a pdf"), ("rc.txt", b"nothing here")):
        with pytest.raises(ValueError):
            read(name, data)


def test_plugin(web):
    cid, _ = sent(web)
    assert {r["key"]: r["value"] for r in web.get(f"/api/plugin/cases/{cid}").json()["rows"]}["loan_amount"] == "1400000"
    web.post("/api/plugin/map", json={"host": "old", "field": "loan_amount", "selector": "[name=LN_AMT]"})
    assert web.get("/api/plugin/map?host=old").json() == {"loan_amount": "[name=LN_AMT]"}


def test_reply_says_in_english_what_was_understood(web):
    as_(web, "anitha")
    s = web.post("/api/sessions", json={"language": "te"}).json()
    u = f"/api/sessions/{s['id']}"
    web.post(u + "/consent", data={"agreed": "true", "method": "practice"})
    r = web.post(u + "/said", json={"text": SAMPLES["te"][2]}).json()
    assert r["understood"] == ["Vehicle price: ₹18,50,000", "Loan needed: ₹14,00,000"]
    assert not INDIC.search(json.dumps(r["understood"], ensure_ascii=False))


def test_name_said_in_telugu_is_hidden_from_the_model(web, monkeypatch):
    from saarathi import brains
    sent = []

    class Spy(brains._ModelBrain):
        name = "claude"

        async def _ask(self, system, text):
            sent.append(text)
            return '{"fields": {}}'
    monkeypatch.setitem(kapp.state, "brain", Spy())
    as_(web, "anitha")
    s = web.post("/api/sessions", json={"language": "te"}).json()
    u = f"/api/sessions/{s['id']}"
    web.post(u + "/consent", data={"agreed": "true", "method": "practice"})
    web.post(u + "/field", json={"key": "applicant_name", "value": "Ramesh Naidu"})
    assert "skipped" in web.post(u + "/said", json={"text": "రమేష్ మాట్లాడుతున్నాను"}).json()["note"] and not sent  # only the English spelling is known
    web.post(u + "/said", json={"text": "నా పేరు రమేష్ నాయుడు"})
    assert sent and "రమేష్" not in sent[0] and "నాయుడు" not in sent[0]


# ---------------------------------------------------------------- every loan
def form(web, loan, lang="en", **change):
    """A finished form for one loan, the way an officer fills it."""
    as_(web, "anitha")
    s = web.post("/api/sessions", json={"language": lang, "loan": loan}).json()
    u = f"/api/sessions/{s['id']}"
    web.post(u + "/consent", data={"agreed": "true", "method": "practice"})
    for line in web.get(u + "/practice").json():
        s = web.post(u + "/said", json={"text": line}).json()["session"]
    for k, v in change.items():
        s = web.post(u + "/field", json={"key": k, "value": v}).json()
    for f in s["fields"]:
        assert f["value"] is not None, f
        r = web.post(u + "/field", json={"key": f["key"], "value": f["value"]})
        assert r.status_code == 200, r.text
    return u, web.post(u + "/bureau", json={"score": 780}).json()


ROLE = {"legal": "divya", "technical": "arjun", "officer": "anitha", "cpc": "suresh"}


def clear(web, cid, before=True, good=True):
    """Everyone clears the checks that are open for them."""
    for k in as_(web, "divya").get(f"/api/cases/{cid}").json()["checks"]:
        if k["before_approval"] != before or not k["open"]:
            continue
        as_(web, ROLE[k["role"]])
        u = f"/api/cases/{cid}/checks/{k['key']}"
        c = web.post(u, json=web.get(u + f"/practice?good={good}").json())
        assert c.status_code == 200, c.text
        now = next(x for x in c.json()["checks"] if x["key"] == k["key"])
        assert now["result"]["status"] == "pass" and now["result"]["policy_source"] == "circulars", now
        c = web.post(u + "/decide", json={"action": k["actions"][0]["name"], "rev": now["rev"]})
        assert c.status_code == 200 and next(x for x in c.json()["checks"] if x["key"] == k["key"])["state"] == "cleared", c.text


def identity(web, cid):
    u = f"/api/cases/{cid}/checks/kyc"
    as_(web, "anitha")
    k = next(x for x in web.post(u, json=web.get(u + "/practice").json()).json()["checks"] if x["key"] == "kyc")
    assert web.post(u + "/decide", json={"action": "APPROVE_AS_APPLIED", "rev": k["rev"]}).status_code == 200


def pay_in_stages(web, cid):
    """Certifies and releases each stage of building work, in order."""
    for p in web.get(f"/api/cases/{cid}").json()["parts"]:
        assert as_(web, "suresh").post(f"/api/cases/{cid}/release?part={p['part']}").status_code == 409  # not certified yet
        today = __import__("datetime").date.today().isoformat()
        assert as_(web, "arjun").post(f"/api/cases/{cid}/work", json={"part": p["part"], "done": p["work_needed"], "visited": today}).status_code == 200
        c = as_(web, "suresh").post(f"/api/cases/{cid}/release?part={p['part']}")
        assert c.status_code == 200, c.text
    return c


OTHER = {"cv": {"condition": "New", "loan_amount": 1350000}, "car": {"condition": "Used", "vehicle_year": 2023, "loan_amount": 800000}, "tractor": {"condition": "Used", "vehicle_year": 2022, "loan_amount": 550000},
         "ce": {"condition": "New"}, "lap": {"property_kind": "Shop"},
         "home": {"home_use": "Build a home", "work_cost": 4000000}}
EVERY = [(k, {} if k != "cv" else {"loan_amount": 1350000}) for k in LOANS] + list(OTHER.items())


@pytest.mark.parametrize("loan,change", EVERY)
def test_every_loan_from_talk_to_release(web, loan, change):
    u, s = form(web, loan, **change)
    e = s["eligibility"]
    assert e["status"] == "pass" and not e["not_covered"] and e["policy_source"] == "circulars", e
    assert not e["why"]["unsorted"] and e["why"]["apply"]
    seen = json.dumps({k: v for k, v in s.items() if k != "next"}, ensure_ascii=False)
    assert not INDIC.search(seen)
    cid = web.post(u + "/send").json()["case_id"]
    clear(web, cid)
    c = as_(web, "karthik").get(f"/api/cases/{cid}").json()
    assert not next(a for a in c["actions"] if a["name"] == "APPROVE_AS_APPLIED")["outside_policy"]
    c = web.post(f"/api/cases/{cid}/decide", json={"action": "APPROVE_AS_APPLIED", "version": c["version"]}).json()
    want = next(f["value"] for f in s["fields"] if f["key"] == "loan_amount")
    assert c["stage"] == "terms" and c["sanction"]["sanctioned_amount"] == want and len(c["checklist"]) == 4
    as_(web, "anitha").post(f"/api/cases/{cid}/heard")
    as_(web, "suresh")
    bad = web.post(f"/api/cases/{cid}/practice-papers?matching=false").json()
    p = web.post(f"/api/cases/{cid}/papers", json=bad).json()["papers"]
    assert not p["passed"] and sum(not x["ok"] for x in p["checks"]) == 1
    p = web.post(f"/api/cases/{cid}/papers", json=web.post(f"/api/cases/{cid}/practice-papers").json()).json()["papers"]
    assert p["passed"], p
    for i in c["checklist"]:
        web.post(f"/api/cases/{cid}/tick", json={"item": i["id"], "done": True})
    said = web.post(f"/api/cases/{cid}/release").json()["detail"]
    assert "file check" in said and ("Mortgage" in said) == (LOANS[loan].group == "Sundaram Home Finance" and loan != "takeover")
    clear(web, cid, before=False)
    r = pay_in_stages(web, cid) if c["parts"] else as_(web, "suresh").post(f"/api/cases/{cid}/release")
    assert r.json()["stage"] == "released", r.text
    if loan == "takeover":  # the present lender gives up the deeds only once it is paid
        clear(web, cid, before=False)
    assert not any(x["waiting_for"] for x in web.get("/api/cases").json() if x["case_id"] == cid)


@pytest.mark.parametrize("loan,change,what,circular", [
    ("car", {"loan_amount": 1190000}, "Loan to value", "PRACTICE/CAR/2026/07"),
    ("car", {"condition": "Used", "vehicle_year": 2023}, None, None),
    ("car", {"condition": "Used", "vehicle_year": 2015, "loan_amount": 800000}, "Age of the vehicle or machine when the loan ends", "PRACTICE/CAR/2026/06"),
    ("home", {"asset_value": 11000000, "loan_amount": 8500000, "monthly_income": 300000}, "Loan to value", "PRACTICE/HL/2026/10"),
    ("home", {"asset_value": 3000000, "loan_amount": 2600000}, None, None),  # 87% is fine up to 30 lakh
    ("home", {"loan_amount": 5000000}, "Loan to value", "PRACTICE/HL/2026/09"),
    ("home", {"joint_income": 0, "monthly_income": 95000}, "Share of income going to EMIs", "PRACTICE/HL/2026/03"),
    ("improve", {"loan_amount": 900000}, "Loan against the cost of the work", "PRACTICE/HI/2026/05"),
    ("extend", {"loan_amount": 1800000}, "Loan against the cost of the work", "PRACTICE/HE/2026/05"),
    ("topup", {"months_paid": 8}, "Months repaid so far", "PRACTICE/TU/2026/05"),
    ("topup", {"old_balance": 4500000}, "Loan to value", "PRACTICE/TU/2026/01"),  # the loan already there counts
    ("takeover", {"months_paid": 6}, "Months repaid so far", "PRACTICE/BT/2026/05"),
    ("plot", {"loan_amount": 2200000}, "Loan to value", "PRACTICE/PLOT/2026/01"),
    ("home", {"age_years": 50}, "Customer's age when the loan ends", "PRACTICE/HL/2026/02"),
    ("affordable", {"loan_amount": 2600000, "asset_value": 4000000, "monthly_income": 90000}, "Loan amount", "PRACTICE/AH/2026/02"),
    ("lap", {"property_kind": "Shop", "loan_amount": 4400000}, "Loan to value", "PRACTICE/LAP/2026/06"),
    ("lap", {"loan_amount": 4400000}, None, None),  # 55% is fine for a house, not for a shop
    ("wc", {"yearly_sales": 8000000}, "Loan against yearly sales", "PRACTICE/WC/2026/01"),
    ("business", {"experience_years": 1}, "Years in business", "PRACTICE/SBL/2026/05"),
])
def test_each_loan_has_its_own_limits(web, loan, change, what, circular):
    u, s = form(web, loan, **change)
    issues = s["eligibility"]["issues"]
    if not what:
        assert s["eligibility"]["status"] == "pass", s["eligibility"]
        return
    assert [(i["what"], i["circular"]) for i in issues] == [(what, circular)] and s["eligibility"]["status"] == "approval"
    cid = web.post(u + "/send").json()["case_id"]
    clear(web, cid)
    c = as_(web, "karthik").get(f"/api/cases/{cid}").json()
    assert next(a for a in c["actions"] if a["name"] == "APPROVE_AS_APPLIED")["outside_policy"]
    c = web.post(f"/api/cases/{cid}/decide", json={"action": "APPROVE_AS_APPLIED", "version": c["version"], "reason": "Strong record"}).json()
    assert c["stage"] == "senior"  # two people, whichever limit it breaks


def test_new_vehicle_is_not_asked_its_year_and_unknown_loans_are_refused(web):
    _, s = form(web, "car")
    assert "vehicle_year" not in [f["key"] for f in s["fields"]]
    assert web.post("/api/sessions", json={"language": "en", "loan": "gold"}).status_code == 422
    s = web.post("/api/sessions", json={"language": "en", "loan": "car"}).json()
    assert s["eligibility"]["status"] == "incomplete" and not s["eligibility"]["not_covered"]  # new or used is not known yet
    web.post(f"/api/sessions/{s['id']}/consent", data={"agreed": "false", "method": "practice"})
    assert web.post(f"/api/sessions/{s['id']}/field", json={"key": "land_acres", "value": 4}).status_code == 422


def test_name_on_the_deed_must_be_the_customer(web):
    from saarathi import papers
    s = {"loan": "lap", "fields": {k: {"value": v} for k, v in (EXAMPLE["lap"] | {"applicant_name": "Ramesh Naidu"}).items()}}
    good = papers.practice(s, True)
    assert papers.check(good, s)["passed"]
    good["title"]["owner"] = "NAIDU, Ramesh"
    assert papers.check(good, s)["passed"]
    good["title"]["owner"] = "Suresh Naidu"
    assert not papers.check(good, s)["passed"]
    good["title"]["owner"], good["valuation"]["amount"] = "Ramesh Naidu", "70,00,000"
    assert [c["what"] for c in papers.check(good, s)["checks"] if not c["ok"]] == ["Valuation report: value in the report"]


def _papers(loan, **change):
    from saarathi import papers
    s = {"loan": loan, "fields": {k: {"value": v} for k, v in (EXAMPLE[loan] | {"applicant_name": "Ramesh Naidu"} | change).items()}}
    return papers, s, papers.practice(s, True)


@pytest.mark.parametrize("loan,change,paper,key,value,what", [
    ("home", {}, "ec", "years", "12", "Encumbrance certificate: years it covers"),
    ("home", {}, "income", "amount", "1,00,000", "Income papers (salary slips or tax returns): monthly income on the papers, with any co-applicant"),
    ("home", {"home_use": "Build a home", "work_cost": 4000000}, "estimate", "amount", "3500000", "Builder's estimate: cost in the estimate"),
    ("home", {}, "plan", "survey", "1182B", "Survey number"),
    ("takeover", {}, "lender", "balance", "3900000", "Letter from the present lender: balance in the letter"),
    ("topup", {}, "statement", "months", "9", "Home loan statement: months repaid without a miss"),
])
def test_home_papers_catch_what_does_not_match(loan, change, paper, key, value, what):
    papers, s, good = _papers(loan, **change)
    good = papers.tidy(good, s)
    assert papers.check(good, s)["passed"], papers.check(good, s)
    good[paper][key] = value
    assert [c["what"] for c in papers.check(papers.tidy(good, s), s)["checks"] if not c["ok"]] == [what]


def test_building_a_home_asks_for_the_cost_and_other_papers(web):
    _, s = form(web, "home", home_use="Build a home", work_cost=4000000)
    assert "work_cost" in [f["key"] for f in s["fields"]] and "work_cost" not in [f["key"] for f in form(web, "home")[1]["fields"]]


def test_subsidy_is_only_a_pointer(web):
    _, s = form(web, "affordable")
    assert "PMAY" in s["eligibility"]["subsidy"] and s["eligibility"]["status"] == "pass"
    for change in ({"owns_home": "Yes"}, {"monthly_income": 80000}, {"asset_value": 3600000}):
        _, s = form(web, "affordable", **change)
        assert not s["eligibility"]["subsidy"]
    assert not form(web, "home")[1]["eligibility"]["subsidy"]
