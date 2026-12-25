"""After the loan: the account, the five requests, and who must agree."""
import datetime

import httpx
import pytest

import engine.policy_bridge as bridge
from saarathi import service_desk, servicing as se
from saarathi.english import INDIC
from saarathi.languages import LANGS, SERVICE_TERMS
from saarathi.loans import CHECKS, LOANS
from policy_brain import local
from registry.app_manifest_engine import get_app
from tests.saarathi.test_flow import as_, clear, form, pay_in_stages, web  # noqa: F401
from tests.saarathi.test_property import approved

day = lambda ago=0: (datetime.date.today() - datetime.timedelta(days=ago)).isoformat()


def paid_out(web, loan="home", lang="en", papers=True, **change):
    u, _ = form(web, loan, lang, **change)
    cid = web.post(u + "/send").json()["case_id"]
    clear(web, cid)
    approved(web, cid)
    clear(web, cid, before=False)
    if web.get(f"/api/cases/{cid}").json()["parts"]:
        pay_in_stages(web, cid)
    else:
        assert as_(web, "suresh").post(f"/api/cases/{cid}/release").json()["stage"] == "released"
    if papers:  # the RC, sale deed and so on came in on time
        for p in as_(web, "suresh").get(f"/api/accounts/{cid}").json()["account"]["after"]:
            assert web.post(f"/api/accounts/{cid}/after", json={"key": p["key"], "got": True}).status_code == 200
    return cid


def later(web, cid, paid=0, missed=0):
    r = as_(web, "kavya").post(f"/api/accounts/{cid}/months", json={"paid": paid, "missed": missed})
    assert r.status_code == 200, r.text
    return r.json()["account"]


def ask(web, cid, kind, **change):
    as_(web, "kavya")
    u = f"/api/accounts/{cid}/requests/{kind}"
    r = web.post(u, json=web.get(u + "/practice").json() | change)
    assert r.status_code == 200, r.text
    return u, now(r.json(), kind)


now = lambda view, kind: next(q for q in view["requests"] if q["kind"] == kind)


def answer(web, u, q, user, action, reason="", value=None):
    r = as_(web, user).post(u + "/decide", json={"action": action, "rev": q["rev"], "reason": reason, "value": value})
    assert r.status_code == 200, r.text
    return now(r.json(), q["kind"])


# ---------------------------------------------------------------- the sums
def test_emi_and_balance_are_right():
    assert se.emi(1_000_000, 12, 12) == 88849  # the standard formula, rounded up to a rupee
    acc = se.open_account("x", 1_000_000, 12, 12, True)
    se.advance(acc, 1, 0)
    assert round(acc["balance"]) == 1_000_000 + 10_000 - 88849 and acc["left"] == 11 and acc["clean"] == 1
    se.advance(acc, 11, 0)
    assert acc["state"] == "finished" and acc["balance"] == 0


def test_missed_months_add_interest_and_break_the_record():
    acc = se.open_account("x", 1_000_000, 12, 24, True)
    se.advance(acc, 5, 0)
    before = acc["balance"]
    se.advance(acc, 0, 2)
    assert acc["overdue"] == 2 and acc["clean"] == 0 and round(acc["balance"]) == round(before * 1.01 ** 2)
    se.advance(acc, 1, 0)
    assert acc["overdue"] == 0 and acc["clean"] == 1


def test_offers_add_up():
    acc = se.open_account("x", 1_000_000, 12, 60, False)
    caps = {"max_close_charge_fixed_pct": 3, "max_close_charge_floating_pct": 0}
    o = se.offer(se.KINDS["close"], {"waiver": 25}, acc, caps)
    assert (o["charge"], o["tax"], o["total"]) == (22500, 4050, 1_026_550)
    assert se.offer(se.KINDS["close"], {"waiver": 0}, acc | {"floating": True}, caps)["total"] == 1_000_000
    assert se.offer(se.KINDS["close"], {"waiver": 0}, acc, {}) is None  # no circular, no made-up charge
    o = se.offer(se.KINDS["emi"], {"extra": 12}, acc, {})
    assert o["emi"] == se.emi(1_000_000, 12, 72) < acc["emi"] and o["more"] == o["emi"] * 72 - acc["emi"] * 60
    o = se.offer(se.KINDS["rate"], {"cut": 1, "wants": "To finish sooner"}, acc, {})
    left = 1_000_000.0
    for _ in range(58):
        left = left * (1 + 11 / 1200) - acc["emi"]
    last = left * (1 + 11 / 1200)
    assert 0 < last < acc["emi"]  # 58 full EMIs and a smaller last one
    assert o["emi"] == acc["emi"] and o["left"] == 59 and o["less"] == round(acc["emi"] * 2 - last)


