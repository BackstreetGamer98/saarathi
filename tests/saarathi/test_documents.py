"""Reading a customer's documents, and comparing them with the form and the circulars."""
import json

import pytest

from saarathi import documents as D
from saarathi import intelligence
from saarathi.loans import LOANS
from saarathi.match import same_person
from policy_brain.local import PACK

from .paper_samples import SAMPLES, TRICKY
from .test_flow import as_, sent, web  # noqa: F401
from .test_missing_tools import ready, start

ALL = {**SAMPLES, **TRICKY}
TEXTS = {c["id"]: c["text"] for k, rows in PACK.items() if k != "note" for c in rows}
needs_photo = pytest.mark.skipif(not D.tesseract(), reason="Tesseract is not on this computer")
got = lambda r: {f["key"]: f["value"] for f in r["found"]}


# ---------------------------------------------------------------- reading
@pytest.mark.parametrize("name", ALL)
def test_reads_exactly_what_is_there(name):
    kind, rows, want = ALL[name]
    for file, data in (("a.txt", "\n".join(rows).encode()), ("a.pdf", D.make_pdf([["First page"] * 3, rows]))):
        r = D.read(file, data)
        assert (r["kind"], got(r)) == (kind, want)
        for f in r["found"]:
            if f["line"]:  # the page and line are where the words really are, counting printed lines
                printed = [x for x in rows if x.strip()][f["line"] - 1]
                last = f["words"].split(": ")[-1].split()[-1]
                assert f["page"] == (2 if file == "a.pdf" else 1) and ("hidden]" in f["words"] or last in printed), (f, printed)


@needs_photo
def test_photos_give_no_wrong_figure():
    right = total = 0
    for kind, rows, want in ALL.values():
        for turn, blur in ((0, 0), (1.2, 0.8)):
            seen = got(D.read("a.jpg", D.as_photo(D.make_pdf([rows]), turn, blur)))
            assert all(want.get(k) == v for k, v in seen.items()), (rows, seen)
            right, total = right + len(seen), total + len(want)
    assert right / total > 0.95


@needs_photo
def test_a_scanned_pdf_is_read_like_a_photo():
    import io

    from PIL import Image
    buf = io.BytesIO()
    Image.open(io.BytesIO(D.as_photo(D.make_pdf([SAMPLES["slip with columns"][1]])))).save(buf, "PDF", resolution=158)
    r = D.read("scan.pdf", buf.getvalue())
    assert r["photo"] and got(r) == SAMPLES["slip with columns"][2]


def test_without_tesseract_it_says_so(monkeypatch):
    monkeypatch.setattr(D, "tesseract", lambda: None)
    with pytest.raises(D.Unreadable, match="Tesseract"):
        D.read("a.jpg", D.as_photo(D.make_pdf([["Salary Slip"]])))


def test_word_and_excel_give_a_place():
    import io

    import docx
    import openpyxl
    d = docx.Document()
    d.add_paragraph("Salary Slip")
    t = d.add_table(1, 2)
    t.cell(0, 0).text, t.cell(0, 1).text = "Net Pay", "Rs. 90,000"
    b = io.BytesIO()
    d.save(b)
    f = D.read("a.docx", b.getvalue())["found"][0]
    assert (f["key"], f["value"], f["line"]) == ("monthly_income", 90000, 2)
    w = openpyxl.Workbook()
    for row in (["key", "value"], ["net salary", 90000], ["cibil score", 742]):
        w.active.append(row)
    b = io.BytesIO()
    w.save(b)
    found = D.read("a.xlsx", b.getvalue())["found"]
    assert {x["key"]: x["value"] for x in found} == {"monthly_income": 90000, "cibil_score": 742} and all(x["where"] or x["line"] for x in found)


@pytest.mark.parametrize("file,data", [("a.pdf", b"%PDF-1.4 broken"), ("a.docx", b"no"), ("a.jpg", b"no"), ("a.exe", b"no")])
def test_bad_files_get_a_plain_sentence(file, data):
    with pytest.raises(D.Unreadable):
        D.read(file, data)


