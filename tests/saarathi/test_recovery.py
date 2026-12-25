"""Collections: the sums, the five steps, and the fair-treatment rules that nobody can sign away."""
import re

import httpx
import pytest

import engine.policy_bridge as bridge
from saarathi import recovery as rc, servicing as se
from saarathi.english import INDIC
from saarathi.languages import CONTACT, LANGS, SERVICE_TERMS
from saarathi.loans import CHECKS
from policy_brain import local
from registry.app_manifest_engine import get_app
from tests.saarathi.test_flow import as_, web  # noqa: F401
from tests.saarathi.test_servicing import answer, ask as ask_service, day, later, now, paid_out


def step(web, cid, kind, **change):
    as_(web, "vikram")
    u = f"/api/accounts/{cid}/requests/{kind}"
    r = web.post(u, json=web.get(u + "/practice").json() | change)
    assert r.status_code == 200, r.text
    return u, now(r.json(), kind)


def call(web, cid, outcome="Refused to pay", hour=11):
    return as_(web, "vikram").post(f"/api/accounts/{cid}/call", json={"hour": hour, "outcome": outcome})


def account(web, cid):
    return as_(web, "vikram").get(f"/api/accounts/{cid}").json()["account"]


def signed(web, u, q, action, reason="Nothing else has worked", value=None):
    q = answer(web, u, q, "nalini", action, reason, value)
    assert q["state"] == "first" and q["turn"] == "senior"
    return answer(web, u, q, "meera", "AGREE")


def result(web, u, q, yes=True):
    return as_(web, "vikram").post(u + "/answer", json={"rev": q["rev"], "agreed": yes})


@pytest.fixture()
def late(web):  # noqa: F811
    def make(missed=1, loan="car", paid=12):
        cid = paid_out(web, loan)
        later(web, cid, paid, missed)
        return cid
    return make


# ---------------------------------------------------------------- where it comes from
def test_steps_come_from_decision_command():
    for k in rc.STEPS.values():
        assert {n for n, _, _ in k.actions} <= {a.name for a in get_app(k.app).candidate_actions} and get_app(k.app).cluster == "Collections"
        assert set(k.needs) <= set(CHECKS)


def test_words_exist_in_every_language_and_offer_a_way_out():
    for words in (CONTACT, *(SERVICE_TERMS[k] for k in rc.ANSWERS)):
        assert set(words) == set(LANGS) and len({frozenset(re.findall(r"{(\w+)}", t)) for t in words.values()}) == 1
    assert "difficulty" in CONTACT["en"] and "stop this" in SERVICE_TERMS["notice"]["en"] and "stop this" in SERVICE_TERMS["possession"]["en"] and "credit record" in SERVICE_TERMS["settle"]["en"]


# ---------------------------------------------------------------- the sums
def test_promises_and_failed_emis_are_counted():
    acc = se.open_account("x", 1_000_000, 12, 60, False)
    se.advance(acc, 3, 2)
    assert acc["bounces"] == [4, 5] and rc.due(acc) == 2 * acc["emi"]
    rc.log(acc, "call", 11, "Promised to pay", "v")
    se.advance(acc, 0, 1)
    assert acc["broken"] == 1 and acc["promise"] is None
    acc["notice_at"], acc["possession"] = 6, True
    se.advance(acc, 1, 0)
    assert acc["overdue"] == 0 and acc["notice_at"] is None and not acc["possession"]  # paying the dues ends it all
    se.advance(acc, 6, 0)
    assert acc["bounces"] == []


def test_part_payment_is_not_lost():
    acc = se.open_account("x", 1_000_000, 12, 60, False)
    se.advance(acc, 1, 2)
    before, half = acc["balance"], acc["emi"] // 2
    for _ in range(2):
        rc.carried_out(rc.STEPS["debit"], acc, {"offer": {"amount": half}}, True)
    assert acc["overdue"] == 2 and rc.due(acc) == 2 * acc["emi"] - 2 * half and acc["balance"] == before - 2 * half
    rc.carried_out(rc.STEPS["debit"], acc, {"offer": {"amount": rc.due(acc)}}, True)
    assert acc["overdue"] == 0 and rc.due(acc) == 0


