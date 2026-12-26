"""The company's own data and backend: the files in company/, the four connections, and nothing made up in company mode."""
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from saarathi import company, service as sv
from saarathi import intelligence as brain
from saarathi.backend import Backend, BackendError, backend
from workflow import downstream

from .test_flow import as_, web  # noqa: F401
from .test_missing_tools import start

ROOT = Path(__file__).parents[2]


@pytest.fixture()
def folder(tmp_path, monkeypatch):
    """A company folder of its own, with the examples in it."""
    (tmp_path / "circulars").mkdir()
    for f in (ROOT / "company/examples").glob("*.csv"):
        (tmp_path / f.name).write_text(f.read_text())
    (tmp_path / "circulars/example-car-loans.txt").write_text((ROOT / "company/examples/circulars/example-car-loans.txt").read_text())
    (tmp_path / "connect.py").write_text((ROOT / "company/connect.py").read_text())
    monkeypatch.setattr(company, "FOLDER", tmp_path)
    monkeypatch.setattr(company, "_connect", None)
    return tmp_path


@pytest.fixture()
def linked(folder, monkeypatch):
    """The example backend, really answering, through Saarathi's own connection."""
    monkeypatch.setenv("SAARATHI_BACKEND_URL", "http://backend.test")
    monkeypatch.setenv("SAARATHI_BACKEND_KEY", "made-up-key")
    spec = importlib.util.spec_from_file_location("example_backend_test", ROOT / "company/example_backend.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    asked = []
    with TestClient(mod.app) as c:
        def handle(req):
            asked.append((req.method, req.url.path, req.content))
            r = c.request(req.method, req.url.path, content=req.content, headers={k: v for k, v in req.headers.items() if k in ("authorization", "content-type")})
            return httpx.Response(r.status_code, content=r.content)
        monkeypatch.setattr(Backend, "transport", httpx.MockTransport(handle))
        yield mod, asked


# ---------------------------------------------------------------- the files
def test_the_examples_are_right_and_cover_every_role(folder):
    p = company.people()
    assert {u["role"] for u in p.values()} == set(company.ROLES) and p["ravi"]["title"] == "Senior field officer" and company.rates()[0] == (300, 14)


@pytest.mark.parametrize("text,word", [("id,name\na,b", "must have role"), ("id,name,role\nasha,Asha,boss", "line 2: boss is not a role"), ("id,name,role\nasha,A,officer\nasha,B,credit", "line 3: the id asha is used twice"),
                                       ("id,name,role\nAsha Rao,A,officer", "small letters"), ("id,name,role\nasha,Asha,officer", "Each role needs")])
def test_a_wrong_people_file_says_the_line(folder, text, word):
    (folder / "people.csv").write_text(text)
    with pytest.raises(company.FileProblem, match=word):
        company.people()


def test_files_from_excel_are_read(folder):
    rows = "score_from;rate\r\n300;14\r\n750;9.5\r\n"
    for enc in ("utf-8-sig", "utf-16", "cp1252"):
        (folder / "rates.csv").write_bytes(rows.encode(enc))
        assert company.rates() == [(300, 14), (750, 9.5)]


def test_the_companys_rates_are_used(folder, monkeypatch):
    before = downstream.indicative_rate({"cibil_score": 760})
    monkeypatch.setattr(downstream, "RATES", company.rates())
    assert [downstream.indicative_rate({"cibil_score": x}) for x in (200, 699, 700, 760, 900)] == [14, 12, 10.5, 9.5, 9.5]
    monkeypatch.setattr(downstream, "RATES", [])
    assert downstream.indicative_rate({"cibil_score": 760}) == before


def test_customers_wait_for_consent_and_are_never_confirmed_by_the_file(web, folder):  # noqa: F811
    (folder / "customers.csv").write_text("customer_number,officer,loan,language,applicant_name,monthly_income,loan_amount\nT1,anitha,car,en,Asha Rao,95000,900000\nT2,anitha,spaceship,en,B C,1,1\nT3,karthik,car,en,B C,1,1\nT4,anitha,car,en,B C,lots,900000\n")
    from saarathi.app import USERS
    n, wrong = company.load_customers(USERS)
    assert n == 1 and [w.split(":")[0] for w in wrong] == ["customers.csv, line 3", "customers.csv, line 4", "customers.csv, line 5"]
    assert company.load_customers(USERS)[0] == 0  # never twice
    given = [x for x in as_(web, "anitha").get("/api/brought").json() if x["number"] == "T1"]
    assert [g["name"] for g in given] == ["Asha Rao"]
    u = f"/api/sessions/{given[0]['id']}"
    assert all(f["value"] is None for f in web.get(u).json()["fields"])  # nothing before consent
    d = web.post(u + "/consent", data={"agreed": "true", "method": "practice"}).json()
    got = {f["key"]: f for f in d["fields"] if f["value"] is not None}
    assert got["loan_amount"]["value"] == 900000 and all(f["state"] == "amber" for f in got.values())
    assert web.post(u + "/send").status_code == 409


async def test_circulars_go_in_once_and_say_what_is_wrong(folder, monkeypatch):
    sent = []

    async def call(user, method, path, **kw):
        sent.append((user["role"], path, kw["data"]))
        return httpx.Response(200, json={"files": [{"status": "INDEXED"}]})
    monkeypatch.setattr(brain, "call", call)
    monkeypatch.setattr(brain, "changed", lambda *a: None)
    import uuid
    (folder / "circulars/example-car-loans.txt").write_text(f"The minimum CIBIL score is 700. {uuid.uuid4()}")
    (folder / "circulars/extra.pdf").write_bytes(b"x")
    with (folder / "circulars.csv").open("a") as f:
        f.write('../people.csv,X/1,"Cars, new",no,\nexample-car-loans.txt,X/2,Rockets,no,\n')
    n, wrong = await company.load_circulars(company.people())
    assert n == 1 and sent == [("expert", "/ingest", {"circular_number": "EXAMPLE/CAR/2026/01", "department": "Cars, new", "access_tier": "general", "supersedes_circular": ""})]
    assert len(wrong) == 3 and "no file ../people.csv" in wrong[0] and "Rockets is not an area" in wrong[1] and "extra.pdf" in wrong[2]
    assert (await company.load_circulars(company.people()))[0] == 0 and len(sent) == 1


# ---------------------------------------------------------------- the backend
def test_without_a_backend_nothing_changes(web, folder):  # noqa: F811
    assert company.ready() == [] and web.get("/api/setup").json()["connected"] == []
    u = start(web, "car")
    assert web.post(u + "/find", json={"number": "C1001"}).status_code == 502


def test_a_customer_and_a_score_come_from_the_backend(web, linked):  # noqa: F811
    _, asked = linked
    u = start(web, "car")
    assert web.post(u + "/find", json={"number": "C9"}).status_code == 404
    r = web.post(u + "/find", json={"number": "C1001"}).json()
    f = {x["key"]: x for x in r["session"]["fields"]}
    assert f["applicant_name"]["value"] == "Asha Rao" and f["monthly_income"]["state"] == "amber"
    web.post(u + "/field", json={"key": "applicant_name", "value": "Asha Rao Menon"})
    web.post(u + "/find", json={"number": "C1001"})
    assert web.get(u).json()["fields"][0]["value"] == "Asha Rao Menon"  # what the officer confirmed stays
    assert web.post(u + "/bureau/fetch").json()["bureau"] == {"score": 782, "practice": False}
    assert web.post(u + "/find", json={"number": "../x"}).status_code == 422 and all(".." not in p for _, p, _ in asked)


@pytest.mark.parametrize("reply,word", [(httpx.Response(401), "did not accept the key"), (httpx.Response(500, text="secret stack trace"), "error 500"), (httpx.Response(200, text="<html>"), "expected form")])
def test_a_backend_in_trouble_is_said_plainly(linked, monkeypatch, reply, word):
    monkeypatch.setattr(Backend, "transport", httpx.MockTransport(lambda r: reply))
    with pytest.raises(BackendError, match=word) as e:
        backend.get("/x")
    assert "secret" not in str(e.value) and "made-up-key" not in str(e.value)


def test_a_mistake_in_connect_does_not_stop_saarathi(web, folder):  # noqa: F811
    (folder / "connect.py").write_text("def (")
    assert company.ready() == [] and web.get("/api/setup").status_code == 200
    rows = {r["what"]: r for r in as_(web, "meera").get("/api/ready").json()}
    assert rows["Your backend"]["ok"] is False and "SyntaxError" in rows["Your backend"]["says"]


async def test_money_is_sent_once_and_recorded_only_after(web, linked, monkeypatch):  # noqa: F811
    mod, asked = linked
    done, notes = [], {}
    monkeypatch.setattr(sv, "release", lambda user, cid, part=None, dry=False: 5000 if dry else done.append(cid) or 5000)
    monkeypatch.setattr(sv, "_case", lambda cid: ({"stage_meta": {}}, {"loan": "car", "fields": {"applicant_name": {"value": "Asha Rao"}}}))
    monkeypatch.setattr(sv.sm, "set_meta", lambda cid, d: notes.update(d))
    monkeypatch.setattr(sv.ledger, "append", lambda *a, **k: None)
    me = {"id": "suresh", "role": "cpc"}
    good, Backend.transport = Backend.transport, httpx.MockTransport(lambda r: httpx.Response(503))
    with pytest.raises(sv.Problem, match="not recorded as released"):
        await sv.pay(me, "CASE-T")
    assert not done and not notes
    Backend.transport = good
    await sv.pay(me, "CASE-T")
    first = notes["payout_ref"]
    await sv.pay(me, "CASE-T")
    assert notes["payout_ref"] == first == "EXAMPLE-00001" and len(mod.PAYOUTS) == 1 and list(mod.PAYOUTS) == ["CASE-T/full"]


def test_a_check_that_fails_never_reaches_the_payment_system(web, linked):  # noqa: F811
    from .test_missing_tools import ready
    _, asked = linked
    cid = ready(web)
    assert as_(web, "suresh").post(f"/api/cases/{cid}/release", json={}).status_code == 409
    assert not [p for _, p, _ in asked if p == "/payouts"]


@pytest.mark.parametrize("run,overdue,paid,missed,step", [(0, 0, 3, 0, (3, 0)), (0, 0, 2, 1, (2, 1)), (5, 2, 3, 3, (0, 1)), (5, 2, 6, 0, (1, 0)), (5, 0, 5, 0, None)])
async def test_emis_from_the_backend(monkeypatch, run, overdue, paid, missed, step):
    from saarathi import service_desk as d
    went = []

    async def move(user, cid, p, m):
        went.append((p, m))
    monkeypatch.setattr(d, "_account", lambda cid: ({"run": run, "overdue": overdue, "left": 40}, {}, {}))
    monkeypatch.setattr(d, "move_on", move)
    await d.from_backend({"id": "vikram"}, "C", {"paid": paid, "missed": missed})
    assert went == ([step] if step else [])


async def test_emis_that_do_not_fit_are_not_guessed(monkeypatch):
    from saarathi import service_desk as d
    monkeypatch.setattr(d, "_account", lambda cid: ({"run": 5, "overdue": 2, "left": 40}, {}, {}))
    for bad in ({"paid": 1, "missed": 0}, {"paid": 4, "missed": 1}, {"paid": 99, "missed": 0}, {"paid": "x"}, None):
        with pytest.raises(sv.Problem):
            await d.from_backend({"id": "vikram"}, "C", bad)


# ---------------------------------------------------------------- company mode
def test_nothing_made_up_in_company_mode(web, monkeypatch):  # noqa: F811
    u = start(web, "car")
    monkeypatch.setenv("SAARATHI_MODE", "company")
    monkeypatch.setenv("POLICY_MODE", "practice")
    assert web.get("/api/setup").json()["own"] and brain.mode() == "built_in"
    for method, path in (("GET", u + "/practice"), ("POST", u + "/practice-paper"), ("POST", u + "/practice-set"), ("POST", "/api/cases/X/practice-papers"), ("GET", "/api/cases/X/checks/kyc/practice"), ("POST", "/api/accounts/X/months"), ("POST", "/api/dealers/X/days"), ("GET", "/api/projects/X/practice/loan")):
        assert web.request(method, path, json={} if method == "POST" else None).status_code == 403, path
    s = web.post("/api/sessions", json={"language": "en", "loan": "car"}).json()
    c = f"/api/sessions/{s['id']}/consent"
    assert web.post(c, data={"agreed": "true", "method": "practice"}).status_code == 409 and web.post(c, data={"agreed": "true", "method": "signed"}).status_code == 200
    rows = {r["what"]: r for r in web.get("/api/ready").json()}
    assert rows["Passwords"]["ok"] is False


def test_the_companys_records_are_kept_apart():
    def path(mode):
        return subprocess.run([sys.executable, "-c", "from config.settings import settings; print(settings.db_path)"], cwd=ROOT, env=os.environ | {"SAARATHI_MODE": mode, "SF_DB_PATH": "data/saarathi.db"}, capture_output=True, text=True).stdout.strip()
    assert path("company").endswith("company.db") and path("practice").endswith("saarathi.db")
    ignored = subprocess.run(["git", "check-ignore", "company/people.csv", "company/customers.csv", "company/circulars/a.pdf", "data/company.db", ".env"], cwd=ROOT, capture_output=True, text=True).stdout.split()
    assert len(ignored) == 5


def test_guides_for_an_assistant_are_right():
    guide = (ROOT / "docs/BUILD_ON_IT.md").read_text()
    from saarathi.loans import LOANS
    assert all(f"`{k}`" in guide for k in LOANS) and all(a in guide for a in brain.AREAS) and all(f"`{r}`" in guide for r in company.ROLES)
    assert "#[[file:CLAUDE.md]]" in (ROOT / ".kiro/steering/saarathi.md").read_text()
    out = subprocess.run([sys.executable, "run.py", "--help"], cwd=ROOT, capture_output=True, text=True).stdout
    for word in ("check", "company", "practice", "load", "backend", "test"):
        assert f"run.py {word}" in out and f"run.py {word}" in guide
