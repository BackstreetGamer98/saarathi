import json

import pytest
from fastapi.testclient import TestClient

import engine.policy_bridge as bridge
from kural import app as kapp
from kural.english import INDIC
from kural.languages import SAMPLES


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
    return r.json()["case_id"], s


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
    assert web.post(f"/api/cases/{cid}/release").json()["stage"] == "released"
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
    web.cookies.set("kural", "karthik.forged")
    assert web.get("/api/cases").status_code == 401


def test_customer_says_no(web):
    as_(web, "anitha")
    s = web.post("/api/sessions", json={"language": "ta"}).json()
    u = f"/api/sessions/{s['id']}"
    r = web.post(u + "/consent", data={"agreed": "false", "method": "voice"}, files={"clip": ("a.webm", b"voice")})
    assert r.json()["status"] == "manual"
    from config.db import get_db
    assert get_db().execute("SELECT clip FROM kural_sessions WHERE id=?", (s["id"],)).fetchone()["clip"] is None
    assert web.post(u + "/said", json={"text": "14 lakhs loan"}).status_code == 409
    assert web.post(u + "/audio", files={"audio": ("a.webm", b"voice")}).status_code == 409
    assert web.post(u + "/field", json={"key": "loan_amount", "value": "14,00,000"}).status_code == 200


def test_clip_is_encrypted_and_transcript_goes(web):
    from config.db import get_db
    from kural import store
    as_(web, "anitha")
    s = web.post("/api/sessions", json={"language": "en"}).json()
    u = f"/api/sessions/{s['id']}"
    assert web.post(u + "/consent", data={"agreed": "true", "method": "voice"}).status_code == 422
    web.post(u + "/consent", data={"agreed": "true", "method": "voice"}, files={"clip": ("a.webm", b"yes you may")})
    raw = get_db().execute("SELECT clip FROM kural_sessions WHERE id=?", (s["id"],)).fetchone()["clip"]
    assert b"yes you may" not in raw and store.unseal(raw) == b"yes you may"
    web.post(u + "/said", json={"text": "I need a loan of 14 lakhs"})
    assert store.transcript(s["id"]) and b"14 lakhs" not in get_db().execute("SELECT transcript FROM kural_sessions WHERE id=?", (s["id"],)).fetchone()["transcript"]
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
    from kural.papers import read
    assert read("rc.txt", b"Registration No: TN 09 BX 4521\nChassis No: MAT448206M7P13579\nEngine No: B591803211M63847\n") == {
        "registration": "TN09BX4521", "chassis": "MAT448206M7P13579", "engine": "B591803211M63847"}
    for name, data in (("photo.jpg", b"x"), ("rc.pdf", b"not a pdf"), ("rc.txt", b"nothing here")):
        with pytest.raises(ValueError):
            read(name, data)


def test_plugin(web):
    cid, _ = sent(web)
    assert {r["key"]: r["value"] for r in web.get(f"/api/plugin/cases/{cid}").json()}["loan_amount"] == "1400000"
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
    from kural import brains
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
