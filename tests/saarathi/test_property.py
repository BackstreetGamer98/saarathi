"""Legal and technical checks, and paying for building work in stages."""
import datetime

import httpx
import pytest

import engine.policy_bridge as bridge
from saarathi import property as pr
from saarathi.loans import CHECKS, LOANS, PROPERTY
from policy_brain import local
from registry.app_manifest_engine import get_app
from tests.saarathi.test_flow import as_, clear, form, identity, web  # noqa: F401

day = lambda ago=0: (datetime.date.today() - datetime.timedelta(days=ago)).isoformat()


def new(web, loan="home", **change):
    u, _ = form(web, loan, **change)
    cid = web.post(u + "/send").json()["case_id"]
    identity(web, cid)
    return cid


def fill(web, cid, key, user, **change):
    as_(web, user)
    u = f"/api/cases/{cid}/checks/{key}"
    r = web.post(u, json=web.get(u + "/practice").json() | change)
    assert r.status_code == 200, r.text
    return u, next(k for k in r.json()["checks"] if k["key"] == key)


def state(web, cid, key):
    return next(k for k in web.get(f"/api/cases/{cid}").json()["checks"] if k["key"] == key)["state"]


def test_checks_come_from_decision_command():
    for c in pr.CHECKS.values():
        theirs = {a.name for a in get_app(c.app).candidate_actions}
        assert {name for name, _, _ in c.actions} <= theirs and get_app(c.app).cluster in ("Legal & Tech", "Origination", "CPC & Ops")
        assert set(c.needs) <= set(CHECKS)


def test_every_loan_needs_identity_and_file_and_home_finance_needs_more():
    for loan in LOANS.values():
        got = [c.key for c in pr.needed(loan, {"fields": {"home_use": {"value": "Buy a new home"}}})]
        assert got[0] == "kyc" and got[-1] == "file" and (len(got) > 2) == (loan.group == PROPERTY) and ("rera" in got) == (loan.key in ("home", "affordable", "plot"))
    assert "rera" not in [c.key for c in pr.needed(LOANS["home"], {"fields": {"home_use": {"value": "Build a home"}}})]


def test_no_approval_before_the_property_is_cleared(web):  # noqa: F811
    cid = new(web)
    c = as_(web, "karthik").get(f"/api/cases/{cid}").json()
    assert c["checks_left"] == ["Property title", "Legal opinion", "RERA registration", "Valuation"]
    r = web.post(f"/api/cases/{cid}/decide", json={"action": "APPROVE_AS_APPLIED", "version": c["version"], "reason": "x"})
    assert r.status_code == 409 and "property title" in r.json()["detail"]
    r = web.post(f"/api/cases/{cid}/decide", json={"action": "REJECT", "version": c["version"], "reason": "Income not shown"})
    assert r.json()["stage"] == "rejected"  # saying no doesn't have to wait