# ---------------------------------------------------------------- calls and visits
@pytest.mark.parametrize("hour,allowed", [(7, False), (8, True), (18, True), (19, False), (22, False)])
def test_calls_only_in_allowed_hours(web, late, hour, allowed):  # noqa: F811
    cid = late()
    r = call(web, cid, hour=hour)
    assert (r.status_code == 200) == allowed
    if not allowed:
        assert "PRACTICE/COL/2026/01" in r.json()["detail"] and account(web, cid)["contacts"] == []


def test_not_too_many_calls(web, late):  # noqa: F811
    cid = late()
    for _ in range(3):
        assert call(web, cid, "No answer").status_code == 200
    r = call(web, cid)
    assert r.status_code == 409 and "3 times a week" in r.json()["detail"]
    u, q = step(web, cid, "visit")
    assert [i["what"] for i in q["result"]["issues"]] == ["Calls and visits in a week"]  # a visit counts too


def test_no_call_when_no_circular_gives_the_hours(web, late, monkeypatch):  # noqa: F811
    cid = late()

    def down(_):
        raise httpx.ConnectError("down")
    monkeypatch.setattr(bridge, "_bridge", bridge.PolicyBridge(transport=httpx.MockTransport(down)))
    r = call(web, cid)
    assert r.status_code == 409 and "no circular" in r.json()["detail"]


def test_call_words_are_kind_and_in_their_language(web):  # noqa: F811
    cid = paid_out(web, "home", "te")
    later(web, cid, 6, 1)
    v = as_(web, "vikram").get(f"/api/accounts/{cid}").json()
    assert INDIC.search(v["call"]["te"]) and "lower EMI" in v["call"]["en"]
    later(web, cid, 1)
    v = as_(web, "vikram").get(f"/api/accounts/{cid}").json()
    assert v["call"] is None and call(web, cid).status_code == 409  # nothing due, no calls


def test_visit(web, late):  # noqa: F811
    cid = late()
    _, q = step(web, cid, "visit")
    assert q["result"]["hard"] == ["The customer was called first"]
    call(web, cid, "No answer")
    _, q = step(web, cid, "visit", hour=20)
    assert [i["what"] for i in q["result"]["issues"]] == ["Latest hour to call or visit"]
    u, q = step(web, cid, "visit")
    assert answer(web, u, q, "vikram", "ALLOCATE_STANDARD_AGENT")["state"] == "done"
    assert [x["how"] for x in account(web, cid)["contacts"]] == ["call", "visit"]


def test_senior_agent_for_very_late_loans(web, late):  # noqa: F811
    cid = late(4)
    call(web, cid)
    u, q = step(web, cid, "visit")
    assert [i["what"] for i in q["result"]["issues"]] == ["Days past due for a visit by a standard agent"]
    assert answer(web, u, q, "vikram", "ALLOCATE_SENIOR_AGENT", "Four months late")["state"] == "done"


# ---------------------------------------------------------------- the failed EMI
def test_failed_emi_is_collected(web, late):  # noqa: F811
    cid = late()
    before = account(web, cid)
    u, q = step(web, cid, "debit")
    assert q["result"]["status"] == "pass"
    q = answer(web, u, q, "vikram", "REPRESENT_ENACH_T2")
    assert "Please keep the money ready" in q["words"]["en"] and account(web, cid)["balance"] == before["balance"]
    a = result(web, u, q).json()["account"]
    assert a["overdue"] == 0 and a["balance"] == before["balance"] - before["emi"]


def test_failed_again(web, late):  # noqa: F811
    cid = late(2)
    u, q = step(web, cid, "debit")
    q = answer(web, u, q, "vikram", "REPRESENT_REDUCED_AMOUNT", "What they can manage", 5000)
    a = result(web, u, q, False).json()["account"]
    assert a["overdue"] == 2 and len(a["bounces"]) == 3
    _, q = step(web, cid, "debit")
    assert [i["circular"] for i in q["result"]["issues"]] == ["PRACTICE/NACH/2026/05"]
    assert web.post(u, json={"why": "Bank problem", "mandate": "Yes", "amount": a["due"] + 1}).status_code == 422
    _, q = step(web, cid, "debit", mandate="No")
    assert q["result"]["status"] == "blocked"


