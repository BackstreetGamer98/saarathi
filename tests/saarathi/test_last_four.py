"""Yearly reviews, lending more, credit score rechecks, and dealers with their advances."""
import pytest

import engine.policy_bridge as bridge
from saarathi import dealers as dl, servicing as se
from saarathi.loans import CHECKS
from policy_brain import local
from registry.app_manifest_engine import get_app
from registry.catalog import CATALOG
from tests.saarathi.test_flow import as_, web  # noqa: F401
from tests.saarathi.test_servicing import answer, ask, later, now, paid_out


def test_all_of_decision_command_is_covered():
    from saarathi import projects as pj, property as pr, recovery as rc
    used = {k.app for kinds in (se.KINDS, rc.STEPS, pr.CHECKS, pj.KINDS, dl.KINDS) for k in kinds.values()}
    loans = {"CV_UNDERWRITING", "HOME_LOAN_UW", "LAP_UW", "CAR_LOAN_UW", "TRACTOR_LOAN_UW"}  # done by loans.py
    other = {"DEVIATION_APPROVAL",  # the two-signature rule
             "CPC_FTR_ROUTING", "DISBURSEMENT_RELEASE",  # the file check and the release step
             "RC_ENDORSEMENT_TRACK", "PDD_TRACKING"}  # papers due after payout
    assert {a.app_code for a in CATALOG} == used | loans | other


def test_new_requests_use_known_limits():
    for k in (se.KINDS["review"], se.KINDS["increase"], se.KINDS["recheck"], *dl.KINDS.values()):
        assert set(k.needs) <= set(CHECKS) and get_app(k.app).cluster == "Credit"


# ---------------------------------------------------------------- yearly review
def account(web, cid, user="kavya"):
    return as_(web, user).get(f"/api/accounts/{cid}").json()


def test_yearly_review(web):  # noqa: F811
    cid = paid_out(web, "wc")
    later(web, cid, 11)
    assert not account(web, cid)["account"]["review_due"]
    later(web, cid, 1)
    v = account(web, cid)
    assert v["account"]["review_due"] and v["waiting_for"] == ["service"]
    u, q = ask(web, cid, "review")
    assert q["result"]["status"] == "pass", q["result"]
    assert answer(web, u, q, "karthik", "APPROVE_AS_APPLIED")["state"] == "done"
    v = account(web, cid)
    assert not v["account"]["review_due"] and v["account"]["reviewed_at"] == 12 and v["waiting_for"] == []


@pytest.mark.parametrize("change,what,circular", [
    ({"cash": 100_000, "payments": 100_000}, "Cash earned against loan payments", "PRACTICE/YR/2026/02"), ({"debts": 9_000_000, "own": 1_000_000}, "Debts against the owners' own money", "PRACTICE/YR/2026/03"),
    ({"assets": 100_000, "soon": 100_000}, "Short-term assets against short-term debts", "PRACTICE/YR/2026/04"), ({"sales": 2_000_000}, "Loan against yearly sales", "PRACTICE/WC/2026/01"),
])
def test_weak_business_needs_two_people(web, wc, change, what, circular):  # noqa: F811
    u, q = ask(web, wc, "review", **change)
    assert [(i["what"], i["circular"]) for i in q["result"]["issues"]] == [(what, circular)]
    assert answer(web, u, q, "karthik", "APPROVE_AS_APPLIED", "Orders are coming in")["state"] == "first"


@pytest.fixture(scope="module")
def _wc(web):  # noqa: F811
    cid = paid_out(web, "wc", "ta")
    later(web, cid, 12)
    return cid


@pytest.fixture()
def wc(web, _wc):  # noqa: F811
    yield _wc
    for q in account(web, _wc)["requests"]:
        u = f"/api/accounts/{_wc}/requests/{q['kind']}"
        if q["state"] == "first":
            q = answer(web, u, q, "meera", "SEND_BACK", "x")
        if q["state"] in ("checked", "waiting", "approved", "agreed"):
            as_(web, "kavya").post(u + "/withdraw", json={"rev": q["rev"]})


def test_late_review_and_no_more_money(web):  # noqa: F811
    cid = paid_out(web, "wc")
    later(web, cid, 14)
    u, q = ask(web, cid, "review")
    assert [i["what"] for i in q["result"]["issues"]] == ["Months since the last review"]
    assert answer(web, u, q, "karthik", "REJECT", "Sales have halved")["state"] == "declined"
    a = account(web, cid)["account"]
    assert a["frozen"] == ["review"] and a["emi"] and not a["review_due"]  # the loan itself does not change
    _, q = ask(web, cid, "increase")
    assert "New money is not stopped on this account" in q["result"]["hard"]