@pytest.mark.parametrize("key,user,change,what,circular", [
    ("title", "divya", {"years": 20}, "Years of ownership traced", "PRACTICE/LT/2026/01"),
    ("title", "divya", {"charges": 1}, "Open charges on the property", "PRACTICE/LT/2026/02"),
    ("title", "divya", {"cases": 1}, "Court cases pending", "PRACTICE/LT/2026/03"),
    ("opinion", "divya", {"dated": day(61)}, "Age of the legal opinion", "PRACTICE/LT/2026/04"),
    ("opinion", "divya", {"open": 3}, "Conditions still open in the opinion", "PRACTICE/LT/2026/05"),
    ("valuation", "arjun", {"first": 6000000, "second": 5000000, "distress": 4500000}, "Difference between the two valuations", "PRACTICE/TV/2026/01"),
    ("valuation", "arjun", {"visited": day(16)}, "Age of the site visit", "PRACTICE/TV/2026/02"),
    ("valuation", "arjun", {"distress": 4000000}, "Quick-sale value against the valuation", "PRACTICE/TV/2026/03"),
    ("rera", "divya", {"complaints": 1}, "Open RERA complaints", "PRACTICE/RERA/2026/02"),
])
def test_a_broken_limit_needs_the_senior_head(web, key, user, change, what, circular):  # noqa: F811
    cid = new(web)
    u, k = fill(web, cid, key, user, **change)
    assert [(i["what"], i["circular"]) for i in k["result"]["issues"]] == [(what, circular)]
    yes = {"action": k["actions"][0]["name"], "rev": k["rev"]}
    assert web.post(u + "/decide", json=yes).status_code == 422  # a reason is needed
    assert web.post(u + "/decide", json=yes | {"reason": "Seen the papers"}).status_code == 200
    assert state(web, cid, key) == "first"
    assert web.post(u + "/decide", json={"action": "AGREE", "rev": k["rev"]}).status_code == 403  # the same person can't agree
    as_(web, "meera")
    assert next(x for x in web.get("/api/cases").json() if x["case_id"] == cid)["waiting_for"].count("senior") == 1
    assert web.post(u + "/decide", json={"action": "SEND_BACK", "rev": k["rev"], "reason": "Get the court order"}).status_code == 200
    assert state(web, cid, key) == "waiting"
    u, k = fill(web, cid, key, user, **change)
    web.post(u + "/decide", json={"action": k["actions"][0]["name"], "rev": k["rev"], "reason": "Seen the papers"})
    assert as_(web, "meera").post(u + "/decide", json={"action": "AGREE", "rev": k["rev"]}).status_code == 200
    assert state(web, cid, key) == "cleared"


@pytest.mark.parametrize("key,change", [("title", {"seller": "No"}), ("opinion", {"panel": "No"}), ("rera", {"state": "Not registered"})])
def test_basic_rules_can_not_be_signed_away(web, key, change):  # noqa: F811
    cid = new(web)
    u, k = fill(web, cid, key, "divya", **change)
    r = web.post(u + "/decide", json={"action": k["actions"][0]["name"], "rev": k["rev"], "reason": "Please"})
    assert k["result"]["status"] == "blocked" and r.status_code == 409 and state(web, cid, key) == "checked"


def test_rejected_title_ends_in_a_no(web):  # noqa: F811
    cid = new(web)
    u, k = fill(web, cid, "title", "divya", cases=2)
    web.post(u + "/decide", json={"action": "REJECT_TITLE", "rev": k["rev"], "reason": "Two families claim it"})
    assert state(web, cid, "title") == "rejected"
    assert web.post(u, json=k["data"]).status_code == 409
    c = as_(web, "karthik").get(f"/api/cases/{cid}").json()
    assert web.post(f"/api/cases/{cid}/decide", json={"action": "APPROVE_AS_APPLIED", "version": c["version"], "reason": "x"}).status_code == 409


def test_lower_valuation_changes_the_loan_check(web):  # noqa: F811
    cid = new(web)  # 45 lakh on a home said to be worth 60 lakh
    u, k = fill(web, cid, "valuation", "arjun", first=5000000, second=5100000, distress=4000000)
    assert web.post(u + "/decide", json={"action": "ACCEPT_WITH_HAIRCUT", "rev": k["rev"], "reason": "Old wiring", "value": 5000000}).status_code == 422
    assert web.post(u + "/decide", json={"action": "ACCEPT_VALUATION", "rev": k["rev"]}).status_code == 200
    for key in ("title", "opinion", "rera"):
        u, k = fill(web, cid, key, "divya")
        web.post(u + "/decide", json={"action": k["actions"][0]["name"], "rev": k["rev"]})
    c = as_(web, "karthik").get(f"/api/cases/{cid}").json()
    e = c["session"]["eligibility"]
    assert c["valued"] == 5000000 and e["ltv"] == 90 and e["issues"][0]["what"] == "Loan to value" and "₹40,00,000" in e["issues"][0]["fix"]
    act = {a["name"]: a for a in c["actions"]}
    assert act["APPROVE_AS_APPLIED"]["outside_policy"] and not act["APPROVE_REDUCED_LTV"]["outside_policy"]
    c = web.post(f"/api/cases/{cid}/decide", json={"action": "APPROVE_REDUCED_LTV", "version": c["version"], "reason": "Valued lower"}).json()
    assert c["stage"] == "terms" and c["sanction"]["sanctioned_amount"] <= 4000000
    papers = as_(web, "suresh").post(f"/api/cases/{cid}/practice-papers").json()
    assert papers["valuation"]["amount"] == "5000000" and web.post(f"/api/cases/{cid}/papers", json=papers).json()["papers"]["passed"]


