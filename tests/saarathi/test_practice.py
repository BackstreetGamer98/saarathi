"""The made-up customers, the Today page and the panel for other systems."""
import asyncio

import httpx
import pytest

from saarathi import app as kapp
from saarathi import practice
from saarathi.app import USERS

from .test_flow import as_, web  # noqa: F401


@pytest.fixture(scope="module")
def full(web):  # noqa: F811
    said = []

    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=kapp.app), base_url="http://testserver", timeout=60) as c:
            return await practice.fill(c, said.append), await practice.fill(c, said.append)
    first, again = asyncio.run(go())
    assert first == len(practice.CASES) and again == 0 and not [x for x in said if "stopped" in x], said  # none stops early, and none is added twice
    return web


def test_everyone_has_work_and_a_full_page(full):
    for u in USERS.values():
        as_(full, u["id"])
        items, b = full.get("/api/today").json()["items"], full.get("/api/today/board").json()
        assert items or u["role"] == "expert", u["id"]  # questions for the expert need the policy service
        assert len(b["cards"]) == 3 and b["latest"] and all(c["label"] and c["value"] and c["sub"] or c["value"] == "–" for c in b["cards"])
        assert not {r["id"] for r in b["rows"]} & {i["id"] for i in items}


def test_the_made_up_customers_went_through_the_rules(full):
    d = as_(full, "karthik").get("/api/overview").json()["cases"]
    bad = next(c for c in d if c["name"] == "Joseph Antony")
    assert bad["policy"] == "documents" and next(c for c in d if c["name"] == "Latha Mahesh")["stage"] == "senior"
    assert full.get("/api/audit").json()["valid"] is True


def test_only_listed_systems_may_show_saarathi(web, monkeypatch):  # noqa: F811
    assert web.get("/panel").headers["content-security-policy"] == "frame-ancestors 'self'"
    monkeypatch.setattr(kapp, "PLUGIN_SITES", ["https://loans.example.com"])
    for page in ("/panel", "/desk", "/api/setup"):
        assert web.get(page).headers["content-security-policy"] == "frame-ancestors 'self' https://loans.example.com"
    assert "access-control-allow-origin" not in web.get("/api/setup", headers={"Origin": "https://loans.example.com"}).headers  # the other page itself never reads Saarathi


def test_board_needs_a_person(web):  # noqa: F811
    web.cookies.clear()
    assert web.get("/api/today/board").status_code == 401