# ---------------------------------------------------------------- settlement
def test_settlement(web, late):  # noqa: F811
    cid = late(6)
    u, q = step(web, cid, "settle")
    assert q["result"]["status"] == "pass" and q["turn"] == "collhead"
    assert as_(web, "nalini").post(u + "/decide", json={"action": "APPROVE_OTS", "rev": q["rev"]}).status_code == 422
    low = q["data"]["amount"]
    assert web.post(u + "/decide", json={"action": "COUNTER_OFFER", "rev": q["rev"], "reason": "x", "value": low - 1}).status_code == 422
    q = signed(web, u, q, "COUNTER_OFFER", "They can manage a little more", low + 1000)
    assert q["offer"]["total"] == low + 1000 and "harder to get" in q["words"]["en"]
    pay = {"kind": "settle", "amount": low + 1000}
    assert as_(web, "suresh").post(f"/api/accounts/{cid}/close", json=pay | {"rev": q["rev"]}).status_code == 409
    q = now(result(web, u, q).json(), "settle")
    v = as_(web, "suresh").post(f"/api/accounts/{cid}/close", json=pay | {"rev": q["rev"]}).json()
    assert v["account"]["state"] == "settled" and v["account"]["settlements"] == 1 and v["account"]["return_by"] == day(-30) and len(v["closing"]) == 3


def test_low_or_early_settlement(web, late):  # noqa: F811
    cid = late(2)
    _, q = step(web, cid, "settle", amount=300000)
    assert {i["circular"] for i in q["result"]["issues"]} == {"PRACTICE/ST/2026/01", "PRACTICE/ST/2026/02"}
    assert web.post(f"/api/accounts/{cid}/requests/settle", json=q["data"] | {"amount": 99999999}).status_code == 422
    assert as_(web, "kavya").post(f"/api/accounts/{cid}/requests/close", json={"why": "Own money", "waiver": 0}).status_code == 409  # one money change at a time


# ---------------------------------------------------------------- notice and possession
def noticed(web, cid):
    call(web, cid)
    u, q = step(web, cid, "notice")
    assert q["result"]["status"] == "pass", q["result"]
    q = signed(web, u, q, "ISSUE_DEMAND_NOTICE")
    assert "You can stop this" in q["words"]["en"]
    assert result(web, u, q).json()["account"]["notice_at"] is not None


def test_from_notice_to_possession_and_back(web, late):  # noqa: F811
    cid = late(3)
    noticed(web, cid)
    _, q = step(web, cid, "possession")
    assert [i["circular"] for i in q["result"]["issues"]] == ["PRACTICE/COL/2026/03"]  # 60 days have not passed
    web.post(f"/api/accounts/{cid}/requests/possession/withdraw", json={"rev": q["rev"]})
    later(web, cid, 0, 2)
    u, q = step(web, cid, "possession")
    assert q["result"]["status"] == "pass", q["result"]
    q = signed(web, u, q, "APPROVE_REPO")
    assert result(web, u, q).json()["account"]["possession"]
    assert not later(web, cid, 1)["possession"]  # the dues were paid, so it goes back


@pytest.mark.parametrize("stopper,rule", [("help", "No request for help is open"), ("complaint", "No complaint is open"), ("promise", "No promise to pay is still running")])
def test_help_complaints_and_promises_stop_legal_steps(web, late, stopper, rule):  # noqa: F811
    cid = late(3)
    call(web, cid)
    u, q = step(web, cid, "notice")
    q = signed(web, u, q, "ISSUE_DEMAND_NOTICE")
    if stopper == "complaint":
        ask_service(web, cid, "complaint")
    else:
        call(web, cid, "In difficulty" if stopper == "help" else "Promised to pay")
    r = result(web, u, q)  # signed by two people, and still stopped at the last moment
    assert r.status_code == 409 and rc.WHY_STOPPED[rule] in r.json()["detail"] and account(web, cid)["notice_at"] is None
    as_(web, "vikram").post(u + "/withdraw", json={"rev": q["rev"]})
    u, q = step(web, cid, "notice")
    assert q["result"]["status"] == "blocked" and rule in q["result"]["hard"]
    assert as_(web, "nalini").post(u + "/decide", json={"action": "ISSUE_DEMAND_NOTICE", "rev": q["rev"], "reason": "x"}).status_code == 409