# ---------------------------------------------------------------- where it comes from
def test_requests_come_from_decision_command():
    for k in se.KINDS.values():
        assert {n for n, _, _ in k.actions} <= {a.name for a in get_app(k.app).candidate_actions} and get_app(k.app).cluster in ("Servicing", "Credit")
        assert set(k.needs) <= set(CHECKS)


def test_words_exist_in_every_language():
    for kind in se.TALKS:
        assert set(SERVICE_TERMS[kind]) == set(LANGS)
        import re
        assert len({frozenset(re.findall(r"{(\w+)}", t)) for t in SERVICE_TERMS[kind].values()}) == 1  # no figure is left out of a translation


@pytest.mark.parametrize("loan", list(LOANS))
def test_every_loan_gets_an_account_and_can_be_closed(web, loan):  # noqa: F811
    cid = paid_out(web, loan, **({"loan_amount": 1350000} if loan == "cv" else {}))
    a = as_(web, "kavya").get(f"/api/accounts/{cid}").json()["account"]
    assert a["floating"] == (LOANS[loan].group == "Sundaram Home Finance") and a["state"] == "open"
    later(web, cid, 12)
    u, q = ask(web, cid, "close")
    assert q["result"]["status"] == "pass", q["result"]
    q = answer(web, u, q, "kavya", "ISSUE_QUOTE_STANDARD")
    assert q["state"] == "approved" and q["offer"]["charge_pct"] == (0 if a["floating"] else 3)
    pay = {"rev": q["rev"], "amount": q["offer"]["total"]}
    assert as_(web, "suresh").post(f"/api/accounts/{cid}/close", json=pay).status_code == 409  # the customer hasn't agreed
    q = now(as_(web, "kavya").post(u + "/answer", json={"rev": q["rev"], "agreed": True}).json(), "close")
    pay["rev"] = q["rev"]
    assert web.post(f"/api/accounts/{cid}/close", json=pay).status_code == 403
    assert as_(web, "suresh").post(f"/api/accounts/{cid}/close", json=pay | {"amount": pay["amount"] - 1}).status_code == 422
    v = web.post(f"/api/accounts/{cid}/close", json=pay).json()
    assert v["account"]["state"] == "closed" and v["account"]["balance"] == 0 and v["account"]["return_by"] == day(-30) and v["waiting_for"] == ["cpc"]
    for i in v["closing"]:
        v = web.post(f"/api/accounts/{cid}/papers", json={"item": i["item"], "done": True}).json()
    assert v["waiting_for"] == [] and web.get("/api/audit").json()["valid"]


@pytest.fixture(scope="module")
def home(web):  # noqa: F811
    cid = paid_out(web, lang="te")
    later(web, cid, 30)
    return cid


@pytest.fixture()
def clean(web, home):  # noqa: F811
    yield home
    for q in as_(web, "kavya").get(f"/api/accounts/{home}").json()["requests"]:  # leave nothing open for the next test
        if q["state"] == "first":
            q = answer(web, f"/api/accounts/{home}/requests/{q['kind']}", q, "meera", "SEND_BACK", "x")
            as_(web, "kavya")
        if q["state"] in service_desk.OPEN:
            assert web.post(f"/api/accounts/{home}/requests/{q['kind']}/withdraw", json={"rev": q["rev"]}).status_code == 200


