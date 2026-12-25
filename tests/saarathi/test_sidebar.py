"""The sidebar inside other applications: what it knows about a customer, and the guide's understanding of their screens."""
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
    assert {"id": sid, "name": "Asha Rao", "loan": "Home loan", "open": True} in web.get("/api/plugin/people").json()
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