def test_id_numbers_are_hidden_and_dates_stay():
    t = D.hide("PAN ABCPN1234F, Aadhaar 1234 5678 9012, a/c 123456789012, 9876543210, x@y.in, 01-06-2026, Rs. 1,02,500.00")
    assert not any(x in t for x in ("ABCPN", "9012", "123456", "98765", "x@y")) and "01-06-2026" in t and "1,02,500.00" in t


@pytest.mark.parametrize("a,b,same", [("Ramesh Naidu", "RAMESH NAIDU", True), ("Ramesh Naidu", "Mr. Ramesh K Naidu", True), ("Ramesh Naidu", "R Naidu", True), ("Ramesh Naidu", "Suresh Naidu", False), ("Ramesh Naidu", "Ramesh Kumar", False), ("Priya Devi", "Naidu", False)])
def test_names(a, b, same):
    assert same_person(a, b) is same


# ---------------------------------------------------------------- against the form and the circulars
def filled(web, loan):  # noqa: F811
    u = start(web, loan)
    for t in web.get(u + "/practice").json():
        s = web.post(u + "/said", json={"text": t}).json()["session"]
    for f in s["fields"]:
        web.post(u + "/field", json={"key": f["key"], "value": f["value"]})
    web.post(u + "/bureau", json={"score": 775})
    return u


@needs_photo
@pytest.mark.parametrize("loan", LOANS)
def test_every_loan_is_compared_with_real_circulars(web, loan):  # noqa: F811
    u = filled(web, loan)
    s = web.post(u + "/practice-set").json()
    m, e = s["match"], s["eligibility"]
    assert not m["ask"] and not m["others"] and m["ok"] >= 4
    assert (m["bad"] == 0) == (e["status"] == "pass"), m
    for r in m["rows"]:
        assert r["cite"] and r["cite"]["checked"] and r["cite"]["rule"] in TEXTS[r["cite"]["circular"]], r
        assert all(p["words"] or p["note"] for p in r["proof"])
    for d in s["evidence"]["documents"]:
        web.delete(f"{u}/paper/{d['id']}")
    m = web.post(u + "/practice-set?good=false").json()["match"]
    assert m["status"] == "bad" and any(r["key"].startswith("form_") for r in m["rows"] if r["state"] == "bad")


def add(web, u, *rows, name="a.txt"):  # noqa: F811
    r = web.post(u + "/paper", files={"paper": (name, "\n".join(rows).encode())})
    assert r.status_code == 200, r.text
    return r.json()["session"]


def row(s, key):
    return next(r for r in s["match"]["rows"] if r["key"] == key)


def test_the_loan_is_worked_out_again_from_the_documents(web):  # noqa: F811
    u = filled(web, "home")  # 45 lakh on a home of 60 lakh
    before = add(web, u, "Salary Slip", "Employee Name: Somebody", "Net Pay: 1,00,000")["eligibility"]
    s = add(web, u, "Valuation report", "Market value: 50,00,000")
    r = row(s, "max_ltv")
    assert r["state"] == "bad" and r["paper"] == "90%" and r["form"] == "75%" and r["proof"][0]["line"] == 2 and r["cite"]["circular"] == "PRACTICE/HL/2026/09"
    assert s["eligibility"] == before and next(f["value"] for f in s["fields"] if f["key"] == "asset_value") == 6000000  # nothing on the form moved


def test_the_careful_figure_is_used_when_documents_disagree(web):  # noqa: F811
    u = filled(web, "home")
    add(web, u, "Valuation report", "Market value: 62,00,000")
    s = add(web, u, "Agreement to sell", "Sale consideration: 55,00,000", name="b.txt")
    assert row(s, "max_ltv")["paper"] == "81.8%" and row(s, "max_ltv")["state"] == "bad"


def test_a_limit_is_not_proved_until_every_figure_has_a_document(web):  # noqa: F811
    s = add(web, filled(web, "car"), "Salary Slip", "Net Pay: 95,000")
    assert row(s, "max_foir")["state"] == "ask" and "emis paid now has no document" in row(s, "max_foir")["says"].lower()
    assert row(s, "min_credit_score")["state"] == "ask" and s["match"]["status"] == "ask"