# ---------------------------------------------------------------- EMI and rate
def test_emi_change_needs_the_manager_and_the_customer(web):  # noqa: F811
    cid = paid_out(web, "affordable", "ta")
    old = later(web, cid, 14, 1)
    u, q = ask(web, cid, "emi")
    assert q["result"]["status"] == "pass" and q["turn"] == "credit"
    assert as_(web, "kavya").post(u + "/decide", json={"action": "APPROVE_RESCHEDULE", "rev": q["rev"]}).status_code == 403
    q = answer(web, u, q, "karthik", "APPROVE_RESCHEDULE")
    v = as_(web, "kavya").get(f"/api/accounts/{cid}").json()
    assert v["account"]["emi"] == old["emi"]  # nothing changes before the customer says yes
    words = now(v, "emi")["words"]
    assert INDIC.search(words["ta"]) and not INDIC.search(words["en"]) and "more than before" in words["en"]
    a = web.post(u + "/answer", json={"rev": q["rev"], "agreed": True}).json()["account"]
    assert a["emi"] == q["offer"]["emi"] < old["emi"] and a["left"] == old["left"] + 12 and a["overdue"] == 0 and a["changes"] == 1 and a["clean"] == 0


def test_customer_can_say_no(web, clean):  # noqa: F811
    before = as_(web, "kavya").get(f"/api/accounts/{clean}").json()["account"]
    u, q = ask(web, clean, "rate")
    q = answer(web, u, q, "karthik", "APPROVE_ROI_RESET")
    v = as_(web, "kavya").post(u + "/answer", json={"rev": q["rev"], "agreed": False}).json()
    assert now(v, "rate")["state"] == "refused" and v["account"] == before


def test_rate_cut_changes_the_account(web):  # noqa: F811
    cid = paid_out(web, "plot", "hi")
    old = later(web, cid, 26)
    u, q = ask(web, cid, "rate", wants="To finish sooner")
    q = answer(web, u, q, "karthik", "APPROVE_PARTIAL_RESET", "Half for now", 0.25)
    a = as_(web, "kavya").post(u + "/answer", json={"rev": q["rev"], "agreed": True}).json()["account"]
    assert a["rate"] == round(old["rate"] - 0.25, 2) and a["emi"] == old["emi"] and a["left"] < old["left"]


@pytest.mark.parametrize("kind,change,action,what,circular", [
    ("rate", {"score": 740}, "APPROVE_ROI_RESET", "Credit score", "PRACTICE/RR/2026/01"),
    ("rate", {"cut": 1.5}, "APPROVE_ROI_RESET", "Cut in the interest rate", "PRACTICE/RR/2026/03"),
    ("emi", {"extra": 72}, "APPROVE_RESCHEDULE", "Loan period", "PRACTICE/HL/2026/02"),  # past 25 years: the loan's own limit still counts
    ("complaint", {"since": day(8)}, "RESOLVE_AS_PER_POLICY", "Days the complaint has been open", "PRACTICE/GR/2026/01"),
])
def test_a_broken_limit_needs_the_senior_head(web, clean, kind, change, action, what, circular):  # noqa: F811
    u, q = ask(web, clean, kind, **change)
    assert (what, circular) in [(i["what"], i["circular"]) for i in q["result"]["issues"]], q["result"]
    first = "karthik" if kind != "complaint" else "kavya"
    assert as_(web, first).post(u + "/decide", json={"action": action, "rev": q["rev"]}).status_code == 422  # a reason is needed
    q = answer(web, u, q, first, action, "Long record with us")
    assert q["state"] == "first" and q["turn"] == "senior"
    assert as_(web, first).post(u + "/decide", json={"action": "AGREE", "rev": q["rev"]}).status_code == 403
    q = answer(web, u, q, "meera", "AGREE")
    assert q["second"] == "meera" and q["state"] == ("done" if kind == "complaint" else "approved")


def test_smaller_figure_can_bring_it_inside_policy(web, clean):  # noqa: F811
    u, q = ask(web, clean, "rate", cut=1.5)
    assert as_(web, "karthik").post(u + "/decide", json={"action": "APPROVE_PARTIAL_RESET", "rev": q["rev"], "reason": "x", "value": 2}).status_code == 422
    q = answer(web, u, q, "karthik", "APPROVE_PARTIAL_RESET", "One point is the limit", 1)
    assert q["state"] == "approved" and q["offer"]["old_rate"] - q["offer"]["rate"] == pytest.approx(1)


