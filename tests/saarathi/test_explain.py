"""Every record says in plain words what is happening, whose turn it is and what comes next."""
import json
import re

from saarathi.app import LEVELS, USERS
from saarathi.explain import numbers
from tests.saarathi.test_flow import as_, clear, form, identity, web  # noqa: F401
from tests.saarathi.test_missing_tools import own, ready
from tests.saarathi.test_property import approved
from tests.saarathi.test_servicing import later, paid_out


def tale(web, path, user="meera"):
    v = as_(web, user).get(path).json()
    s = v["story"]
    assert s["now"] and s["then"] and s["now"][-1] in ".!", s
    assert all(t["role"] in {u["role"] for u in USERS.values()} and t["do"] for t in s["turn"])
    assert not re.search(r"\b(FOIR|LTV|None)\b|_", json.dumps([s["now"], s["then"], [t["do"] for t in s["turn"]]])), s  # plain words only
    return v, s


def now(s):
    return next((x["label"] for x in s["steps"] if x["state"] == "now"), None)


def roles(s):
    return {t["role"] for t in s["turn"]}


def test_people_are_listed_from_the_field_officer_to_the_top(web):  # noqa: F811
    d = web.get("/api/setup").json()
    assert d["users"][0]["role"] == "officer" and d["users"][-1]["role"] == "senior"
    assert [u["level"] for u in d["users"]] == sorted(u["level"] for u in d["users"]) and {u["level"] for u in d["users"]} == {x["level"] for x in LEVELS}
    assert all(u["does"] for u in d["users"])


def test_the_story_follows_a_loan(web):  # noqa: F811
    u, _ = form(web, "home")
    cid = web.post(u + "/send").json()["case_id"]
    at = f"/api/cases/{cid}"
    _, s = tale(web, at)
    assert now(s) == "Checks" and roles(s) == {"officer", "legal", "technical"}
    clear(web, cid)
    v, s = tale(web, at)
    assert now(s) == "Decision" and roles(s) == {"credit"} and "inside every limit" in s["now"]
    assert all(n["ok"] for n in v["numbers"]) and {"ltv", "foir", "cibil_score"} <= {n["key"] for n in v["numbers"]}
    approved(web, cid)
    _, s = tale(web, at)
    assert now(s) in ("Terms explained", "Final check") and roles(s)


def test_outside_policy_names_the_problem_and_the_second_signature(web):  # noqa: F811
    cid = ready(web)
    own(web, cid, amount=900_000, months=96)
    v, s = tale(web, f"/api/cases/{cid}")
    assert now(s) == "Second signature" and roles(s) == {"senior"}
    own(web, cid, "meera", amount=900_000, months=96)
    v, _ = tale(web, f"/api/cases/{cid}")
    period = next(n for n in v["numbers"] if n["key"] == "tenure_years")
    assert period["actual"] == 8 and not period["ok"]  # the loan that was approved, not the one asked for


def test_a_loan_turned_down(web):  # noqa: F811
    cid = ready(web)
    c = as_(web, "karthik").get(f"/api/cases/{cid}").json()
    no = next(a["name"] for a in c["actions"] if a["kind"] == "reject")
    assert web.post(f"/api/cases/{cid}/decide", json={"action": no, "version": c["version"], "reason": "Income is not clear"}).status_code == 200
    _, s = tale(web, f"/api/cases/{cid}")
    assert "Income is not clear" in s["now"] and not s["turn"] and [x["label"] for x in s["steps"] if x["state"] == "stopped"] == ["Decision"]


def test_accounts_say_who_does_what(web):  # noqa: F811
    cid = paid_out(web, "car")
    v, s = tale(web, f"/api/accounts/{cid}", "karthik")
    assert "on time" in s["now"]
    for k in v["kinds"]:
        assert k["about"] and k["path"][0]["role"] == k["asker"] and k["role"] in [p["role"] for p in k["path"]], k["key"]
    later(web, cid, 0, 1)
    _, s = tale(web, f"/api/accounts/{cid}")
    assert "missed" in s["now"]


def test_the_first_page_counts_without_names(web):  # noqa: F811
    ready(web)
    web.cookies.clear()
    n = web.get("/api/waiting").json()
    assert n["credit"] >= 1 and all(isinstance(x, int) for x in n.values()) and set(n) <= {u["role"] for u in USERS.values()}


def test_numbers_use_the_strictest_limit():
    n = numbers({"foir": 52}, {"max_foir": 55})
    assert n[0]["ok"] and n[0]["says"] == "EMIs would take 52% of the monthly income."
    a = numbers({"months_paid": 10}, {"min_months_repaid": 6, "min_months_before_topup": 12})
    assert len(a) == 1 and a[0]["limit"] == 12 and not a[0]["ok"]
    assert numbers({}, {"max_foir": 55}) == [] and numbers({"foir": 40}, {}) == []


def test_a_transferred_loan_still_shows_the_mortgage(web):  # noqa: F811
    """The mortgage is registered after the earlier lender is paid, so the story must not say that nobody has anything to do."""
    cid = paid_out(web, "takeover")
    _, s = tale(web, f"/api/cases/{cid}")
    left = web.get(f"/api/cases/{cid}").json()["checks"]
    open_ = [k for k in left if k["key"] == "mortgage" and k["open"]]
    assert ("legal" in roles(s)) == bool(open_) and (not open_ or "mortgage" in s["now"])
