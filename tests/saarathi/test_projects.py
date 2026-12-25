"""Builder projects: checks, loan, payments as the work is done, stopping, and home loans for flats inside."""
import datetime

import pytest

import engine.policy_bridge as bridge
from saarathi import project_desk, projects as pj
from saarathi.loans import CHECKS
from policy_brain import local
from registry.app_manifest_engine import get_app
from tests.saarathi.test_flow import as_, clear, form, identity, web  # noqa: F401
from tests.saarathi.test_property import approved

day = lambda ago=0: (datetime.date.today() - datetime.timedelta(days=ago)).isoformat()


def new(web, flats=100):
    r = as_(web, "rohan").post("/api/projects", json={"name": "Sai Heights", "builder": "Sai Constructions", "city": "Coimbatore", "flats": flats})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def fill(web, pid, kind, **change):
    as_(web, "divya" if kind in pj.LEGAL else "rohan")
    r = web.post(f"/api/projects/{pid}/items/{kind}", json=web.get(f"/api/projects/{pid}/practice/{kind}").json() | change)
    assert r.status_code == 200, r.text
    return r.json()


def decide(web, pid, kind, user, action, reason="", value=None, want=200):
    p = as_(web, user).get(f"/api/projects/{pid}").json()
    r = web.post(f"/api/projects/{pid}/items/{kind}/decide", json={"action": action, "rev": p["rev"], "reason": reason, "value": value})
    assert r.status_code == want, r.text
    return r.json()


def work(web, pid, done, value=400_000_000, visited=None):
    return as_(web, "arjun").post(f"/api/projects/{pid}/work", json={"done": done, "value": value, "visited": visited or day()})


def release(web, pid):
    as_(web, "suresh")
    return web.post(f"/api/projects/{pid}/release", json={"rev": web.get(f"/api/projects/{pid}").json()["rev"]})


def legal(web, pid):
    for kind, action in (("title", "CLEAR_TITLE"), ("opinion", "ACCEPT_OPINION"), ("rera", "CONFIRM_COMPLIANT")):
        assert fill(web, pid, kind)["items"][kind]["result"]["status"] == "pass"
        assert decide(web, pid, kind, "divya", action)["items"][kind]["state"] == "cleared"


@pytest.fixture()
def running(web):  # noqa: F811
    """A project with a 30 crore loan and a third of the work done."""
    pid = new(web)
    legal(web, pid)
    assert fill(web, pid, "loan")["items"]["loan"]["result"]["status"] == "pass"
    assert decide(web, pid, "loan", "karthik", "APPROVE_AS_APPLIED")["limit"] == 300_000_000
    assert work(web, pid, 30).status_code == 200
    return pid


def test_it_comes_from_decision_command():
    theirs = {a.name for a in get_app("APF_TRANCHE").candidate_actions}
    assert {n for n, _, _ in pj.KINDS["payment"].actions} <= theirs
    assert all(set(k.needs) <= set(CHECKS) for k in pj.KINDS.values())
    assert not any(how == "conditions" for k in pj.KINDS.values() for _, _, how in k.actions)


def test_whole_project(web, running):  # noqa: F811
    paid = 0
    for done in (30, 65, 100):
        assert work(web, running, done, 100_000_000 + 5_000_000 * done).json()["waiting_for"] == ["projects"]
        p = fill(web, running, "payment")
        assert p["items"]["payment"]["result"]["status"] == "pass", p["items"]["payment"]["result"]
        paid += p["items"]["payment"]["data"]["amount"]
        assert paid == 3_000_000 * done  # never ahead of the work
        assert release(web, running).status_code == 409  # not approved yet
        decide(web, running, "payment", "karthik", "RELEASE_FULL_TRANCHE")
        p = release(web, running).json()
        assert p["released"] == paid and p["waiting_for"] == (["technical"] if done < 100 else [])
    assert p["state"] == "finished" and p["left"] == 0 and p["waiting_for"] == [] and web.get("/api/audit").json()["valid"]