def test_higher_valuation_changes_nothing(web):  # noqa: F811
    cid = new(web)
    clear(web, cid)
    c = as_(web, "karthik").get(f"/api/cases/{cid}").json()
    assert c["session"]["eligibility"]["ltv"] == 75


def approved(web, cid):
    c = as_(web, "karthik").get(f"/api/cases/{cid}").json()
    assert web.post(f"/api/cases/{cid}/decide", json={"action": "APPROVE_AS_APPLIED", "version": c["version"]}).json()["stage"] == "terms"
    as_(web, "anitha").post(f"/api/cases/{cid}/heard")
    as_(web, "suresh").post(f"/api/cases/{cid}/papers", json=web.post(f"/api/cases/{cid}/practice-papers").json())
    for i in web.get(f"/api/cases/{cid}").json()["checklist"]:
        web.post(f"/api/cases/{cid}/tick", json={"item": i["id"], "done": True})


def test_conditions_must_be_met_before_release(web):  # noqa: F811
    cid = new(web, "topup")
    u, k = fill(web, cid, "title", "divya")
    assert web.post(u + "/decide", json={"action": "CLEAR_WITH_CONDITIONS", "rev": k["rev"]}).status_code == 422
    web.post(u + "/decide", json={"action": "CLEAR_WITH_CONDITIONS", "rev": k["rev"], "reason": "Get the latest tax receipt"})
    for key, who in (("opinion", "divya"), ("valuation", "arjun")):
        u, k = fill(web, cid, key, who)
        web.post(u + "/decide", json={"action": k["actions"][0]["name"], "rev": k["rev"]})
    assert as_(web, "divya").post(f"/api/cases/{cid}/checks/mortgage", json={}).status_code == 409  # only after approval
    approved(web, cid)
    clear(web, cid, before=False)
    r = as_(web, "suresh").post(f"/api/cases/{cid}/release")
    assert r.status_code == 409 and "tax receipt" in r.json()["detail"]
    web.post(f"/api/cases/{cid}/condition", json={"item": "title", "done": True})
    assert web.post(f"/api/cases/{cid}/release").json()["stage"] == "released"


def test_building_loan_is_paid_as_the_work_is_done(web):  # noqa: F811
    cid = new(web, "home", home_use="Build a home", work_cost=4000000)
    clear(web, cid)
    approved(web, cid)
    clear(web, cid, before=False)
    parts = as_(web, "suresh").get(f"/api/cases/{cid}").json()["parts"]
    assert [p["work_needed"] for p in parts] == [25, 50, 80, 100] and sum(p["amount"] for p in parts) == 4500000
    work = lambda **b: as_(web, "arjun").post(f"/api/cases/{cid}/work", json={"part": 0, "done": 25, "visited": day()} | b)
    release = lambda part: as_(web, "suresh").post(f"/api/cases/{cid}/release?part={part}")
    assert work(part=1).status_code == 409 and work(visited=day(-1)).status_code == 422 and work(done=120).status_code == 422
    assert work(done=20).status_code == 200 and release(0).status_code == 409  # not enough work done
    assert as_(web, "suresh").post(f"/api/cases/{cid}/work", json={"part": 0, "done": 25, "visited": day()}).status_code == 403
    assert work().status_code == 200 and as_(web, "suresh").post(f"/api/cases/{cid}/release").status_code == 409  # which stage?
    assert release(0).json()["stage"] == "building"
    assert release(0).status_code == 409 and release(1).status_code == 409  # not twice, and not ahead of the work
    assert work(part=1, done=50, visited=day(3)).status_code == 422  # the visit was before the last payment
    assert web.post(f"/api/cases/{cid}/tick", json={"item": "chk1", "done": False}).status_code == 403
    assert as_(web, "suresh").post(f"/api/cases/{cid}/tick", json={"item": "chk1", "done": False}).status_code == 409
    for i, need in ((1, 50), (2, 80), (3, 100)):
        assert work(part=i, done=need).status_code == 200
        c = release(i).json()
    assert c["stage"] == "released" and web.get("/api/audit").json()["valid"]


