import copy
import json
from pathlib import Path

import pytest

from saarathi.loans import CHECKS, FIELDS, LOANS, VEHICLES
from policy_brain import classifier, local
from policy_brain.ontology import ONTOLOGY as O, Ontology, branch
from tests.saarathi.test_flow import as_, sent, talk, web  # noqa: F401

DATA = json.loads((Path(local.__file__).parent / "taxonomy.json").read_text(encoding="utf-8"))
LOAN = {"ltv": 75.7, "foir": 40.0, "cibil_score": 742, "tenure_years": 4.0, "experience_years": 8}


def policy(*texts, title="Circular", side="against", **extra):
    rows = [{"circular_id": f"T/{i}", "title": title, "rule": t, "deviation_authority": classifier.detect_authority(t), "hard_caps": classifier.extract_hard_caps(t), **extra} for i, t in enumerate(texts)]
    return {"policies_against": rows if side == "against" else [], "policies_for": rows if side == "for" else []}


def test_taxonomy_matches_the_rest_of_saarathi():
    labels = lambda b: {O.label(c) for c in O.concepts if branch(c) == b}
    assert {c.split(".")[1]: O.label(c) for c in O.concepts if branch(c) == "detail"} == {k: f[0] for k, f in FIELDS.items()}
    assert set(VEHICLES) <= labels("vehicle") and all(O.find(p) for x in LOANS.values() for v in x.variants.values() for p in v.papers.papers.values())
    assert all(v.product in O.concepts for x in LOANS.values() for v in x.variants.values()) and set(CHECKS) <= set(O.limit_of)
    assert {k for k, _ in classifier._CAPS + classifier._LAP_SPLIT} == set(O.limit_of)  # every limit SF Intelligence can read has a place


@pytest.mark.parametrize("text,ids", [
    ("the LTV on used commercial vehicles", {"topic.ltv", "product.used_cv"}),
    ("Loan to value for all commercial vehicles", {"topic.ltv", "product.cv"}),
    ("Used commercial vehicle loan to value", {"product.used_cv", "topic.ltv"}),
    ("used and new commercial vehicles", {"product.cv"}),
    ("mini trucks", {"vehicle.mini_truck"}), ("Tippers and buses", {"vehicle.tipper", "vehicle.bus"}),
    ("Ask the HO", {"authority.ho"}), ("ho hum business", set()),
])
def test_same_thing_by_any_name(text, ids):
    assert set(O.find(text)) == ids


@pytest.mark.parametrize("break_it", [
    lambda d: d["concepts"].append({"id": "topic.ltv", "label": "Again"}),
    lambda d: d["concepts"].append({"id": "topic.x", "label": "X", "parent": "topic.gone"}),
    lambda d: d["concepts"].append({"id": "topic.x", "label": "X", "names": ["ltv"]}),
    lambda d: d["concepts"][0].update(parent="product.used_cv"),
    lambda d: d["facts"].append(["paper.rc", "worked_out_from", "topic.ltv"]),
])
def test_a_wrong_edit_is_caught(break_it):
    d = copy.deepcopy(DATA)
    break_it(d)
    with pytest.raises(ValueError):
        Ontology(d)


def test_every_practice_circular_is_sorted_and_every_fact_fits():
    m = O.map([local.evaluate("commercial_vehicle_used")])
    assert len(m["rules"]) == 7 and all(r["sorted"] for r in m["rules"])
    for a, rel, b in m["facts"]:
        r = O.relations[rel]
        assert branch(a) in r["from"] and branch(b) in r["to"]
    ltv = next(r["id"] for r in m["rules"] if r["circular"].endswith("/01"))
    assert {(ltv, "limits", "topic.ltv"), (ltv, "applies_to", "product.used_cv"), (ltv, "needs_approval_from", "authority.zcm")} <= set(m["facts"])
    by = {c["id"]: c["rules"] for c in m["concepts"]}
    assert ltv in by["vehicle.tipper"] and ltv in by["topic.amount"] and ltv not in by["product.new_cv"]