def test_loan_needs_the_legal_checks_first(web):  # noqa: F811
    pid = new(web)
    p = fill(web, pid, "loan")
    assert "The title, legal opinion and RERA are cleared" in p["items"]["loan"]["result"]["hard"]
    decide(web, pid, "loan", "karthik", "APPROVE_AS_APPLIED", "x", want=409)
    legal(web, pid)
    decide(web, pid, "loan", "karthik", "APPROVE_AS_APPLIED", want=409)  # the result changed, so it is looked at again
    assert decide(web, pid, "loan", "karthik", "APPROVE_AS_APPLIED")["state"] == "approved"


@pytest.mark.parametrize("kind,change,circular", [
    ("loan", {"value": 400_000_000}, "01"), ("loan", {"done": 1}, "02"), ("payment", {"sold": 40}, "03"), ("payment", {"balance": 0, "coming": 100_000_000}, "04"),
])
def test_a_broken_limit_needs_the_senior_head(web, kind, change, circular):  # noqa: F811
    pid = new(web)
    legal(web, pid)
    if kind == "payment":
        fill(web, pid, "loan")
        decide(web, pid, "loan", "karthik", "APPROVE_AS_APPLIED")
        work(web, pid, 30)
    p = fill(web, pid, kind, **change)
    assert [i["circular"] for i in p["items"][kind]["result"]["issues"]] == [f"PRACTICE/BP/2026/{circular}"]
    yes = pj.KINDS[kind].actions[0][0]
    decide(web, pid, kind, "karthik", yes, want=422)
    assert decide(web, pid, kind, "karthik", yes, "Strong builder")["items"][kind]["state"] == "first"
    decide(web, pid, kind, "karthik", "AGREE", want=403)
    assert decide(web, pid, kind, "meera", "AGREE")["items"][kind]["state"] == "cleared"


def test_project_value_today_limits_the_payment(web, running):  # noqa: F811
    work(web, running, 30, 120_000_000)  # 9 crore would be 75% of what is there now
    p = fill(web, running, "payment")
    assert [i["circular"] for i in p["items"]["payment"]["result"]["issues"]] == ["PRACTICE/BP/2026/01"]
    p = decide(web, running, "payment", "karthik", "RELEASE_PARTIAL_TRANCHE", "Inside 60%", 70_000_000)
    assert p["items"]["payment"]["state"] == "cleared" and release(web, running).json()["released"] == 70_000_000


def test_never_ahead_of_the_work(web, running):  # noqa: F811
    p = fill(web, running, "payment", amount=90_000_001)
    assert p["items"]["payment"]["result"]["hard"] == ["The work done covers all the money paid out"]
    decide(web, running, "payment", "karthik", "RELEASE_FULL_TRANCHE", "Please", want=409)
    assert as_(web, "rohan").post(f"/api/projects/{running}/items/payment", json=p["items"]["payment"]["data"] | {"amount": 300_000_001}).status_code == 422


def test_work_must_be_seen_and_never_goes_backwards(web, running):  # noqa: F811
    assert work(web, running, 25).status_code == 422 and work(web, running, 101).status_code == 422
    r = work(web, running, 40, visited=day(16))
    assert r.status_code == 409 and "PRACTICE/TV/2026/02" in r.json()["detail"]
    assert as_(web, "rohan").post(f"/api/projects/{running}/work", json={}).status_code == 403


def test_rera_must_be_fresh(web, running):  # noqa: F811
    p = project_desk.load(running)
    p["items"]["rera"]["on"] = day(91)
    project_desk._save(p)
    p = fill(web, running, "payment")
    assert [i["circular"] for i in p["items"]["payment"]["result"]["issues"]] == ["PRACTICE/BP/2026/05"]
    fill(web, running, "rera")
    decide(web, running, "rera", "divya", "CONFIRM_COMPLIANT")
    decide(web, running, "payment", "karthik", "RELEASE_FULL_TRANCHE", want=409)  # looked at again, now fine
    assert decide(web, running, "payment", "karthik", "RELEASE_FULL_TRANCHE")["items"]["payment"]["state"] == "cleared"