# ---------------------------------------------------------------- lending more
def test_lending_more(web):  # noqa: F811
    cid = paid_out(web, "wc", "te")
    old = later(web, cid, 12)
    u, q = ask(web, cid, "increase")
    assert q["result"]["status"] == "pass", q["result"]
    q = answer(web, u, q, "karthik", "APPROVE_WITH_CONDITIONS", "Start smaller", 100_000)
    assert q["offer"]["extra"] == 100_000 and "go up" in q["words"]["en"]
    pay = lambda rev: as_(web, "suresh").post(f"/api/accounts/{cid}/pay-more", json={"rev": rev})
    assert pay(q["rev"]).status_code == 409  # the customer has not agreed
    q = now(as_(web, "kavya").post(u + "/answer", json={"rev": q["rev"], "agreed": True}).json(), "increase")
    assert account(web, cid)["account"]["balance"] == old["balance"]  # nothing moves until the money goes out
    assert web.post(f"/api/accounts/{cid}/pay-more", json={"rev": q["rev"]}).status_code == 403
    a = pay(q["rev"]).json()["account"]
    assert a["balance"] == old["balance"] + 100_000 and a["emi"] == q["offer"]["emi"] > old["emi"] and a["left"] == old["left"]
    assert pay(q["rev"]).status_code == 409  # not twice


@pytest.mark.parametrize("change,what", [({"score": 710}, "Credit score"), ({"other": 5_000_000}, "Share of income going to EMIs"), ({"sales": 4_000_000}, "Loan against yearly sales")])
def test_lending_more_has_limits(web, wc, change, what):  # noqa: F811
    _, q = ask(web, wc, "increase", **change)
    assert what in [i["what"] for i in q["result"]["issues"]], q["result"]


def test_only_for_the_right_loans(web):  # noqa: F811
    cid = paid_out(web, "home")
    assert {k["key"] for k in account(web, cid)["kinds"]}.isdisjoint({"review", "increase"})
    for kind in ("review", "increase"):
        assert as_(web, "kavya").post(f"/api/accounts/{cid}/requests/{kind}", json={}).status_code == 404


# ---------------------------------------------------------------- credit score again
def test_falling_score_stops_new_money_until_it_is_better(web, wc):  # noqa: F811
    u, q = ask(web, wc, "recheck", score=700, enquiries=6, overdue=1)
    assert len(q["result"]["issues"]) == 3
    answer(web, u, q, "karthik", "BLOCK_NEW_DISBURSAL", "Three warnings")
    a = account(web, wc)["account"]
    assert a["frozen"] == ["recheck"] and a["score"] == 700
    assert ask(web, wc, "increase")[1]["result"]["status"] == "blocked"
    u, q = ask(web, wc, "recheck", score=745)
    assert answer(web, u, q, "karthik", "MAINTAIN_LIMIT")["state"] == "done" and account(web, wc)["account"]["frozen"] == []


def test_score_check_needs_consent(web, wc):  # noqa: F811
    u, q = ask(web, wc, "recheck", consent="No")
    assert q["result"]["status"] == "blocked"
    assert as_(web, "karthik").post(u + "/decide", json={"action": "MAINTAIN_LIMIT", "rev": q["rev"], "reason": "x"}).status_code == 409