def test_which_loans_a_rule_is_for():
    p = policy("The tenure must not exceed 4 years for tippers.", "The tenure must not exceed 3 years for buses.",
               "The tenure must not exceed 6 years for heavy commercial vehicles.", "The tenure must not exceed 7 years for new commercial vehicles.")
    w = O.explain(p, LOAN, "Tipper")
    assert [r["circular"] for r in w["apply"]] == ["T/0", "T/2"] and [r["circular"] for r in w["other"]] == ["T/1", "T/3"]
    assert len(O.explain(p, LOAN, None)["unsure"]) == 3  # vehicle not known yet


def test_borrower_type_comes_from_years_in_business():
    p = policy("First-time operators must not exceed a tenure of 3 years.")
    assert O.explain(p, LOAN | {"experience_years": 1}, "Truck")["apply"]
    assert O.explain(p, LOAN, "Truck")["other"]
    assert O.explain(p, {}, "Truck")["unsure"]


def test_unknown_and_replaced_rules_are_shown_not_dropped():
    w = O.explain(policy("Parking within the yard is not permitted after dark."), LOAN, "Tipper")
    assert len(w["unsorted"]) == 1 and not w["apply"]
    w = O.explain(policy("The FOIR must not exceed 50% of income.", superseded=True, superseded_by="T/9"), LOAN, "Tipper")
    assert w["other"][0]["replaced_by"] == "T/9" and not w["apply"]


def test_a_limit_is_never_dropped_for_its_wording():
    hits = [{"text": "Site visit\nA site visit must not be more than 15 days old.", "circular_number": "A"}, {"text": "Valuation\nThe valuation report is mandatory for a home loan.", "circular_number": "B"}]
    _, against = classifier.classify_hits(hits, classifier._stems("valuation report"))
    assert [p["circular_id"] for p in against] == ["A", "B"] and against[0]["hard_caps"] == {"max_site_visit_days": 15}


def test_loan_size_is_not_a_cash_limit():
    text = "The maximum loan-to-value (LTV) ratio for home loans above Rs. 30 lakh and up to Rs. 75 lakh is 80% of the property value."
    assert classifier.extract_hard_caps(text) == {"max_ltv": 80}
    assert classifier.extract_hard_caps("Cash transactions above Rs. 10 lakh in a month must be reported.") == {"max_cash_txn_lakh": 10}


def test_case_shows_why(web):  # noqa: F811
    cid, _ = sent(web)
    e = as_(web, "karthik").get(f"/api/cases/{cid}").json()["session"]["eligibility"]
    row = next(r for r in e["why"]["apply"] if r["circular"].endswith("/01"))
    path = [p["label"] for p in row["path"]]
    assert path[0] in VEHICLES and path[1:] == ["Used commercial vehicle loan", "Loan to value, at most 75%", "Zonal Credit Manager"]
    assert [c["ok"] for c in row["checks"]] == [False]
    assert not e["why"]["unsorted"] and not e["why"]["unsure"]


def test_explaining_never_changes_the_decision(web, monkeypatch):  # noqa: F811
    _, s = talk(web, "en")
    before = {k: v for k, v in s["eligibility"].items() if k != "why"}
    monkeypatch.setattr(O, "explain", lambda *a: {})
    after = web.get(f"/api/sessions/{s['id']}").json()["eligibility"]
    assert before == {k: v for k, v in after.items() if k != "why"} and before["status"] == "approval"


def test_policy_map_needs_sign_in(web):  # noqa: F811
    web.cookies.clear()
    assert web.get("/api/policy-map").status_code == 401
    m = as_(web, "meera").get("/api/policy-map").json()
    assert len(m["rules"]) > 40 and all(r["sorted"] for r in m["rules"]) and m["policy_source"] == "circulars"
    assert web.get("/map").status_code == 200