def test_stopping_blocks_a_payment_that_was_already_signed(web, running):  # noqa: F811
    fill(web, running, "payment")
    decide(web, running, "payment", "karthik", "RELEASE_FULL_TRANCHE")
    assert as_(web, "arjun").post(f"/api/projects/{running}/stop", json={"reason": ""}).status_code == 422
    assert web.post(f"/api/projects/{running}/stop", json={"reason": "Cracks in the third floor"}).status_code == 200
    r = release(web, running)
    assert r.status_code == 409 and as_(web, "rohan").get(f"/api/projects/{running}").json()["released"] == 0
    decide(web, running, "payment", "karthik", "RELEASE_FULL_TRANCHE", "x", want=409)
    for user in ("rohan", "karthik", "arjun"):
        assert as_(web, user).post(f"/api/projects/{running}/restart", json={"reason": "Repaired"}).status_code == 403
    assert as_(web, "meera").post(f"/api/projects/{running}/restart", json={"reason": "Repaired and checked"}).status_code == 200


def test_rera_failing_stops_a_running_project(web, running):  # noqa: F811
    fill(web, running, "rera", complaints=4)
    p = decide(web, running, "rera", "divya", "BLOCK_PROJECT", "Registration cancelled")
    assert p["stopped"]["reason"] == "Registration cancelled" and p["state"] == "approved"
    assert as_(web, "meera").post(f"/api/projects/{running}/restart", json={"reason": "x"}).status_code == 409  # RERA first


def test_who_may_do_what(web, running):  # noqa: F811
    for user in ("anitha", "kavya", "vikram", "lakshmi"):
        assert as_(web, user).get("/api/projects").status_code == 403
    assert as_(web, "karthik").post("/api/projects", json={}).status_code == 403
    assert as_(web, "divya").post(f"/api/projects/{running}/items/payment", json={}).status_code == 403
    assert as_(web, "rohan").post(f"/api/projects/{running}/items/title", json={}).status_code == 403
    p = fill(web, running, "payment")
    old = p["rev"]
    fill(web, running, "payment", amount=1_000_000)
    r = as_(web, "karthik").post(f"/api/projects/{running}/items/payment/decide", json={"action": "RELEASE_FULL_TRANCHE", "rev": old})
    assert r.status_code == 409  # it changed under them
    assert as_(web, "rohan").post("/api/projects", json={"name": "X Y", "builder": "B", "city": "C", "flats": 0}).status_code == 422


def test_no_circular_is_never_a_pass(web, running, monkeypatch):  # noqa: F811
    monkeypatch.setitem(local.PACK, "builder_project", [c for c in local.PACK["builder_project"] if not c["id"].endswith("/03")])
    bridge._bridge.cache.clear()
    p = fill(web, running, "payment")
    assert p["items"]["payment"]["result"]["status"] == "uncovered" and p["items"]["payment"]["result"]["not_covered"] == ["Flats sold"]
    assert decide(web, running, "payment", "karthik", "RELEASE_FULL_TRANCHE", "Counted them")["items"]["payment"]["state"] == "first"
    monkeypatch.undo()
    bridge._bridge.cache.clear()
    decide(web, running, "payment", "meera", "AGREE", want=409)


def test_builder_can_be_turned_down_and_people_still_buy(web):  # noqa: F811
    pid = new(web)
    legal(web, pid)
    fill(web, pid, "loan")
    p = decide(web, pid, "loan", "karthik", "REJECT", "We don't fund this builder")
    assert p["state"] == "new" and next(x for x in web.get("/api/projects").json() if x["id"] == pid)["ready"]


