"""The credit note and its risk grade."""
import re
from pathlib import Path

from saarathi import intelligence
from saarathi import service as sv

from .test_documents import put, sign
from .test_flow import as_, form, web  # noqa: F401
from .test_missing_tools import ready

ROOT = Path(__file__).parents[2]


def note(web, cid, user="karthik"):  # noqa: F811
    r = as_(web, user).get(f"/api/cases/{cid}/credit-note")
    assert r.status_code == 200, r.text
    return r.json()


def proved(web, good=True):  # noqa: F811
    from .test_flow import clear
    u, _ = form(web, "home")
    web.post(u + f"/practice-set?good={str(good).lower()}")
    cid = web.post(u + "/send").json()["case_id"]
    clear(web, cid)
    return cid


def test_a_proved_loan_well_inside_is_an_a(web):  # noqa: F811
    cid = proved(web)
    n = note(web, cid)
    room = {x["key"]: x for x in as_(web, "karthik").get(f"/api/cases/{cid}").json()["numbers"]}
    close = room["ltv"]["limit"] - room["ltv"]["actual"] < 5 or room["foir"]["limit"] - room["foir"]["actual"] < 5
    assert n["grade"]["grade"] == ("B" if close else "A") and n["grade"]["good"] and not n["grade"]["outside"]
    assert not n["decided"] and not n["signed"] and not n["kept"] and n["ask"]["amount"] == 4500000 and n["ask"]["emi"] > 0
    ltv = next(r for r in n["policy"] if r["what"] == "Loan to value")
    assert ltv["circular"] == "PRACTICE/HL/2026/09" and ltv["paper"] == "75%" and "80%" in ltv["rule"]


def test_without_documents_it_is_never_an_a(web):  # noqa: F811
    g = note(web, ready(web))["grade"]
    assert g["grade"] in ("B", "C") and any("No documents" in x for x in g["care"])


def test_anything_outside_policy_is_a_d_with_the_reason(web):  # noqa: F811
    g = note(web, ready(web, loan_amount=1_190_000))["grade"]
    assert g["grade"] == "D" and any("%" in x for x in g["outside"])
    g = note(web, proved(web, good=False))["grade"]
    assert g["grade"] == "D" and any("encumbrance" in x.lower() for x in g["outside"]) and any("Failed EMIs" in x for x in g["care"])


def test_no_circulars_no_grade_and_a_missing_rule_is_a_d(web, monkeypatch):  # noqa: F811
    from saarathi import credit_note
    cid = ready(web)
    monkeypatch.setattr(sv, "not_covered", lambda policy, needs: ["Credit score"])
    assert note(web, cid)["grade"]["grade"] == "D"
    monkeypatch.undo()
    v = as_(web, "karthik").get(f"/api/cases/{cid}").json()
    v["session"]["eligibility"]["policy_source"] = "fallback"
    assert credit_note.grade(v)["grade"] == ""

    async def down(domain):
        raise intelligence.Refused("off", 503)
    monkeypatch.setattr(intelligence, "rules", down)
    put(web, cid, "anitha", "Credit report", "Credit score: 780")
    assert note(web, cid)["grade"]["grade"] == "D"  # documents that can't be compared are never a pass


def test_it_is_kept_as_it_stood_at_the_decision(web):  # noqa: F811
    cid = ready(web)
    put(web, cid, "anitha", "Credit report", "Credit score: 600")
    before = note(web, cid)
    sign(web, cid, "karthik", reason="Known customer")
    n = note(web, cid, "meera")
    assert not n["kept"] and [s["who"] for s in n["signed"]] == ["karthik"] and n["second"]
    sign(web, cid, "meera", reason="Agreed, strong record")
    put(web, cid, "anitha", "Credit report", "Credit score: 790", name="new.txt")  # what comes later does not change the note
    n = note(web, cid)
    assert n["kept"] and n["decided"] and n["result"] == "Approved" and n["grade"] == before["grade"] and len(n["documents"]) == 1
    assert [(s["who"], s["as"]) for s in n["signed"]] == [("karthik", "Credit manager"), ("meera", "Senior credit head")] and n["signed"][1]["reason"].endswith("strong record")
    assert n["terms"]["amount"]


def test_a_rejected_loan_has_one_too(web):  # noqa: F811
    cid = ready(web)
    sign(web, cid, "karthik", "REJECT", "Income not shown")
    n = note(web, cid)
    assert n["result"] == "Not approved" and n["terms"] is None and n["signed"][0]["reason"] == "Income not shown"


def test_who_may_read_it_and_asking(web):  # noqa: F811
    cid = ready(web)
    for u in ("anitha", "divya", "kavya"):
        assert as_(web, u).get(f"/api/cases/{cid}/credit-note").status_code == 403
    a = as_(web, "karthik").post("/api/questions", json={"kind": "case", "id": cid, "question": "How risky is this loan? What is the grade?"}).json()
    assert "Risk grade" in a["answer"] and "People decide" in a["answer"]


def test_nothing_decides_with_the_grade():
    for f in list((ROOT / "saarathi").glob("*.py")) + list((ROOT / "engine").glob("*.py")) + list((ROOT / "rl_core").glob("*.py")):
        if f.name in ("credit_note.py", "asking.py"):
            continue
        used = [x for x in f.read_text().splitlines() if re.search(r"\[.grade.\]|credit_note\.", x)]
        assert all(re.search(r"kept|credit_note\.(make|note|keep|grade)\(", x) for x in used), (f.name, used)
    code = (ROOT / "saarathi/service.py").read_text()
    assert "grade" not in code[code.index("def two_signatures"):code.index("async def eligibility")] and "grade" not in code[code.index("async def decide"):code.index("# ---------------------------------------------------------------- after approval")]