def test_somebody_elses_paper_is_not_used(web):  # noqa: F811
    s = add(web, filled(web, "car"), "Salary Slip", "Employee Name: Gopal Krishnan", "Net Pay: 9,00,000")
    assert s["match"]["others"] == [{"file": "a.txt", "name": "Gopal Krishnan"}] and s["match"]["status"] == "bad" and row(s, "max_foir")["proof"] == []


def test_no_circular_is_never_a_match(web, monkeypatch):  # noqa: F811
    u = filled(web, "car")
    add(web, u, "Credit report", "Credit score: 775")

    async def gone(domain):
        return []
    monkeypatch.setattr(intelligence, "rules", gone)  # the quoted sentence is not in the circular any more
    m = web.get(u).json()["match"]
    assert m["status"] == "nocover" and next(r for r in m["rows"] if r["key"] == "min_credit_score")["cite"] is None

    async def down(domain):
        raise intelligence.Refused("off", 503)
    monkeypatch.setattr(intelligence, "rules", down)
    assert any(r["key"] == "circulars" and r["state"] == "nocover" for r in web.get(u).json()["match"]["rows"])


def test_old_bill_and_short_certificate(web):  # noqa: F811
    u = filled(web, "home")
    add(web, u, "Electricity bill", "Bill Date: 01-01-2024")
    s = add(web, u, "Encumbrance certificate", "Period of search: 01-01-2017 to 31-12-2025", name="b.txt")
    assert row(s, "address")["state"] == row(s, "ec")["state"] == "bad" and "9 full years" in row(s, "ec")["says"]


def test_documents_can_be_added_after_sending_by_the_right_people(web):  # noqa: F811
    cid = ready(web)
    u, one = f"/api/cases/{cid}/documents", {"paper": ("score.txt", b"Credit report\nCredit score: 600\nPAN: ABCPE1234F")}
    assert as_(web, "kavya").post(u, files=one).status_code == 403
    before = as_(web, "karthik").get(f"/api/cases/{cid}").json()
    c = web.post(u, files=one).json()["case"]
    r = next(r for r in c["match"]["rows"] if r["key"] == "min_credit_score")
    assert r["state"] == "bad" and r["paper"] == "600" and c["session"]["eligibility"] == before["session"]["eligibility"] and c["session"]["bureau"] == before["session"]["bureau"] and c["version"] == before["version"]
    assert "ABCPE1234F" not in json.dumps(c)
    a = web.post("/api/questions", json={"kind": "case", "id": cid, "question": "Do the documents match the policy?"})
    assert a.status_code == 200, a.text
    assert "score.txt, page 1, line 2" in a.json()["answer"] and "PRACTICE/" in a.json()["answer"]
    as_(web, "anitha")
    c = web.delete(f"{u}/{c['evidence']['documents'][0]['id']}").json()
    assert c["match"]["status"] == "none" and web.delete(f"{u}/nothing").status_code == 404
    as_(web, "karthik").post(f"/api/cases/{cid}/decide", json={"action": "REJECT", "version": c["version"], "reason": "Test"})
    assert web.post(u, files=one).status_code == 409
    assert as_(web, "meera").get("/api/audit").json()["valid"] is True


# ---------------------------------------------------------------- documents outside policy need the senior credit head
def put(web, cid, user, *rows, name="a.txt"):  # noqa: F811
    r = as_(web, user).post(f"/api/cases/{cid}/documents", files={"paper": (name, "\n".join(rows).encode())})
    assert r.status_code == 200, r.text
    return r.json()["case"]


def sign(web, cid, user, action="APPROVE_AS_APPLIED", reason="Known customer", **more):  # noqa: F811
    v = as_(web, user).get(f"/api/cases/{cid}").json()["version"]
    return web.post(f"/api/cases/{cid}/decide", json={"action": action, "version": v, "reason": reason, **more})


LOW = ("Credit report", "Credit score: 600")