def test_late_payer_and_second_change(web):  # noqa: F811
    cid = paid_out(web, "improve")
    later(web, cid, 6, 3)
    _, q = ask(web, cid, "emi")
    assert [i["what"] for i in q["result"]["issues"]] == ["Days past due"]
    u, q = ask(web, cid, "emi", proof="No")
    assert q["result"]["status"] == "blocked"
    r = as_(web, "karthik").post(u + "/decide", json={"action": "APPROVE_RESCHEDULE", "rev": q["rev"], "reason": "Please"})
    assert r.status_code == 409 and "Papers show" in r.json()["detail"]  # no signature gets past a basic rule


def test_fixed_loan_closed_too_soon_with_a_big_waiver(web):  # noqa: F811
    cid = paid_out(web, "car")
    later(web, cid, 3)
    u, q = ask(web, cid, "close", waiver=40)
    assert {i["circular"][-2:] for i in q["result"]["issues"]} == {"03", "05"}
    q = answer(web, u, q, "kavya", "ISSUE_QUOTE_WITH_WAIVER", "Selling the car", 20)
    assert q["state"] == "first" and [i["circular"][-2:] for i in q["outside"]["issues"]] == ["03"]  # 20% is allowed, 3 months is not
    q = answer(web, u, q, "meera", "SEND_BACK", "Ask them to wait")
    assert q["state"] == "waiting" and q["turn"] == "service"


# ---------------------------------------------------------------- complaints and KYC
def test_serious_complaints_always_need_two(web, clean):  # noqa: F811
    u, q = ask(web, clean, "complaint", regulator="Yes")
    assert answer(web, u, q, "kavya", "RESOLVE_AS_PER_POLICY", "Refunded")["state"] == "first"

    q = now(as_(web, "meera").get(f"/api/accounts/{clean}").json(), "complaint")
    assert "regulator" in q["why_two"] and answer(web, u, q, "meera", "AGREE")["state"] == "done"
    u, q = ask(web, clean, "complaint")
    assert as_(web, "kavya").post(u + "/decide", json={"action": "RESOLVE_AS_PER_POLICY", "rev": q["rev"]}).status_code == 422  # what will you tell them?
    assert answer(web, u, q, "kavya", "REJECT_COMPLAINT", "The charge was right")["state"] == "first"  # turning one down takes two


def test_goodwill(web, clean):  # noqa: F811
    u, q = ask(web, clean, "complaint", asked=9000)
    assert [i["what"] for i in q["result"]["issues"]] == ["Goodwill payment in rupees"]
    assert as_(web, "kavya").post(u + "/decide", json={"action": "RESOLVE_WITH_GOODWILL", "rev": q["rev"], "reason": "x", "value": 9500}).status_code == 422
    assert answer(web, u, q, "kavya", "RESOLVE_WITH_GOODWILL", "Sorry", 5000)["state"] == "done"


def test_kyc_blocks_and_frees_the_account(web):  # noqa: F811
    cid = paid_out(web, "lap")
    later(web, cid, 28)
    u, q = ask(web, cid, "kyc", risk="High")
    assert [i["what"] for i in q["result"]["issues"]] == ["Days the KYC is overdue"]  # 28 months, with 2 years allowed
    assert ask(web, cid, "kyc")[1]["result"]["status"] == "pass"  # low risk: 10 years
    u, q = ask(web, cid, "kyc", valid="No")
    assert as_(web, "kavya").post(u + "/decide", json={"action": "ACCEPT_REFRESH", "rev": q["rev"], "reason": "x"}).status_code == 409
    q = answer(web, u, q, "kavya", "BLOCK_ACCOUNT", "Will not give a paper")
    assert q["state"] == "first" and answer(web, u, q, "meera", "AGREE")["state"] == "declined"
    _, r = ask(web, cid, "rate")
    assert r["result"]["status"] == "blocked"
    assert ask(web, cid, "complaint")[1]["state"] == "checked"  # a complaint is never blocked
    u, q = ask(web, cid, "kyc")
    answer(web, u, q, "kavya", "ACCEPT_REFRESH")
    a = web.get(f"/api/accounts/{cid}").json()["account"]
    assert not a["blocked"] and a["kyc_at"] == 28


