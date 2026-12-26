"""Putting in any file: what it is, what was read, and that nothing is saved until a person agrees."""
import csv
import io
import shutil

import httpx
import pytest

from saarathi import company, inbox
from saarathi import intelligence as brain
from saarathi.documents import Unreadable, make_pdf, tesseract
from workflow import downstream

from . import inbox_samples as S
from .test_company import folder  # noqa: F401
from .test_flow import as_, web  # noqa: F401

U = {u["id"]: u for u in ({"id": "asha", "name": "Asha Menon", "role": "officer"}, {"id": "ravi", "name": "Ravi Kumar", "role": "officer"})}
photo = pytest.mark.skipif(not tesseract(), reason="Tesseract is not on this computer")


# ---------------------------------------------------------------- reading
def test_a_list_from_excel_in_the_companys_own_words():
    r = inbox.look("leads.xlsx", S.CUSTOMERS_XLSX, U)
    assert r["kind"] == "customers" and len(r["rows"]) == 3
    assert r["rows"][0] == {"customer_number": "C1001", "applicant_name": "Asha Rao", "loan": "home", "loan_amount": "3500000", "tenure_months": "240", "monthly_income": "95000", "existing_emi": "8000", "officer": "asha", "language": "en"}
    assert [(x["loan"], x["loan_amount"], x["existing_emi"], x["officer"]) for x in r["rows"][1:]] == [("car", "950000", "0", "ravi"), ("lap", "2500000", "", "")]  # "Nil" is zero, a dash is not known
    assert {"Mobile No", "PAN"} <= set(r["left_out"]) and not any(x in str(r) for x in ("9876543210", "ABCPR1234F"))


def test_a_printed_list_in_a_pdf_over_two_pages():
    r = inbox.look("leads.pdf", S.CUSTOMERS_PDF, U)
    assert [(x["customer_number"], x["applicant_name"], x["loan"], x["loan_amount"], x["monthly_income"]) for x in r["rows"]] == [
        ("K101", "Ramesh Naidu", "tractor", "650000", "45000"), ("K102", "Priya Devi", "home", "", "80000"), ("K103", "Kavin Raj", "car", "800000", "60000")]  # an empty cell stays empty and moves nothing


def test_a_line_that_does_not_fit_is_told_not_guessed():
    lines = S.page([("Customer Name", "Loan Amount", "Income")], (20, 16, 10)) + ["Priya Devi          8,00,000        60,000", "Kavin Raj, 9,00,000 and 70,000   see note"]
    r = inbox.look("x.pdf", make_pdf([lines + S.page([("Asha Rao", "7,00,000", "50,000")], (20, 16, 10))]), U)
    assert [x["applicant_name"] for x in r["rows"]] == ["Priya Devi", "Asha Rao"] and "Kavin Raj, 9,00,000" in r["problems"][0]


def test_staff_a_form_and_rates():
    r = inbox.look("staff.docx", S.STAFF_DOCX, U)
    assert [(x["id"], x["role"]) for x in r["rows"]] == [("sundar", "credit"), ("meena", "officer"), ("sundar2", "legal"), ("gopal", "")]  # a role it does not know is left for a person
    r = inbox.look("form.docx", S.FORM_DOCX, U)
    assert r["rows"] == [{"applicant_name": "Kavya Raman", "loan": "plot", "loan_amount": "1800000", "tenure_months": "180", "monthly_income": "62000", "officer": "", "language": "en"}]
    assert inbox.look("r.pdf", S.RATES_PDF, U)["rows"][1] == {"score_from": "650", "rate": "12.25"}


@pytest.mark.parametrize("name,data", [("c.pdf", S.CIRCULAR_PDF), ("c.docx", S.CIRCULAR_DOCX), ("c.txt", "\n".join(S.CIRCULAR).encode()), ("c.md", "\n".join(S.CIRCULAR).encode()), pytest.param("c.jpg", S.CIRCULAR_PHOTO, marks=photo)])
def test_a_circular_in_any_form(name, data):
    r = inbox.look(name, data, U)
    assert (r["kind"], r["number"], r["area"]) == ("circular", "HO/CREDIT/2026/14", "Cars, used") and r["photo"] is (name == "c.jpg")
    assert [(x["what"], x["value"]) for x in r["limits"]] == [("Loan to value", "at most 75%"), ("Share of income going to EMIs", "at most 50%"), ("Credit score", "at least 720"), ("Loan period", "at most 5 years")]
    assert "ratio for used cars is 75% of the valuation" in r["text"]  # a sentence broken over two lines is whole again


@photo
def test_a_photo_says_that_it_must_be_compared():
    r = inbox.look("rates.jpg", S.RATES_PHOTO, U)
    assert r["photo"] and [x["rate"] for x in r["rows"]] == ["14.00", "12.25", "9.50"]