def test_a_document_against_policy_needs_two_people(web):  # noqa: F811
    cid = ready(web)
    assert not any(a["outside_policy"] for a in as_(web, "karthik").get(f"/api/cases/{cid}").json()["actions"] if a["name"] == "APPROVE_AS_APPLIED")
    c = put(web, cid, "anitha", *LOW)
    assert c["session"]["eligibility"]["status"] == "pass" and c["match"]["outside"] == ["credit score"]
    assert all(a["outside_policy"] == (a["kind"] != "reject") for a in c["actions"]) and "inside every limit" not in c["story"]["now"] and "Two people" in c["story"]["then"]
    assert next(x for x in as_(web, "karthik").get("/api/overview").json()["cases"] if x["case_id"] == cid)["policy"] == "documents"
    assert "both sign" in web.post("/api/questions", json={"kind": "case", "id": cid, "question": "Is it inside policy?"}).json()["answer"]
    assert sign(web, cid, "karthik", reason="").status_code == 422
    c = sign(web, cid, "karthik").json()
    assert c["stage"] == "senior" and c["first_signature"]["documents"] == ["credit score"]
    assert sign(web, cid, "karthik").status_code == 403  # not the same person twice
    c = sign(web, cid, "meera").json()
    assert c["stage"] == "terms" and c["decided_by"] == "meera"


def test_every_way_of_approving_is_covered_but_rejecting_is_not(web):  # noqa: F811
    cid = ready(web)
    put(web, cid, "anitha", *LOW)
    assert sign(web, cid, "karthik", "OWN_TERMS", amount=300000, months=36).json()["stage"] == "senior"
    other = ready(web)
    put(web, other, "anitha", *LOW)
    assert sign(web, other, "karthik", "REJECT").json()["stage"] == "rejected"


def test_good_documents_still_need_one_signature(web):  # noqa: F811
    cid = ready(web)
    put(web, cid, "anitha", "Credit report", "Credit score: 742")
    assert sign(web, cid, "karthik").json()["stage"] == "terms"


def test_removing_the_document_does_not_lift_the_rule(web):  # noqa: F811
    cid = ready(web)
    doc = put(web, cid, "karthik", *LOW)["evidence"]["documents"][0]["id"]
    u = f"/api/cases/{cid}/documents/{doc}"
    assert as_(web, "karthik").delete(u).status_code == 403  # the approver can't take the proof away
    c = as_(web, "anitha").delete(u).json()
    assert c["evidence"]["removed"][0]["against"] == ["credit score"] and c["match"]["outside"] == ["credit report that was removed"]
    assert sign(web, cid, "karthik").json()["stage"] == "senior"


def test_removing_a_harmless_document_changes_nothing(web):  # noqa: F811
    cid = ready(web)
    doc = put(web, cid, "anitha", "Credit report", "Credit score: 742")["evidence"]["documents"][0]["id"]
    c = as_(web, "anitha").delete(f"/api/cases/{cid}/documents/{doc}").json()
    assert c["evidence"]["removed"][0]["against"] == [] and c["match"]["outside"] == []
    assert sign(web, cid, "karthik").json()["stage"] == "terms"


def test_documents_that_can_not_be_checked_need_two(web, monkeypatch):  # noqa: F811
    cid = ready(web)
    put(web, cid, "anitha", "Credit report", "Credit score: 742")

    async def down(domain):
        raise intelligence.Refused("off", 503)
    monkeypatch.setattr(intelligence, "rules", down)
    assert sign(web, cid, "karthik").json()["stage"] == "senior"


def test_a_document_added_during_the_decision_stops_it(web, monkeypatch):  # noqa: F811
    from saarathi import match as m
    from saarathi import store
    cid, real = ready(web), m.match

    async def slow(s):
        out, now = await real(s), store.for_case(cid)
        now["papers_read"] = now.get("papers_read", []) + [{"sha": "new", "name": "x", "found": [], "form": {}, "facts": {}}]
        store.save(now)
        return out
    v = as_(web, "karthik").get(f"/api/cases/{cid}").json()["version"]
    monkeypatch.setattr(m, "match", slow)
    r = web.post(f"/api/cases/{cid}/decide", json={"action": "APPROVE_AS_APPLIED", "version": v, "reason": "x"})
    assert r.status_code == 409 and "document" in r.json()["detail"]
