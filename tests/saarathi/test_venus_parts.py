"""The parts taken from Venus: mixed languages, spoken notes, asking about a record, and what needs you today."""
import pytest

from saarathi import mixed, speech
from saarathi.app import USERS
from saarathi.extract import extract
from saarathi.loans import LOANS
from tests.saarathi.test_flow import INDIC, as_, clear, form, web  # noqa: F401
from tests.saarathi.test_missing_tools import own, ready
from tests.saarathi.test_property import approved
from tests.saarathi.test_servicing import later, paid_out

HOME = LOANS["home"]


# ---------------------------------------------------------------- mixed languages
@pytest.mark.parametrize("text,language", [("నా monthly income 90,000", "te"), ("என் salary 40,000", "ta"), ("मेरी income 50,000 है", "hi"), ("I need a loan of ten lakh", "en"), ("naaku loan kavali", "te"), ("enakku kadan venum", "ta"), ("mujhe loan chahiye", "hi"), ("90000", None)])
def test_language_of_a_sentence(text, language):
    assert mixed.detect(text) == language


@pytest.mark.parametrize("text,key,value", [("నా monthly income ninety thousand", "monthly_income", 90000), ("என் monthly income forty five thousand", "monthly_income", 45000), ("मेरी salary 60 हजार है", "monthly_income", 60000), ("నా శాలరీ 90 థౌజండ్", "monthly_income", 90000),
                                             ("பத்துலட்சம் கடன்", "loan_amount", 1000000), ("I need twenty five lakh loan", "loan_amount", 2500000)])
def test_mixed_sentences_are_understood(text, key, value):
    assert {f.key: f.value for f in extract(text, None, HOME)}.get(key) == value


def test_the_customers_language_wins_unless_another_is_clear():
    assert speech.pick("te", {"ta": 0.61, "hi": 0.16}) == "te"  # Telugu is often taken for Tamil
    assert speech.pick("te", {"hi": 0.92}) == "hi" and speech.pick("ta", {"en": 0.9}) == "en" and speech.pick("ta", {"en": 0.4}) == "ta"


def start(web, language="te"):
    as_(web, "anitha")
    u = f"/api/sessions/{web.post('/api/sessions', json={'language': language, 'loan': 'home'}).json()['id']}"
    web.post(u + "/consent", data={"agreed": "true", "method": "practice"})
    return u, lambda text: web.post(u + "/said", json={"text": text}).json()["session"]


def test_questions_follow_the_customer(web):  # noqa: F811
    _, say = start(web)
    assert say("I want to buy a new flat")["language"] == "te"  # one sentence is not a change
    s = say("My income is fifty thousand rupees")
    assert s["language"] == "en" and s["next"]["say"] == s["next"]["text"]
    assert say("90000")["language"] == "en"  # a number alone says nothing


def test_the_officers_choice_stays(web):  # noqa: F811
    u, say = start(web)
    s = web.post(u + "/language", json={"language": "hi"}).json()
    assert s["language"] == "hi" and INDIC.search(s["next"]["say"])
    say("I want to buy a new flat")
    assert say("My income is fifty thousand rupees")["language"] == "hi"
    assert web.post(u + "/language", json={"language": "fr"}).status_code == 422


def test_terms_can_be_read_in_any_language(web):  # noqa: F811
    cid = ready(web)
    c = approved(web, cid) or as_(web, "anitha").get(f"/api/cases/{cid}").json()
    own_ = web.get(f"/api/cases/{cid}").json()
    if own_["stage"] != "terms":
        return
    assert set(own_["terms"]) == {"ta", "te", "hi", "en", "language"} and c is not None
    assert as_(web, "anitha").post(f"/api/cases/{cid}/heard", json={"language": "xx"}).status_code == 422
    assert web.post(f"/api/cases/{cid}/heard", json={"language": "ta"}).json()["session"]["language"] == "ta"


# ---------------------------------------------------------------- spoken visit notes
def test_a_spoken_note_becomes_english():
    n = mixed.note_in_english("ఈ రోజు ఇంటికి వెళ్లాను. ఆయనకు రెండు లోన్లు ఉన్నాయి. ఒక చెక్ బౌన్స్ అయింది. తమ్ముడు గ్యారంటీ ఇస్తాడు", HOME)
    assert n["language"] == "te" and not INDIC.search(n["text"]) and "2 running loans" in n["text"] and "cheque bounced" in n["text"] and "guarantor" in n["text"] and "House" not in n["text"]
    assert mixed.note_in_english("செக் பவுன்ஸ் இல்லை", HOME)["text"] == ""  # "no cheque bounced" is not a warning
    assert "cheque bounce" in mixed.note_in_english("One check bounce last year.", HOME)["text"]


def test_no_bounce_is_not_a_warning(web):  # noqa: F811
    cid = ready(web)
    n = as_(web, "karthik").post(f"/api/cases/{cid}/note", json={"note": "Met the customer. No cheque bounce in two years."}).json()["visit_note"]
    assert not any("bounce" in f["text"].lower() for f in n["flags"])


def test_speaking_a_note_saves_nothing(web, monkeypatch):  # noqa: F811
    cid = ready(web)
    monkeypatch.setattr(speech, "available", lambda: True)
    monkeypatch.setattr(speech, "to_text", lambda data, language: ("He has two running loans.", "en"))
    send = lambda: web.post(f"/api/cases/{cid}/spoken-note", files={"audio": ("a.webm", b"x")}, data={"language": "en"})
    as_(web, "anitha")
    assert send().json()["text"] == "He has 2 running loans." and web.get(f"/api/cases/{cid}").json()["visit_note"] is None
    as_(web, "suresh")
    assert send().status_code == 403
    monkeypatch.setattr(speech, "available", lambda: False)
    as_(web, "anitha")
    assert send().status_code == 501