def test_other_forms_and_languages():
    assert inbox.look("a.json", b'{"leads": [{"customer name": "Asha Rao", "loan amount": 500000}, {"customer name": "B Rao", "loan amount": 600000}]}', U)["rows"][1]["loan_amount"] == "600000"
    rows = inbox.look("a.csv", "Customer Name;Loan Amount\nஆஷா ராவ்;5 lakh\nरमेश;6 lakh\n".encode("utf-16"), U)["rows"]
    assert [r["applicant_name"] for r in rows] == ["ஆஷா ராவ்", "रमेश"] and rows[0]["loan_amount"] == "500000"


def test_what_does_not_belong_here_and_what_can_not_be_read():
    r = inbox.look("slip.pdf", S.SLIP_PDF, U)
    assert r["kind"] == "paper" and "salary slip" in r["say"] and "90,000" not in str(r)
    assert inbox.look("note.txt", b"Remember to buy milk and call the plumber about the kitchen tap today.", U)["kind"] == ""
    for name, data in (("a.exe", b"MZ"), ("a.doc", b"x"), ("a.xlsx", b"not a workbook"), ("a.pdf", b"%PDF-broken"), ("a.docx", b""), ("a.json", b"{"), ("a.txt", b"   "), ("a.jpg", b"xx")):
        with pytest.raises(Unreadable):
            inbox.look(name, data, U)
    with pytest.raises(Unreadable, match="No table"):
        inbox.look("note.txt", b"Remember to buy milk and call the plumber about the kitchen tap today.", U, "rates")


# ---------------------------------------------------------------- agreeing and saving
@pytest.fixture()
def own(web, folder, monkeypatch):  # noqa: F811
    """Company mode with a company folder of its own; the people and rates are put back afterwards."""
    from saarathi.app import USERS
    was, rates = dict(USERS), list(downstream.RATES)
    shutil.copytree(company.ROOT / "company/examples", folder / "examples")
    for f in ("customers.csv", "circulars.csv"):
        (folder / f).write_text((folder / f).read_text().split("\n", 1)[0] + "\n")
    monkeypatch.setenv("SAARATHI_MODE", "company")
    yield folder
    USERS.clear()
    USERS.update(was)
    downstream.RATES[:] = rates


def send(web, name, data, **more):  # noqa: F811
    return web.post("/api/inbox/look", files={"file": (name, data)}, data=more)


def lines(path):
    return list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8-sig"))))


def test_nothing_is_saved_by_looking_and_only_two_roles_may(web, own):  # noqa: F811
    before = {p: p.read_bytes() for p in own.glob("*.csv")}
    as_(web, "lakshmi")
    assert send(web, "leads.xlsx", S.CUSTOMERS_XLSX).json()["kind"] == "customers" and {p: p.read_bytes() for p in own.glob("*.csv")} == before
    for who in ("anitha", "karthik", "suresh"):
        assert send(as_(web, who), "leads.xlsx", S.CUSTOMERS_XLSX).status_code == 403
        assert web.post("/api/inbox/save", json={"kind": "rates", "rows": [{"score_from": "300", "rate": "1"}]}).status_code == 403


def test_not_while_the_customers_are_made_up(web, own, monkeypatch):  # noqa: F811
    monkeypatch.setenv("SAARATHI_MODE", "practice")
    assert send(as_(web, "meera"), "r.pdf", S.RATES_PDF).status_code == 409 and web.post("/api/inbox/save", json={"kind": "rates", "rows": []}).status_code == 409


def test_customers_go_to_their_officer_once_every_line_is_right(web, own):  # noqa: F811
    rows = send(as_(web, "meera"), "leads.xlsx", S.CUSTOMERS_XLSX).json()["rows"]
    for r in rows:
        r["customer_number"] += "-INBOX"
        r["officer"] = "" if r["applicant_name"] == "Lakshmi Devi" else "anitha"
    bad = web.post("/api/inbox/save", json={"kind": "customers", "rows": rows}).json()
    assert [w["row"] for w in bad["wrong"]] == [2] and not lines(own / "customers.csv")  # all or nothing
    rows[2]["officer"] = "anitha"
    assert "3 customers given" in web.post("/api/inbox/save", json={"kind": "customers", "rows": rows}).json()["say"]
    assert "3 were already there" in web.post("/api/inbox/save", json={"kind": "customers", "rows": rows}).json()["say"] and len(lines(own / "customers.csv")) == 3
    got = [x for x in as_(web, "anitha").get("/api/brought").json() if x["number"].endswith("-INBOX")]
    assert len(got) == 3 and all(f["value"] is None for f in web.get(f"/api/sessions/{got[0]['id']}").json()["fields"])  # consent still comes first


def test_staff_replace_the_examples_and_nobody_is_forgotten(web, own):  # noqa: F811
    rows = send(as_(web, "meera"), "staff.docx", S.STAFF_DOCX).json()["rows"]
    r = web.post("/api/inbox/save", json={"kind": "people", "rows": rows})
    assert r.status_code == 422 and "Choose a role for Gopal" in r.json()["detail"]
    r = web.post("/api/inbox/save", json={"kind": "people", "rows": rows[:3]}).json()
    assert "3 people saved" in r["say"] and "senior credit head" in r["say"]
    names = [x["name"] for x in lines(own / "people.csv")]
    assert "Sundar Rajan" in names and "Asha Menon" not in names and "(nobody yet) Senior credit head" in names
    assert {u["role"] for u in company.people().values()} == set(company.ROLES)
    now = web.get("/api/setup").json()["users"]
    assert "sundar" in [u["id"] for u in now]  # at once, without a restart
    as_(web, "senior_nobody")
    web.post("/api/inbox/save", json={"kind": "people", "rows": [{"id": "priya", "name": "Priya Nair", "role": "senior"}]})
    assert "(nobody yet) Senior credit head" not in [x["name"] for x in lines(own / "people.csv")]


