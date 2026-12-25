"""Identity before approval, the file check before release, and papers that are due after the money is paid."""
import datetime

import pytest

import engine.policy_bridge as bridge
from saarathi import service_desk, servicing as se
from saarathi.loans import LOANS
from policy_brain import local
from tests.saarathi.test_flow import as_, clear, form, identity, web  # noqa: F401
from tests.saarathi.test_property import approved
from tests.saarathi.test_servicing import ask, later, paid_out

day = lambda ago=0: (datetime.date.today() - datetime.timedelta(days=ago)).isoformat()


def new(web, loan="car", **change):
    u, _ = form(web, loan, **change)
    return web.post(u + "/send").json()["case_id"]


def fill(web, cid, key, user, want=200, **change):
    as_(web, user)
    u = f"/api/cases/{cid}/checks/{key}"
    r = web.post(u, json=web.get(u + "/practice").json() | change)
    assert r.status_code == want, r.text
    return u, next((k for k in r.json().get("checks", []) if k["key"] == key), None)


def say(web, u, k, user, action, reason="", want=200):
    r = as_(web, user).post(u + "/decide", json={"action": action, "rev": k["rev"], "reason": reason})
    assert r.status_code == want, r.text
    return r.json()


state = lambda web, cid, key: next(k for k in web.get(f"/api/cases/{cid}").json()["checks"] if k["key"] == key)["state"]


# ---------------------------------------------------------------- identity
@pytest.mark.parametrize("loan", ["car", "wc"])
def test_no_approval_before_the_identity_is_checked(web, loan):  # noqa: F811
    cid = new(web, loan)
    assert next(x for x in web.get("/api/cases").json() if x["case_id"] == cid)["waiting_for"] == ["officer"]
    c = as_(web, "karthik").get(f"/api/cases/{cid}").json()
    yes = {"action": "APPROVE_AS_APPLIED", "version": c["version"], "reason": "x"}
    r = web.post(f"/api/cases/{cid}/decide", json=yes)
    assert r.status_code == 409 and "identity" in r.json()["detail"]
    identity(web, cid)
    assert as_(web, "karthik").post(f"/api/cases/{cid}/decide", json=yes).json()["stage"] == "terms"


@pytest.mark.parametrize("change,why", [({"office": "Yes"}, "public office"), ({"risk": "High"}, "high-risk")])
def test_some_customers_always_need_the_senior_head(web, change, why):  # noqa: F811
    cid = new(web)
    u, k = fill(web, cid, "kyc", "anitha", **change)
    assert k["result"]["status"] == "pass" and why in k["result"]["two"]
    say(web, u, k, "anitha", "APPROVE_AS_APPLIED", want=422)
    say(web, u, k, "anitha", "APPROVE_AS_APPLIED", "Known in the town for years")
    assert state(web, cid, "kyc") == "first"
    say(web, u, k, "anitha", "AGREE", want=403)
    say(web, u, k, "meera", "AGREE")
    assert state(web, cid, "kyc") == "cleared"


@pytest.mark.parametrize("change", [{"pan": "No"}, {"valid": "No"}, {"listed": "Yes"}, {"joint": "No"}])
def test_identity_that_does_not_hold_up_can_not_be_signed_away(web, change):  # noqa: F811
    cid = new(web)
    u, k = fill(web, cid, "kyc", "anitha", **change)
    assert k["result"]["status"] == "blocked"
    say(web, u, k, "anitha", "APPROVE_AS_APPLIED", "Please", want=409)
    if "listed" in change:
        assert "Do not tell the customer why" in " ".join(k["result"]["look"])


def test_old_address_proof(web):  # noqa: F811
    cid = new(web)
    _, k = fill(web, cid, "kyc", "anitha", address=day(91))
    assert [i["circular"] for i in k["result"]["issues"]] == ["PRACTICE/KYC/2026/05"]


def test_co_applicant_whose_income_counts_must_be_checked(web):  # noqa: F811
    cid = new(web, "home")
    fill(web, cid, "kyc", "anitha", want=422, joint="No co-applicant")
    assert fill(web, cid, "kyc", "anitha")[1]["data"]["joint"] == "Yes"


# ---------------------------------------------------------------- the file
def ready(web, loan="car"):
    cid = new(web, loan)
    clear(web, cid)
    approved(web, cid)
    return cid


def test_file_goes_back_and_is_fixed(web):  # noqa: F811
    cid = ready(web)
    fill(web, cid, "file", "anitha", want=403)
    u, k = fill(web, cid, "file", "suresh", missing=2)
    assert [i["circular"] for i in k["result"]["issues"]] == ["PRACTICE/FA/2026/01"]
    say(web, u, k, "suresh", "RETURN_FOR_REWORK", "Two boxes on page 3 are empty")
    assert next(x for x in as_(web, "anitha").get("/api/cases").json() if x["case_id"] == cid)["waiting_for"] == ["officer"]
    fill(web, cid, "file", "suresh", want=409)  # not before it is fixed
    assert as_(web, "suresh").post(f"/api/cases/{cid}/fixed").status_code == 403
    assert as_(web, "anitha").post(f"/api/cases/{cid}/fixed").status_code == 200
    assert web.post(f"/api/cases/{cid}/fixed").status_code == 409
    u, k = fill(web, cid, "file", "suresh")
    say(web, u, k, "suresh", "PASS_QC")
    assert as_(web, "suresh").post(f"/api/cases/{cid}/release").json()["stage"] == "released"