# ---------------------------------------------------------------- the safety rules
def test_no_circular_is_never_a_pass(web, clean, monkeypatch):  # noqa: F811
    monkeypatch.setitem(local.PACK, "rate_reset", [c for c in local.PACK["rate_reset"] if not c["id"].endswith("/02")])
    monkeypatch.setitem(local.PACK, "foreclosure", [c for c in local.PACK["foreclosure"] if not c["id"].endswith("/01")])
    bridge._bridge.cache.clear()
    u, q = ask(web, clean, "rate")
    assert q["result"]["status"] == "uncovered" and q["result"]["not_covered"] == ["Months of payments on time"]
    q = answer(web, u, q, "karthik", "APPROVE_ROI_RESET", "Looked at the record")
    assert q["state"] == "first"
    monkeypatch.undo()
    bridge._bridge.cache.clear()
    r = as_(web, "meera").post(u + "/decide", json={"action": "AGREE", "rev": q["rev"]})
    assert r.status_code == 409 and now(web.get(f"/api/accounts/{clean}").json(), "rate")["state"] == "checked"


def test_closing_amount_is_not_guessed(web, clean, monkeypatch):  # noqa: F811
    def down(_):
        raise httpx.ConnectError("down")
    monkeypatch.setattr(bridge, "_bridge", bridge.PolicyBridge(transport=httpx.MockTransport(down)))
    u, q = ask(web, clean, "close")
    assert q["offer"] is None and q["result"]["status"] == "uncovered"
    r = as_(web, "kavya").post(u + "/decide", json={"action": "ISSUE_QUOTE_STANDARD", "rev": q["rev"], "reason": "x"})
    assert r.status_code == 409 and "can't be worked out" in r.json()["detail"]


def test_one_money_change_at_a_time(web, clean):  # noqa: F811
    u, q = ask(web, clean, "rate")
    assert web.post(f"/api/accounts/{clean}/requests/close", json={"why": "Own money", "waiver": 0}).status_code == 409
    assert web.post(f"/api/accounts/{clean}/months", json={"paid": 1, "missed": 0}).status_code == 409
    old = q["rev"]
    ask(web, clean, "rate", cut=0.75)
    assert as_(web, "karthik").post(u + "/decide", json={"action": "APPROVE_ROI_RESET", "rev": old}).status_code == 409  # it changed under them


def test_who_may_do_what(web, clean):  # noqa: F811
    for user in ("anitha", "lakshmi", "divya", "arjun"):
        assert as_(web, user).get(f"/api/accounts/{clean}").status_code == 403
    for user in ("karthik", "meera", "suresh"):
        assert as_(web, user).post(f"/api/accounts/{clean}/requests/kyc", json={}).status_code == 403
        assert web.post(f"/api/accounts/{clean}/months", json={"paid": 1, "missed": 0}).status_code == 403
    u, _ = form(web, "car")
    cid = web.post(u + "/send").json()["case_id"]
    assert as_(web, "kavya").get(f"/api/accounts/{cid}").status_code == 404  # not paid out
    ask(web, clean, "rate")
    assert next(x for x in as_(web, "karthik").get("/api/cases").json() if x["case_id"] == clean)["account_waiting_for"] == ["credit"]


@pytest.mark.parametrize("kind,change", [("close", {"waiver": 120}), ("close", {"why": "Fun"}), ("emi", {"extra": 0}), ("emi", {"extra": 2.5}), ("rate", {"cut": 0}), ("rate", {"score": 950}), ("rate", {"score": ""}),
                                         ("complaint", {"since": day(-1)}), ("complaint", {"what": " "}), ("kyc", {"risk": "None"})])
def test_wrong_details_are_refused(web, clean, kind, change):  # noqa: F811
    as_(web, "kavya")
    u = f"/api/accounts/{clean}/requests/{kind}"
    assert web.post(u, json=web.get(u + "/practice").json() | change).status_code == 422


def test_loan_paid_to_the_end(web):  # noqa: F811
    cid = paid_out(web, "wc")
    a = later(web, cid, 24)
    assert a["state"] == "finished" and a["return_by"] == day(-30)
    as_(web, "kavya")
    assert web.post(f"/api/accounts/{cid}/requests/rate", json={"cut": 1}).status_code == 409
    assert ask(web, cid, "complaint")[1]["state"] == "checked"