def test_no_circular_is_never_a_pass_for_a_property(web, monkeypatch):  # noqa: F811
    monkeypatch.setitem(local.PACK, "legal_title", [c for c in local.PACK["legal_title"] if not c["id"].endswith("/03")])
    bridge._bridge.cache.clear()
    cid = new(web)
    u, k = fill(web, cid, "title", "divya")
    assert k["result"]["status"] == "uncovered" and k["result"]["not_covered"] == ["Court cases pending"]
    web.post(u + "/decide", json={"action": "CLEAR_TITLE", "rev": k["rev"], "reason": "Searched the court list"})
    assert state(web, cid, "title") == "first"
    monkeypatch.undo()
    bridge._bridge.cache.clear()
    r = as_(web, "meera").post(u + "/decide", json={"action": "AGREE", "rev": k["rev"]})
    assert r.status_code == 409 and state(web, cid, "title") == "checked"  # the rules changed, so look again


def test_policy_service_down(web, monkeypatch):  # noqa: F811
    cid = new(web)

    def down(_):
        raise httpx.ConnectError("down")
    monkeypatch.setattr(bridge, "_bridge", bridge.PolicyBridge(transport=httpx.MockTransport(down)))
    _, k = fill(web, cid, "valuation", "arjun")
    assert k["result"]["status"] == "uncovered" and k["result"]["policy_source"] == "fallback" and len(k["result"]["not_covered"]) == 3


def test_who_may_do_what(web):  # noqa: F811
    cid = new(web)
    u = f"/api/cases/{cid}/checks/"
    good = as_(web, "divya").get(u + "title/practice").json()
    for user in ("anitha", "karthik", "suresh", "lakshmi", "arjun", "meera"):
        assert as_(web, user).post(u + "title", json=good).status_code == 403
    assert as_(web, "divya").post(u + "valuation", json={}).status_code == 403
    assert as_(web, "divya").post(u + "nothing", json={}).status_code == 404
    car = new(web, "car")
    assert as_(web, "divya").post(f"/api/cases/{car}/checks/title", json=good).status_code == 404


@pytest.mark.parametrize("key,user,change", [
    ("title", "divya", {"years": ""}), ("title", "divya", {"years": "many"}), ("title", "divya", {"charges": -1}), ("title", "divya", {"poa": "Maybe"}),
    ("opinion", "divya", {"dated": day(-2)}), ("opinion", "divya", {"dated": "soon"}), ("valuation", "arjun", {"distress": 9000000}),
    ("rera", "divya", {"state": "Not needed for this property"}),  # a builder's new home always needs it
])
def test_wrong_details_are_refused(web, key, user, change):  # noqa: F811
    cid = new(web)
    as_(web, user)
    u = f"/api/cases/{cid}/checks/{key}"
    assert web.post(u, json=web.get(u + "/practice").json() | change).status_code == 422


def test_rera_not_needed_wants_a_reason(web):  # noqa: F811
    cid = new(web, "plot")
    u, k = fill(web, cid, "rera", "divya", state="Not needed for this property", number="", complaints="", progress="")
    assert k["result"]["status"] == "pass"
    yes = {"action": "CONFIRM_COMPLIANT", "rev": k["rev"]}
    assert web.post(u + "/decide", json=yes).status_code == 422
    assert web.post(u + "/decide", json=yes | {"reason": "Single plot from a private owner"}).status_code == 200
