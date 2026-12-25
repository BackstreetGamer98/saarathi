"""No circular is never a pass, and the policy screens stay behind sign-in. No Docker needed."""
import pytest

import engine.policy_bridge as bridge
from saarathi import intelligence as brain, service as sv
from saarathi.loans import CHECKS, LOANS
from policy_brain import local
from tests.saarathi.test_flow import as_, sent, talk, web  # noqa: F401


NEEDS = LOANS["cv"].variants["Used"].needs


@pytest.fixture()
def pack(monkeypatch):
    def use(**domains):
        monkeypatch.setattr(local, "PACK", domains)
        bridge.get_bridge().cache.clear()
    yield use
    monkeypatch.undo()
    bridge.get_bridge().cache.clear()


def test_no_circular_needs_two_people(web, pack):
    pack()
    u, _ = talk(web, "en")
    e = web.post(u + "/field", json={"key": "loan_amount", "value": 1000000}).json()["eligibility"]
    assert e["status"] == "uncovered" and e["not_covered"] == [CHECKS[k][0] for k in NEEDS]
    cid = web.post(u + "/send").json()["case_id"]
    v = f"/api/cases/{cid}/checks/kyc"
    k = web.post(v, json=web.get(v + "/practice").json()).json()["checks"][0]
    assert k["result"]["status"] == "uncovered"  # the same goes for the identity check
    assert web.post(v + "/decide", json={"action": "APPROVE_AS_APPLIED", "rev": k["rev"], "reason": "Seen the papers"}).status_code == 200
    assert as_(web, "meera").post(v + "/decide", json={"action": "AGREE", "rev": k["rev"]}).status_code == 200
    c = as_(web, "karthik").get(f"/api/cases/{cid}").json()
    assert all(a["outside_policy"] for a in c["actions"] if a["kind"] != "reject")
    d = {"action": "APPROVE_AS_APPLIED", "version": c["version"]}
    assert web.post(f"/api/cases/{cid}/decide", json=d).status_code == 422  # a reason is needed
    c = web.post(f"/api/cases/{cid}/decide", json=d | {"reason": "Known customer"}).json()
    assert c["stage"] == "senior" and "sanction" not in c  # one signature is not enough
    c = as_(web, "meera").post(f"/api/cases/{cid}/decide", json=d | {"version": c["version"], "reason": "Agreed"}).json()
    assert c["stage"] == "terms" and c["first_signature"]["by"] == "karthik"


def test_one_missing_limit_is_named(web, pack):
    pack(**local.PACK | {"commercial_vehicle_used": [c for c in local.PACK["commercial_vehicle_used"] if not c["id"].endswith("/03")]})
    u, _ = talk(web, "en")
    e = web.post(u + "/field", json={"key": "loan_amount", "value": 1000000}).json()["eligibility"]
    assert e["status"] == "uncovered" and e["not_covered"] == ["Loan period"]


@pytest.mark.parametrize("cid", ["DEFAULT/GENERIC/A1", "DEFAULT/CREDIT/A1", "FALLBACK/LOCAL/BASELINE"])
def test_default_limits_are_not_circulars(cid):
    p = {"policies_against": [{"circular_id": cid, "hard_caps": dict.fromkeys(CHECKS, 50)}]}
    assert len(sv.not_covered(p, NEEDS)) == 5


def test_replaced_circular_does_not_count():
    rule = {"circular_id": "A/B/2026/1", "hard_caps": dict.fromkeys(CHECKS, 50)}
    assert not sv.not_covered({"policies_against": [rule]}, NEEDS) and len(sv.not_covered({"policies_against": [rule | {"superseded": True}]}, NEEDS)) == 5


def test_policy_screens_need_the_right_person(web):
    web.cookies.clear()
    assert web.get("/api/brain/circulars").status_code == 401 and web.post("/api/brain/ask", json={"question": "LTV"}).status_code == 401
    for user in ("anitha", "karthik", "meera", "suresh"):
        as_(web, user)
        assert web.get("/api/brain/review").status_code == 403
        assert web.post("/api/brain/rule", json={"question": "xxxxx", "rule": "x" * 12, "circular": "A/B/1", "area": "LAP"}).status_code == 403
        assert web.post("/api/brain/answer", json={"ticket": "x", "approve": False}).status_code == 403
    cid, _ = sent(web, loan=1350000)
    c = as_(web, "lakshmi").get(f"/api/cases/{cid}").json()
    assert web.post(f"/api/cases/{cid}/decide", json={"action": "APPROVE_AS_APPLIED", "version": c["version"]}).status_code == 403  # writes rules, never approves loans
    r = web.get("/api/brain/circulars")
    assert r.status_code == 503 and "Docker" in r.json()["detail"]


def test_which_rules_are_used(monkeypatch, tmp_path):
    monkeypatch.setattr(brain, "KEYS", tmp_path / "k.env")
    monkeypatch.setenv("POLICY_MODE", "auto")
    assert brain.mode() == "practice"
    brain.make_keys(brain.KEYS)
    first = brain.KEYS.read_text()
    brain.make_keys(brain.KEYS)
    assert brain.KEYS.read_text() == first and brain.KEYS.stat().st_mode & 0o77 == 0 and len(set(brain.keys().values())) == 4
    assert brain.mode() == "built_in"  # never slips back to practice rules once it is set up
    monkeypatch.setenv("POLICY_MODE", "something")
    with pytest.raises(RuntimeError):
        brain.mode()