def test_asking_for_help_reaches_the_service_officer(web, late):  # noqa: F811
    cid = late(1)
    call(web, cid, "In difficulty")
    assert as_(web, "kavya").get(f"/api/accounts/{cid}").json()["waiting_for"] == ["service"]
    u, q = ask_service(web, cid, "emi")
    assert answer(web, u, q, "karthik", "REJECT_RESCHEDULE", "Income is steady")["state"] == "declined"
    assert not account(web, cid)["hardship"]  # it had its answer


def test_notice_needs_a_real_attempt_to_talk(web, late):  # noqa: F811
    cid = late(3)
    _, q = step(web, cid, "notice")
    assert "The customer was spoken to, or tried three times and visited" in q["result"]["hard"]
    call(web, cid, "Someone else answered")
    _, q = step(web, cid, "notice")
    assert q["result"]["status"] == "blocked"  # talking to someone else is not talking to the customer
    later_ = as_(web, "vikram").post(f"/api/accounts/{cid}/requests/notice/withdraw", json={"rev": q["rev"]})
    assert later_.status_code == 200


def test_early_notice_and_unsecured_loan(web, late):  # noqa: F811
    cid = late(2, "business")
    call(web, cid)
    u, q = step(web, cid, "notice")
    assert [i["circular"] for i in q["result"]["issues"]] == ["PRACTICE/COL/2026/07"]
    r = as_(web, "nalini").post(u + "/decide", json={"action": "ISSUE_NOTICE_13_2", "rev": q["rev"], "reason": "x"})
    assert r.status_code == 422 and "only for a loan on a property" in r.json()["detail"]
    _, q = step(web, cid, "possession")
    assert "There is something to take back" in q["result"]["hard"]


def test_no_circular_is_never_a_pass(web, late, monkeypatch):  # noqa: F811
    cid = late(6)
    monkeypatch.setitem(local.PACK, "settlement", [])
    bridge._bridge.cache.clear()
    _, q = step(web, cid, "settle")
    assert q["result"]["status"] == "uncovered" and len(q["result"]["not_covered"]) == 3
    monkeypatch.undo()
    bridge._bridge.cache.clear()


def test_who_may_do_what(web, late):  # noqa: F811
    cid = late(3)
    call(web, cid)
    u, q = step(web, cid, "notice")
    for user in ("vikram", "karthik", "kavya", "meera", "suresh"):
        assert as_(web, user).post(u + "/decide", json={"action": "ISSUE_DEMAND_NOTICE", "rev": q["rev"], "reason": "x"}).status_code == 403
    assert as_(web, "nalini").post(u, json=q["data"]).status_code == 403
    assert as_(web, "kavya").post(u, json=q["data"]).status_code == 403
    assert web.post(u + "/withdraw", json={"rev": q["rev"]}).status_code == 403
    assert as_(web, "kavya").post(f"/api/accounts/{cid}/call", json={"hour": 11, "outcome": "No answer"}).status_code == 403
    q = answer(web, u, q, "nalini", "ISSUE_DEMAND_NOTICE", "x")
    assert as_(web, "nalini").post(u + "/decide", json={"action": "AGREE", "rev": q["rev"]}).status_code == 403  # nobody signs twice
    paid = paid_out(web, "car")
    assert as_(web, "vikram").post(f"/api/accounts/{paid}/requests/debit", json={}).status_code == 409  # nothing is overdue
    assert web.get("/api/audit").json()["valid"]
