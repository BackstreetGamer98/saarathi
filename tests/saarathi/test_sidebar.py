"""The sidebar inside other applications: what it knows about a customer, and the guide's understanding of their screens."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from .test_flow import as_, form, web  # noqa: F401
from .test_missing_tools import start

ROOT = Path(__file__).parents[2]


@pytest.mark.skipif(not shutil.which("node"), reason="Node is not on this computer")
def test_the_guide_understands_other_screens():
    r = subprocess.run(["node", str(ROOT / "tests/saarathi/assist.test.mjs")], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr


def test_a_new_customer_is_offered_before_the_loan_is_sent(web):  # noqa: F811
    u = start(web, "home")
    sid = u.split("/")[-1]
    web.post(u + "/field", json={"key": "applicant_name", "value": "Asha Rao"})
    web.post(u + "/paper", files={"paper": ("slip.txt", b"Salary Slip\nEmployee Name: Asha Rao\nNet Pay: 88,000")})
    me = web.get("/api/plugin/people").json()[0]
    assert (me["id"], me["name"], me["open"], me["to"]) == (sid, "Asha Rao", True, f"/field#{sid}")
    rows = {r["key"]: r for r in web.get(f"/api/plugin/sessions/{sid}").json()["rows"]}
    assert rows["applicant_name"]["sure"] and rows["monthly_income"]["value"] == "88000" and not rows["monthly_income"]["sure"]  # read, but not confirmed
    assert sid not in [p["id"] for p in as_(web, "karthik").get("/api/plugin/people").json()]
    assert web.get(f"/api/plugin/sessions/{sid}").status_code == 403


def test_details_typed_in_the_other_system_come_in_unconfirmed(web):  # noqa: F811
    as_(web, "anitha")
    s = web.post("/api/sessions", json={"language": "en", "loan": "home"}).json()
    u = f"/api/sessions/{s['id']}"
    assert web.post(u + "/from-page", json={"values": {"applicant_name": "Asha Rao"}}).status_code == 409  # consent first
    web.post(u + "/consent", data={"agreed": "true", "method": "practice"})
    web.post(u + "/field", json={"key": "applicant_name", "value": "Asha Rao"})
    r = web.post(u + "/from-page", json={"values": {"applicant_name": "Somebody Else", "loan_amount": "45,00,000", "age_years": "banana", "pan": "ABCPN1234F"}}).json()
    assert r["filled"] == ["Loan needed"]
    f = {x["key"]: x for x in web.get(u).json()["fields"]}
    assert f["applicant_name"]["value"] == "Asha Rao" and f["loan_amount"]["value"] == 4500000 and f["loan_amount"]["state"] == "amber" and f["age_years"]["value"] is None


def test_after_sending_the_guide_follows_the_case(web):  # noqa: F811
    u, _ = form(web, "car")
    cid = web.post(u + "/send").json()["case_id"]
    got = web.get(f"/api/plugin/sessions/{u.split('/')[-1]}").json()
    assert got["id"] == cid and all(r["sure"] for r in got["rows"]) and {r["key"]: r["value"] for r in got["rows"]}["case_id"] == cid


def test_the_part_on_other_pages_never_clicks_or_saves():
    code = (ROOT / "web/plugin.js").read_text()
    assert not re.search(r"\.(click|submit|requestSubmit)\(", code) and "'password'" in code and "fetch(" not in code
    assert "frame-ancestors" in (ROOT / "saarathi/app.py").read_text()


def test_a_changed_picture_or_style_is_seen_at_once(web):  # noqa: F811
    for f in ("logo.svg", "tab.svg", "saarathi.css", "saarathi.js"):
        r = web.get(f"/web/{f}")
        assert r.status_code == 200 and r.headers["cache-control"] == "no-cache"
        assert web.get(f"/web/{f}", headers={"If-None-Match": r.headers["etag"]}).status_code == 304
    for page in (ROOT / "web").glob("*.html"):
        assert "icon.svg" not in page.read_text()


# ---------------------------------------------------------------- every person can work in the sidebar
def pages():
    """Who may open each page, read from the screens themselves."""
    out = {}
    for f in (ROOT / "web").glob("*.js"):
        m = re.search(r"await header\((\[[^\]]*\])?\)", f.read_text())
        if m:
            out["/" + f.stem] = re.findall(r"'(\w+)'", m.group(1) or "")
    return out


def test_everyone_can_choose_and_open_what_is_offered(web):  # noqa: F811
    from saarathi.app import USERS

    from .test_missing_tools import ready
    u, _ = form(web, "home")
    web.post(u + "/send")
    ready(web)
    may, look = pages(), {"/desk": "/api/cases/", "/field": "/api/cases/", "/checks": "/api/cases/", "/look": "/api/cases/", "/accounts": "/api/accounts/", "/projects": "/api/projects/", "/dealers": "/api/dealers/", "/requests": "/api/requests/"}
    assert may["/look"] == [] and "credit" in may["/desk"]
    for who in USERS.values():
        as_(web, who["id"])
        got, items = web.get("/api/plugin/people").json(), web.get("/api/today").json()["items"]
        assert [p["id"] for p in got if p["do"] and not p["open"]] == list(dict.fromkeys(i["id"] for i in items)), who["id"]  # their own work comes first
        assert not items or got[0]["do"]
        rows = got[:25] + web.get("/api/today/board").json()["rows"]
        assert rows, who["id"]
        for p in rows:
            page, _, rest = p["to"].partition("#")
            assert not may[page] or who["role"] in may[page], (who["id"], p)
            if page in look and not rest.startswith("S-"):
                assert web.get(look[page] + rest.split("/")[0]).status_code == 200, (who["id"], p)


def test_each_person_keeps_their_own_customer():
    """Switching person in the sidebar must never leave the customer of the person before."""
    for f in (ROOT / "web").glob("*.js"):
        assert "sessionStorage.who" not in f.read_text(), f.name
    assert "`who.${me?.id}`" in (ROOT / "web/saarathi.js").read_text()


# ---------------------------------------------------------------- filling the other system, for every role
def role_rows():
    """The details of every kind of work, as entry.py gives them, with a made-up answer in each."""
    from saarathi import dealers as dl
    from saarathi import entry as e
    from saarathi import projects as pj
    from saarathi import property as pr
    from saarathi import recovery, servicing
    R, out = e._row, {}

    def add(key, c, more=()):
        k = {"fields": [{"key": f[0], "label": f[1], "kind": f[2], "options": list(f[3])} for f in c.fields], "actions": [{"name": a[0], "label": a[1], "kind": a[2]} for a in c.actions]}
        given = {f["key"]: "2026-12-01" if f["kind"] == "date" else (f["options"] or ["7"])[0] for f in k["fields"]}
        out[key] = e._fields(k, given, True, key) + e._answer(k, {"action": k["actions"][0]["name"], "reason": "because"}, True) + list(more)
    base = [R("balance", "Loan balance now", 1, "money"), R("overdue", "Overdue amount", 1, "money"), R("days_late", "Days late", 1)]
    for c in pr.CHECKS.values():
        add(c.key, c)
    for c in (servicing.KINDS | recovery.STEPS).values():
        add("customer_kyc" if c.key == "kyc" else c.key, c, base)
    for c in (*pj.KINDS.values(), *dl.KINDS.values()):
        if c.key in ("loan", "payment", "limit", "advance"):
            add("project_loan" if c.key == "loan" else c.key, c)
    out["decision"] = [R("result", "Decision", "Approved", means="approve"), R("approved_amount", "Amount approved", 5, "money"), R("approved_months", "Months approved", 60), R("rate", "Interest rate approved (%)", 9), R("reason", "Reason for the decision", "x")]
    out["second"] = [R("first_by", "First signed by", "K")] + out["decision"]
    out["work"] = [R("stage", "Building stage", "Walls"), R("work.done", "Work done (%)", 50), R("work.visited", "Date of the site visit", "2026-12-01", "date")]
    out["call"] = [R("call.outcome", "Outcome of the call", "Promised to pay", "choice"), R("call.hour", "Hour of the call", 17), R("call.on", "Date of the call", "2026-12-01", "date")] + base
    return {"rows": out, "menu": {k: e._words(k) for k in e.MENU}, "names": {k: e._names(k) for k in e.MENU}}


@pytest.mark.skipif(not shutil.which("node"), reason="Node is not on this computer")
def test_the_guide_finds_its_way_in_every_department():
    r = subprocess.run(["node", str(ROOT / "tests/saarathi/roles.test.mjs")], input=json.dumps(role_rows()), capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr


def jobs(web, who, cid):  # noqa: F811
    r = as_(web, who).get(f"/api/plugin/work/{cid}")
    assert r.status_code == 200, r.text
    return {j["key"]: j | {"v": {x["key"]: x for x in j["rows"]}} for j in r.json()["jobs"]}


def test_a_decision_is_given_only_after_that_person_made_it(web):  # noqa: F811
    from .test_missing_tools import ready
    cid = ready(web)
    d = jobs(web, "karthik", cid)["decision"]
    assert d["do"] and not d["ready"] and d["v"]["result"] == {"key": "result", "label": "Decision", "value": "", "sure": True, "own": True, "wait": True}
    assert jobs(web, "meera", cid) == {} and set(jobs(web, "anitha", cid)) == {"application", "kyc"}  # each person has only their own
    c = as_(web, "karthik").get(f"/api/cases/{cid}").json()
    assert web.post(f"/api/cases/{cid}/decide", json={"action": "APPROVE_AS_APPLIED", "version": c["version"], "reason": "Papers seen"}).status_code == 200
    d = jobs(web, "karthik", cid)["decision"]
    assert not d["do"] and d["ready"] and d["v"]["result"]["means"] == "approve" and d["v"]["approved_amount"]["value"] == str(int(c["asked"]["amount"]))
    assert cid in [p["id"] for p in web.get("/api/plugin/people").json() if p["did"]]


def test_one_signature_is_never_given_as_an_approval():
    from saarathi import entry
    k = {"actions": [{"name": "OK", "label": "Accept the offer", "kind": "approve"}]}
    row = entry._answer(k, {"state": "first", "action": "OK", "reason": "x"}, True)[0]
    assert row["means"] == "refer" and "must also sign" in row["value"]


def test_other_peoples_records_stay_closed(web):  # noqa: F811
    assert as_(web, "kavya").get("/api/plugin/work/questions").status_code == 403
    assert web.get("/api/plugin/work/P-NOTHING").status_code == 403
    assert web.get("/api/plugin/work/anything").status_code == 404


def test_the_page_and_its_sidebar_know_each_other_by_a_key():
    """Safari says a message came from another window after a real click in the sidebar, so `e.source` must never decide."""
    plugin, shared, panel = ((ROOT / "web" / f).read_text() for f in ("plugin.js", "saarathi.js", "panel.js"))
    for code in (plugin, shared, panel):
        assert not re.search(r"e\.source\s*[!=]==?", code)
    assert "crypto.getRandomValues" in plugin and "e.origin === base && e.data?.saarathi && e.data.pass === pass" in plugin
    assert "e.origin === HOST" in shared and "e.data.pass === PASS" in shared and "if (!fromPage(e)) return;" in panel


def test_choosing_a_person_in_the_sidebar_shows_only_the_people():
    """The other system is already open beside it, so the links to the practice systems belong on the full first page only."""
    page = (ROOT / "web/index.html").read_text()
    lead = page[page.index('<section class="lead">'):page.index("</section>")]
    assert "/demo/new" in lead and "/demo/old" in lead and page.count('href="/demo/') == 2
    assert ".beside .door .lead{display:none}" in page and 'class="back" href="/panel"' in page