# ---------------------------------------------------------------- home loans for flats inside
def flat(web, loan="home"):
    u, _ = form(web, loan)
    cid = web.post(u + "/send").json()["case_id"]
    identity(web, cid)
    return cid


def test_home_loan_uses_the_project_and_is_paid_with_the_building(web, running):  # noqa: F811
    cid = flat(web)
    assert as_(web, "arjun").post(f"/api/cases/{cid}/project", json={"project": running}).status_code == 403
    c = as_(web, "divya").post(f"/api/cases/{cid}/project", json={"project": running}).json()
    assert c["project"] == "Sai Heights" and c["checks_left"] == ["Valuation"] and not c["can_link"]
    assert as_(web, "rohan").get(f"/api/projects/{running}").json()["homes"][0]["case_id"] == cid
    clear_left(web, cid)
    approved(web, cid)
    clear(web, cid, before=False)
    parts = as_(web, "suresh").get(f"/api/cases/{cid}").json()["parts"]
    assert [p["ready"] for p in parts] == [True, False, False, False]  # 30% of the building is up
    assert as_(web, "arjun").post(f"/api/cases/{cid}/work", json={"part": 0, "done": 100, "visited": day()}).status_code == 409
    pay = lambda i: as_(web, "suresh").post(f"/api/cases/{cid}/release?part={i}")
    assert pay(0).json()["stage"] == "building" and pay(1).status_code == 409
    assert work(web, running, 100).status_code == 200
    as_(web, "arjun").post(f"/api/projects/{running}/stop", json={"reason": "Court order"})
    r = pay(1)
    assert r.status_code == 409 and "Sai Heights" in r.json()["detail"]
    as_(web, "meera").post(f"/api/projects/{running}/restart", json={"reason": "Order lifted"})
    for i in (1, 2, 3):
        r = pay(i)
    assert r.json()["stage"] == "released"


def clear_left(web, cid):
    u = f"/api/cases/{cid}/checks/valuation"
    as_(web, "arjun")
    k = next(k for k in web.post(u, json=web.get(u + "/practice").json()).json()["checks"] if k["key"] == "valuation")
    assert web.post(u + "/decide", json={"action": "ACCEPT_VALUATION", "rev": k["rev"]}).status_code == 200


def test_stopped_project_blocks_approval_but_not_a_no(web, running):  # noqa: F811
    cid = flat(web, "affordable")
    as_(web, "divya").post(f"/api/cases/{cid}/project", json={"project": running})
    clear_left(web, cid)
    as_(web, "rohan").post(f"/api/projects/{running}/stop", json={"reason": "Work has halted"})
    c = as_(web, "karthik").get(f"/api/cases/{cid}").json()
    say = lambda a: web.post(f"/api/cases/{cid}/decide", json={"action": a, "version": c["version"], "reason": "x"})
    assert say("APPROVE_AS_APPLIED").status_code == 409 and say("REJECT").json()["stage"] == "rejected"


def test_only_checked_projects_and_the_right_loans(web, running):  # noqa: F811
    cid = flat(web)
    unchecked = new(web)
    assert as_(web, "divya").post(f"/api/cases/{cid}/project", json={"project": unchecked}).status_code == 409
    assert as_(web, "divya").post(f"/api/cases/{cid}/project", json={"project": "P-NONE"}).status_code == 404
    plot = flat(web, "plot")
    assert as_(web, "divya").post(f"/api/cases/{plot}/project", json={"project": running}).status_code == 409


def test_old_opinion_is_not_waved_through(web, running):  # noqa: F811
    p = project_desk.load(running)
    p["items"]["opinion"]["data"]["dated"] = day(70)
    project_desk._save(p)
    cid = flat(web)
    c = as_(web, "divya").post(f"/api/cases/{cid}/project", json={"project": running}).json()
    k = next(k for k in c["checks"] if k["key"] == "opinion")
    assert k["state"] == "checked" and k["result"]["issues"][0]["circular"] == "PRACTICE/LT/2026/04"