# ---------------------------------------------------------------- asking about a record
def ask(web, cid, question, user="karthik", kind="case", want=200):
    r = as_(web, user).post("/api/questions", json={"kind": kind, "id": cid, "question": question})
    assert r.status_code == want, r.text
    return r.json().get("answer", "")


def test_answers_come_from_the_case(web):  # noqa: F811
    u, _ = form(web, "home")
    cid = web.post(u + "/send").json()["case_id"]
    said = ask(web, cid, "Why is it waiting?")
    assert "Anitha" in said and "Divya" in said and "Arjun" in said
    assert ask(web, cid, "ఇది ఎందుకు ఆగింది?") == ask(web, cid, "यह किसके पास है?") == said
    assert "you: check the customer's identity" in ask(web, cid, "Who has this?", "anitha")
    assert "not been started" in ask(web, cid, "Has the valuation been done?")
    clear(web, cid)
    assert "inside every limit" in ask(web, cid, "Is it inside policy?") and "is cleared" in ask(web, cid, "Is the valuation done?")
    assert "₹1,00,000" in ask(web, cid, "What is the monthly income?") and "780" in ask(web, cid, "What is the credit score?")
    assert "300 to 900" in ask(web, cid, "What does credit score mean?") and "35" in ask(web, cid, "How old is the customer?")


def test_asking_never_acts(web):  # noqa: F811
    cid = ready(web)
    for q in ("Approve this loan", "please release the money", "sign it for me", "Reject it"):
        assert "I can only explain" in ask(web, cid, q)
    assert as_(web, "karthik").get(f"/api/cases/{cid}").json()["stage"] == "credit"
    assert "can't find" in ask(web, cid, "Tell me a joke")


def test_the_most_that_fits(web):  # noqa: F811
    cid = ready(web)
    assert "full ₹9,00,000" in ask(web, cid, "How much can we lend?")
    big = ready(web, "home", loan_amount=5_400_000)  # 90% of a 60 lakh home; 80% is allowed
    assert "₹48,00,000" in ask(web, big, "How much can we lend?") and "outside policy" in ask(web, big, "Is it inside policy?")


def test_accounts_and_who_may_ask(web):  # noqa: F811
    cid = paid_out(web, "car")
    assert "nothing is overdue" in ask(web, cid, "Is anything overdue?", "kavya", "account") and "left to repay" in ask(web, cid, "How much is left to pay?", "kavya", "account")
    ask(web, cid, "Is anything overdue?", "divya", "account", 403)
    ask(web, "CASE-NOPE", "Why?", want=404)


# ---------------------------------------------------------------- today
def test_today_is_the_same_as_the_first_page(web):  # noqa: F811
    ready(web)
    own(web, ready(web), amount=900_000, months=96)
    cid = paid_out(web, "car")
    later(web, cid, 0, 1)
    n = web.get("/api/waiting").json()
    for u in USERS.values():
        items = as_(web, u["id"]).get("/api/today").json()["items"]
        if u["role"] != "expert":
            assert len(items) == n.get(u["role"], 0), [(x["loan"], x["stage"], x["waiting_for"]) for x in web.get("/api/cases").json() if u["role"] in x["waiting_for"]]
        assert all(i["do"] and i["name"] and i["to"].startswith("/") for i in items)
    assert cid in [i["id"] for i in as_(web, "vikram").get("/api/today").json()["items"]]


def test_late_things_come_first(web):  # noqa: F811
    from config.db import get_db
    old = ready(web)
    ready(web)
    get_db().execute("UPDATE audit_ledger SET ts=ts-400000 WHERE case_id=?", (old,))
    d = as_(web, "karthik").get("/api/today").json()
    assert d["items"][0]["id"] == old and d["items"][0]["late"] and d["late"] >= 1
    get_db().execute("UPDATE audit_ledger SET ts=ts+400000 WHERE case_id=?", (old,))


def test_today_needs_a_person(web):  # noqa: F811
    web.cookies.clear()
    assert web.get("/api/today").status_code == 401 and web.post("/api/questions", json={"kind": "case", "id": "x", "question": "why"}).status_code == 401


@pytest.mark.parametrize("text,name", [("నా పేరు రమేశ నాకు పది లక్షలలోం కావాలి", "Ramesh"), ("என் பெயர் முருகன் எனக்கு பத்துலட்சம் கடன் வேண்டும்", "Murugan"), ("मेरा नाम अनिल है मुझे 10 लाख का लोन चाहिए", "Anil")])
def test_a_name_stops_where_the_next_words_start(text, name):
    """Exactly what the speech model writes when nobody pauses."""
    got = {f.key: f.value for f in extract(text, "applicant_name", HOME)}
    assert got["applicant_name"].startswith(name) and " " not in got["applicant_name"] and got["loan_amount"] == 1000000


def test_every_job_opens_where_it_is_done(web):  # noqa: F811
    """The guide takes one customer at a time and starts from this address, so it must lead to a page this person may open."""
    cid = paid_out(web, "car")
    later(web, cid, 0, 1)
    call = next(i for i in as_(web, "vikram").get("/api/today").json()["items"] if i["id"] == cid)
    assert call["to"] == f"/accounts#{cid}/call"
    may = {"/checks": ("legal", "technical", "officer", "cpc"), "/field": ("officer",), "/desk": ("credit", "senior", "cpc")}
    for u in USERS.values():
        for i in as_(web, u["id"]).get("/api/today").json()["items"]:
            page, _, rest = i["to"].partition("#")
            assert rest.startswith(i["id"]) or i["id"] == "questions"
            assert u["role"] in may.get(page, (u["role"],)), i