# ---------------------------------------------------------------- dealers
def new(web):
    r = as_(web, "rohan").post("/api/dealers", json={"name": "Sri Balaji Motors", "city": "Madurai", "sells": "Tractors"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def fill(web, pid, kind, want=200, **change):
    as_(web, "rohan")
    r = web.post(f"/api/dealers/{pid}/items/{kind}", json=web.get(f"/api/dealers/{pid}/practice/{kind}").json() | change)
    assert r.status_code == want, r.text
    return r.json()


def decide(web, pid, kind, user, action, reason="", value=None, want=200):
    p = as_(web, user).get(f"/api/dealers/{pid}").json()
    r = web.post(f"/api/dealers/{pid}/items/{kind}/decide", json={"action": action, "rev": p["rev"], "reason": reason, "value": value})
    assert r.status_code == want, r.text
    return r.json()


def pay(web, pid):
    as_(web, "suresh")
    return web.post(f"/api/dealers/{pid}/release", json={"rev": web.get(f"/api/dealers/{pid}").json()["rev"]})


@pytest.fixture()
def dealer(web):  # noqa: F811
    pid = new(web)
    assert fill(web, pid, "advance", want=409)  # no limit yet
    assert fill(web, pid, "limit")["items"]["limit"]["result"]["status"] == "pass"
    assert decide(web, pid, "limit", "karthik", "APPROVE_AS_APPLIED")["limit"] == 20_000_000
    return pid


def advanced(web, pid, **change):
    p = fill(web, pid, "advance", **change)
    assert p["items"]["advance"]["result"]["status"] == "pass", p["items"]["advance"]["result"]
    decide(web, pid, "advance", "karthik", "RELEASE_ADVANCE_FULL")
    return pay(web, pid).json()


def test_advance_and_paying_back(web, dealer):  # noqa: F811
    p = advanced(web, dealer)
    assert p["owed"] == 5_000_000 and p["free"] == 15_000_000 and p["advances"][0]["days_left"] == 60
    back = lambda amount, user="suresh": as_(web, user).post(f"/api/dealers/{dealer}/paid-back", json={"rev": web.get(f"/api/dealers/{dealer}").json()["rev"], "advance": 1, "amount": amount})
    assert back(1, "rohan").status_code == 403 and back(5_000_001).status_code == 422 and back(0).status_code == 422
    assert back(2_000_000).json()["owed"] == 3_000_000
    p = back(3_000_000).json()
    assert p["owed"] == 0 and back(1).status_code == 409 and web.get("/api/audit").json()["valid"]


def test_overdue_advance_stops_the_next(web, dealer):  # noqa: F811
    advanced(web, dealer)
    assert as_(web, "rohan").post(f"/api/dealers/{dealer}/days", json={"days": 61}).json()["advances"][0]["late"]
    p = fill(web, dealer, "advance")
    assert p["items"]["advance"]["result"]["hard"] == ["No advance is overdue"] and "projects" in p["waiting_for"]
    decide(web, dealer, "advance", "karthik", "RELEASE_ADVANCE_FULL", "Please", want=409)


@pytest.mark.parametrize("change,circular", [({"amount": 19_000_000, "stock": 60_000_000}, "03"), ({"old": 3_000_000}, "04"), ({"stock": 6_000_000, "old": 0}, "05"), ({"days": 120}, "06"), ({"score": 690}, "02")])
def test_a_broken_dealer_limit_needs_the_senior_head(web, dealer, change, circular):  # noqa: F811
    p = fill(web, dealer, "advance", **change)
    assert [i["circular"] for i in p["items"]["advance"]["result"]["issues"]] == [f"PRACTICE/DL/2026/{circular}"]
    assert decide(web, dealer, "advance", "karthik", "RELEASE_ADVANCE_FULL", "Festival season")["items"]["advance"]["state"] == "first"
    assert pay(web, dealer).status_code == 409
    decide(web, dealer, "advance", "meera", "AGREE")
    assert pay(web, dealer).status_code == 200


def test_never_more_than_the_limit(web, dealer):  # noqa: F811
    fill(web, dealer, "advance", want=422, amount=20_000_001, stock=90_000_000)
    advanced(web, dealer)
    fill(web, dealer, "limit", want=422, amount=4_000_000)  # the dealer already owes 50 lakh
    fill(web, dealer, "advance", want=422, old=99_000_000)


def test_stopped_dealer_gets_nothing_even_if_signed(web, dealer):  # noqa: F811
    fill(web, dealer, "advance")
    decide(web, dealer, "advance", "karthik", "RELEASE_ADVANCE_FULL")
    assert as_(web, "karthik").post(f"/api/dealers/{dealer}/stop", json={"reason": "Stock is missing"}).status_code == 200
    assert pay(web, dealer).status_code == 409
    assert as_(web, "suresh").get(f"/api/dealers/{dealer}").json()["owed"] == 0
    assert as_(web, "rohan").post(f"/api/dealers/{dealer}/restart", json={"reason": "Found"}).status_code == 403
    assert as_(web, "meera").post(f"/api/dealers/{dealer}/restart", json={"reason": "Counted again"}).status_code == 200


def test_new_limit_keeps_the_old_one_when_declined(web, dealer):  # noqa: F811
    fill(web, dealer, "limit", amount=25_000_000)
    p = decide(web, dealer, "limit", "karthik", "REJECT", "Not yet")
    assert p["limit"] == 20_000_000 and p["state"] == "approved"


def test_dealer_with_no_circular_and_wrong_people(web, dealer, monkeypatch):  # noqa: F811
    for user in ("anitha", "divya", "kavya", "vikram"):
        assert as_(web, user).get("/api/dealers").status_code == 403
    monkeypatch.setitem(local.PACK, "dealer", [c for c in local.PACK["dealer"] if not c["id"].endswith("/05")])
    bridge._bridge.cache.clear()
    p = fill(web, dealer, "advance")
    assert p["items"]["advance"]["result"]["not_covered"] == ["Advances against the stock"]
    assert decide(web, dealer, "advance", "karthik", "RELEASE_ADVANCE_FULL", "Counted it")["items"]["advance"]["state"] == "first"
    monkeypatch.undo()
    bridge._bridge.cache.clear()