@pytest.mark.parametrize("change", [{"signature": "No"}, {"stamp": "No"}, {"altered": "Yes"}])
def test_altered_or_unsigned_file_never_passes(web, change):  # noqa: F811
    cid = ready(web)
    u, k = fill(web, cid, "file", "suresh", **change)
    assert k["result"]["status"] == "blocked"
    say(web, u, k, "suresh", "PASS_QC", "Please", want=409)


def test_something_to_fix_before_release(web):  # noqa: F811
    cid = ready(web)
    u, k = fill(web, cid, "file", "suresh", unclear=1)
    say(web, u, k, "suresh", "PASS_WITH_OBSERVATION", "Scan page 4 again")
    assert "page 4" in as_(web, "suresh").post(f"/api/cases/{cid}/release").json()["detail"]
    web.post(f"/api/cases/{cid}/condition", json={"item": "file", "done": True})
    assert web.post(f"/api/cases/{cid}/release").json()["stage"] == "released"


def test_repeated_mistakes_need_a_second_check(web):  # noqa: F811
    for _ in range(3):
        cid = ready(web)
        u, k = fill(web, cid, "file", "suresh")
        say(web, u, k, "suresh", "RETURN_FOR_REWORK", "Wrong date")
    cid = ready(web)
    u, k = fill(web, cid, "file", "suresh")
    assert [i["what"] for i in k["result"]["issues"]] == ["Files sent back to this officer in 30 days"]
    say(web, u, k, "suresh", "PASS_QC", "All in order")
    assert state(web, cid, "file") == "first"
    from config.db import get_db
    get_db().execute("UPDATE saarathi_sessions SET officer='someone' WHERE case_id IN (SELECT case_id FROM audit_ledger WHERE event_type='FILE_WAITING')")  # so later tests start clean


# ---------------------------------------------------------------- papers after the money
def test_every_loan_has_the_right_papers_after():
    for x in LOANS:
        assert len(se.after_papers(x)) == (0 if x in ("topup", "lap") else 1), x
    assert se.after_papers("home", "Build a home")[0][0] == "completion"


def test_rc_is_tracked(web):  # noqa: F811
    cid = paid_out(web, "car", papers=False)
    a = later(web, cid, 2)
    assert a["after"][0]["label"].startswith("RC") and a["after"][0]["days_left"] == 0 and not a["after"][0]["late"]
    a = later(web, cid, 1)
    assert a["after"][0]["late"] and a["after"][0]["days_left"] == -30
    row = next(x for x in as_(web, "suresh").get("/api/accounts").json() if x["case_id"] == cid)
    assert row["late"] and row["waiting_for"] == ["cpc"]
    later(web, cid, 24)
    _, q = ask(web, cid, "rate")
    assert "No paper is late" in q["result"]["hard"]  # no better terms while our name is not on the RC
    web.post(f"/api/accounts/{cid}/requests/rate/withdraw", json={"rev": q["rev"]})
    assert web.post(f"/api/accounts/{cid}/after", json={"key": "rc", "got": True}).status_code == 403
    v = as_(web, "suresh").post(f"/api/accounts/{cid}/after", json={"key": "rc", "got": False}).json()
    assert v["account"]["after"][0]["reminded"] == 1
    v = web.post(f"/api/accounts/{cid}/after", json={"key": "rc", "got": True}).json()
    assert v["account"]["after"][0]["got"]["by"] == "suresh" and v["waiting_for"] == []
    assert web.post(f"/api/accounts/{cid}/after", json={"key": "rc", "got": True}).status_code == 409
    assert ask(web, cid, "rate")[1]["result"]["status"] == "pass"


def test_due_date_is_not_guessed(web, monkeypatch):  # noqa: F811
    cid = paid_out(web, "home", papers=False)
    monkeypatch.setitem(local.PACK, "after_payout", [])
    bridge._bridge.cache.clear()
    a = as_(web, "suresh").get(f"/api/accounts/{cid}").json()["account"]
    assert a["after"][0]["days_left"] is None and not a["after"][0]["late"]
    monkeypatch.undo()
    bridge._bridge.cache.clear()
    assert as_(web, "suresh").get(f"/api/accounts/{cid}").json()["account"]["after"][0]["days_left"] == 30


def test_accounts_from_before_still_open(web):  # noqa: F811
    cid = paid_out(web, "car", papers=False)
    acc, _, _ = service_desk._account(cid)
    for k in ("after", "opened", "after_limits"):
        acc.pop(k, None)
    service_desk._save(acc)
    v = as_(web, "kavya").get(f"/api/accounts/{cid}")
    assert v.status_code == 200 and v.json()["account"]["after"] == []
