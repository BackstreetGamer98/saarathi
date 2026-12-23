import pytest

from kural.extract import clean, extract
from kural.languages import SAMPLES

EXPECT = {"vehicle": "Tipper", "vehicle_year": 2021, "asset_value": 1850000, "loan_amount": 1400000, "tenure_months": 48, "monthly_income": 120000, "existing_emi": 18000, "experience_years": 8}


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


def test_number_that_makes_no_sense_is_ignored():
    assert extract("call me at 9 tomorrow", "loan_amount") == []
    assert extract("", "loan_amount") == []


def test_typed_values_are_checked():
    assert clean("loan_amount", "14,00,000") == 1400000
    for key, bad in [("loan_amount", "abc"), ("loan_amount", "-5"), ("vehicle", "Rocket"), ("applicant_name", " ")]:
        with pytest.raises(ValueError):
            clean(key, bad)