def test_customers_are_not_lost_when_their_officer_leaves(web, own):  # noqa: F811
    from saarathi import store
    from saarathi.app import USERS
    s = store.create("gone", "en", "car")
    store.save(s | {"brought": {"applicant_name": "Asha Rao"}})
    assert "1 customers of an officer" in inbox.save_people([{"id": "meena", "name": "Meena K", "role": "officer"}], USERS)
    assert store.load(s["id"])["officer"] in USERS and [x["id"] for x in as_(web, store.load(s["id"])["officer"]).get("/api/brought").json()].count(s["id"]) == 1


def test_a_wrong_save_leaves_the_file_as_it_was(web, own):  # noqa: F811
    was = {f: (own / f).read_bytes() for f in ("rates.csv", "people.csv")}
    as_(web, "meera")
    assert web.post("/api/inbox/save", json={"kind": "rates", "rows": [{"score_from": "300", "rate": "900"}]}).status_code == 422
    assert web.post("/api/inbox/save", json={"kind": "people", "rows": [{"id": "x y", "name": "X", "role": "officer"}]}).status_code == 422
    assert {f: (own / f).read_bytes() for f in was} == was
    assert web.post("/api/inbox/save", json={"kind": "rates", "rows": [{"score_from": "300", "rate": "13"}, {"score_from": "700", "rate": "9"}]}).status_code == 200
    assert downstream.indicative_rate({"cibil_score": 710}) == 9


def test_a_circular_is_used_only_with_its_number_and_area(web, own, monkeypatch):  # noqa: F811
    sent, answer = [], [{"status": "INDEXED"}]

    async def call(user, method, path, **kw):
        sent.append((kw["data"]["circular_number"], kw["data"]["department"], kw["files"]["files"][0], kw["files"]["files"][1].decode()))
        return httpx.Response(200, json={"files": answer})
    monkeypatch.setattr(brain, "call", call)
    monkeypatch.setattr(brain, "changed", lambda *a: None)
    c = send(as_(web, "lakshmi"), "c.docx", S.CIRCULAR_DOCX).json()
    save = lambda **k: web.post("/api/inbox/save", json={"kind": "circular", "circular": {"number": c["number"], "area": c["area"], "text": c["text"]} | k})
    for wrong in ({"number": ""}, {"area": "Rockets"}, {"text": "short"}, {"number": "../../x"}):
        assert save(**wrong).status_code == 422
    assert not sent
    answer[0] = {"status": "FAILED", "error": "no text"}
    assert save().status_code == 422 and not lines(own / "circulars.csv") and not list((own / "circulars").glob("ho-*"))  # it does not look as if it went in
    answer[0] = {"status": "INDEXED"}
    assert "in use now" in save().json()["say"]
    assert sent[-1][:3] == ("HO/CREDIT/2026/14", "Cars, used", "ho-credit-2026-14.txt") and "75% of the valuation" in sent[-1][3]
    assert save().status_code == 422  # the same number twice


def test_a_cell_never_becomes_a_formula(web, own):  # noqa: F811
    as_(web, "meera").post("/api/inbox/save", json={"kind": "people", "rows": [{"id": "evil", "name": "=HYPERLINK(1)", "role": "officer"}]})
    assert "'=HYPERLINK(1)" in [x["name"] for x in lines(own / "people.csv")]


def test_files_copied_into_the_folder(web, own):  # noqa: F811
    (own / "inbox").mkdir()
    (own / "inbox/rates.pdf").write_bytes(S.RATES_PDF)
    (own / "inbox/secret.exe").write_bytes(b"x")
    assert as_(web, "meera").get("/api/inbox").json() == ["rates.pdf"]
    assert web.post("/api/inbox/look", data={"waiting": "../people.csv"}).status_code == 404
    r = web.post("/api/inbox/look", data={"waiting": "rates.pdf"}).json()
    web.post("/api/inbox/save", json={"kind": "rates", "rows": r["rows"], "waiting": "rates.pdf"})
    assert web.get("/api/inbox").json() == [] and (own / "inbox/done/rates.pdf").exists() and len(lines(own / "rates.csv")) == 3


def test_switching_needs_the_start_command(web):  # noqa: F811
    assert as_(web, "anitha").post("/api/ready/mode", json={"mode": "company"}).status_code == 403
    r = as_(web, "meera").post("/api/ready/mode", json={"mode": "company"})
    assert r.status_code == 409 and "python run.py company" in r.json()["detail"]
