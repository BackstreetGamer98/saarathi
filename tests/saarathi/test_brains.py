import json

import httpx
import pytest

from saarathi.brains import BrainError, ClaudeBrain, OnPremBrain, get_brain
from saarathi.redaction import RedactionError, redact, restore

SENTENCE = "Ramesh Naidu here, phone 9876543210, PAN ABCPE1234F, I need 14,00,000 for a 2021 tipper"


def test_identifiers_hidden_and_amounts_kept():
    r = redact(SENTENCE, ["Ramesh Naidu"])
    for secret in ("Ramesh", "Naidu", "9876543210", "ABCPE1234F"):
        assert secret not in r.text
    assert "14,00,000" in r.text and "2021 tipper" in r.text
    assert restore(r.text, r.mapping) == SENTENCE


@pytest.mark.parametrize("text", ["number nine eight seven six five four three two one zero", "నా నంబర్ తొమ్మిది ఎనిమిది ఏడు ఆరు ఐదు నాలుగు మూడు రెండు ఒకటి సున్నా",
                                  "எண் ஒன்பது எட்டு ஏழு ஆறு ஐந்து நான்கு மூன்று இரண்டு ஒன்று ஒன்பது", "account 1234 5678 9012 345", "९८७६५४३२१०"])
def test_spoken_and_indian_script_numbers_hidden(text):
    r = redact(text, ["Nobody Here"])
    assert r.mapping and "[" in r.text


def test_first_name_alone_is_hidden():
    assert "Ramesh" not in redact("Ramesh wants 5 lakh", ["Ramesh Naidu"]).text


def test_unknown_token_stays_visible():
    assert restore("Hello [PERSON_9]", {"[PERSON_1]": "Ramesh"}) == "Hello [PERSON_9]"


def test_nothing_sent_when_hiding_fails(monkeypatch):
    monkeypatch.setattr("saarathi.redaction._mask", lambda text, f: (text, {}))
    with pytest.raises(RedactionError):
        redact("call 9876543210", ["A B"])


def _claude(monkeypatch, tmp_path, reply, sent, cap="10"):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("SAARATHI_MONTHLY_CAP_USD", cap)

    def handle(req):
        sent.append(req.content.decode())
        return httpx.Response(200, json={"content": [{"type": "text", "text": reply}], "usage": {"input_tokens": 100, "output_tokens": 20}})
    return ClaudeBrain(httpx.MockTransport(handle), tmp_path / "spend.json")


async def test_claude_never_sees_identifiers_and_bad_values_are_dropped(monkeypatch, tmp_path):
    sent = []
    b = _claude(monkeypatch, tmp_path, '{"fields": {"loan_amount": 1400000, "asset_value": -4, "vehicle": "Rocket", "approve": true, "applicant_name": "[PERSON_1]"}}', sent)
    out = await b.suggest(SENTENCE, ["loan_amount", "asset_value", "vehicle", "applicant_name"], ["Ramesh Naidu"])
    assert {f.key: f.value for f in out} == {"loan_amount": 1400000, "applicant_name": "Ramesh Naidu"}
    assert not any(x in sent[0] for x in ("Ramesh", "Naidu", "9876543210", "ABCPE1234F"))
    assert b.spent() > 0


async def test_claude_not_called_without_a_name_or_over_the_cap(monkeypatch, tmp_path):
    sent = []
    with pytest.raises(RedactionError):
        await _claude(monkeypatch, tmp_path, "{}", sent).suggest("hello", ["loan_amount"], [])
    with pytest.raises(BrainError):
        await _claude(monkeypatch, tmp_path, "{}", sent, cap="0").suggest("hello", ["loan_amount"], ["Ramesh Naidu"])
    assert sent == []


async def test_company_model(monkeypatch):
    monkeypatch.setenv("ONPREM_BASE_URL", "http://llm.local/v1")
    monkeypatch.setenv("ONPREM_MODEL", "sf")
    ok = httpx.MockTransport(lambda r: httpx.Response(200, json={"choices": [{"message": {"content": json.dumps({"fields": {"loan_amount": 1400000}})}}]}))
    assert (await OnPremBrain(ok).suggest("x", ["loan_amount"], ["A B"]))[0].value == 1400000
    for bad in (httpx.MockTransport(lambda r: httpx.Response(502, text="<html>")), httpx.MockTransport(lambda r: httpx.Response(200, json={"choices": [{"message": {"content": "sorry"}}]}))):
        with pytest.raises(BrainError):
            await OnPremBrain(bad).suggest("x", ["loan_amount"], ["A B"])


def test_missing_setup_stops_the_start(monkeypatch):
    monkeypatch.delenv("ONPREM_BASE_URL", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    for mode, word in (("onprem", "ONPREM_BASE_URL"), ("claude", "ANTHROPIC_API_KEY"), ("gemini", "GEMINI_API_KEY"), ("gpt", "SAARATHI_BRAIN")):
        monkeypatch.setenv("SAARATHI_BRAIN", mode)
        with pytest.raises(RuntimeError, match=word):
            get_brain()
