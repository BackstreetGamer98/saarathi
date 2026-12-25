import pytest

from saarathi.extract import clean, extract
from saarathi.languages import EXAMPLE, LANGS, SAMPLES, ask, sample
from saarathi.loans import LOANS

EXPECT = {"vehicle": "Tipper", "condition": "Used", "vehicle_year": 2021, "asset_value": 1850000, "loan_amount": 1400000, "tenure_months": 48, "monthly_income": 120000, "existing_emi": 18000, "experience_years": 8}


@pytest.mark.parametrize("lang", ["en", "ta", "te", "hi"])
def test_whole_practice_conversation(lang):
    got = {}
    for line in SAMPLES[lang]:
        for f in extract(line):
            got[f.key] = f.value
    assert len(got.pop("applicant_name").split()) == 2
    assert got == EXPECT


@pytest.mark.parametrize("text,asked,key,value", [
    ("₹14,00,000", "loan_amount", "loan_amount", 1400000),
    ("౧౪ లక్షలు", "loan_amount", "loan_amount", 1400000),
    ("five years", "tenure_months", "tenure_months", 60),
    ("no", "existing_emi", "existing_emi", 0),
    ("EMI ఏమీ లేదు", None, "existing_emi", 0),
    ("1.5 lakhs", "monthly_income", "monthly_income", 150000),
    ("Lakshmi Devi", "applicant_name", "applicant_name", "Lakshmi Devi"),
])
def test_short_answers(text, asked, key, value):
    assert {f.key: f.value for f in extract(text, asked)} == {key: value}


@pytest.mark.parametrize("lines", [
    ["naa peru Ramesh Naidu", "bandi dhara 18 lakshala 50 velu, 14 lakshala loan kavali", "nalugu samvatsaralu lo kadathanu", "nelaku aadayam 1 laksha 20 velu"],
    ["en peyar Ramesh Naidu", "vandi vilai 18 latcham 50 aayiram, 14 latcham kadan vendum", "naalu varushathil kattuven", "maasa varumanam 1 latcham 20 aayiram"],
    ["mera naam Ramesh Naidu hai", "gaadi ki keemat 18 lakh 50 hazaar hai, mujhe 14 lakh ka loan chahiye", "char saal mein chukaunga", "mahine ki kamai 1 lakh 20 hazaar"],
])
def test_other_languages_typed_in_english_letters(lines):
    got = {f.key: f.value for line in lines for f in extract(line)}
    assert got == {"applicant_name": "Ramesh Naidu", "asset_value": 1850000, "loan_amount": 1400000, "tenure_months": 48, "monthly_income": 120000}


@pytest.mark.parametrize("said,name", [("నా పేరు రమేష్ నాయుడు", "Ramesh Naidu"), ("என் பெயர் முருகன் செல்வம்", "Murugan Selvam"), ("मेरा नाम रमेश कुमार है", "Ramesh Kumar")])
def test_names_are_written_in_english(said, name):
    assert extract(said)[0].value == name


def test_number_that_makes_no_sense_is_ignored():
    assert extract("call me at 9 tomorrow", "loan_amount") == []
    assert extract("", "loan_amount") == []


def test_typed_values_are_checked():
    assert clean("loan_amount", "14,00,000") == 1400000
    for key, bad in [("loan_amount", "abc"), ("loan_amount", "-5"), ("vehicle", "Rocket"), ("applicant_name", " ")]:
        with pytest.raises(ValueError):
            clean(key, bad)


@pytest.mark.parametrize("lang", list(LANGS))
@pytest.mark.parametrize("loan", [k for k in LOANS if k != "cv"])
def test_every_loan_is_understood_in_every_language(loan, lang):
    x, got = LOANS[loan], {}
    for line in sample(loan, lang):
        asked = next((k for k in x.asks(got) if k not in got), None)
        for f in extract(line, asked, x, set(got)):
            got[f.key] = f.value
    assert len(got.pop("applicant_name").split()) == 2 and got == EXAMPLE[loan]


@pytest.mark.parametrize("loan", list(LOANS))
def test_every_question_exists_in_every_language(loan):
    for key in LOANS[loan].fields:
        assert set(ask(loan, key)) == set(LANGS) and all(ask(loan, key).values()), key


@pytest.mark.parametrize("text,asked,loan,want", [
    ("I am 35 years old", None, "home", {"age_years": 35}),
    ("I am a farmer", None, "tractor", {}),
    ("naaku 5 ekaralu undi", "land_acres", "tractor", {"land_acres": 5}),
    ("yes", "owns_home", "affordable", {"owns_home": "Yes"}),
    ("yes", "loan_amount", "affordable", {}),
    ("turnover 2 crore", None, "wc", {"yearly_sales": 20000000}),
    ("the price is 60 lakh and I am 40 years old", None, "car", {"asset_value": 6000000}),  # a car loan doesn't ask for age
    ("I want a new tractor", None, "car", {"condition": "New"}),  # not something a car loan can be for
])
def test_only_what_this_loan_asks(text, asked, loan, want):
    assert {f.key: f.value for f in extract(text, asked, LOANS[loan])} == want


def test_a_choice_on_the_form_is_not_replaced_by_a_passing_word():
    assert extract("my brother has a house there", None, LOANS["home"], {"property_kind"}) == []


def test_family_income_is_kept_apart():
    got = {f.key: f.value for f in extract("I earn 60 thousand, my wife earns 25 thousand", None, LOANS["home"])}
    assert got == {"monthly_income": 60000, "joint_income": 25000}
    assert {f.key: f.value for f in extract("the property is worth 50 lakh, the work will cost 8 lakh", None, LOANS["improve"])} == {"asset_value": 5000000, "work_cost": 800000}
