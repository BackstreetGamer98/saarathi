"""Choosing the AI model on screen: Gemini, a local model, Claude Code or none. No test here reaches the internet."""
import json
import os
import stat
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import httpx
import pytest

from saarathi import ai_choice, answers, brains, intelligence
from saarathi import app as kapp
from saarathi.brains import BrainError, ClaudeCodeBrain, GeminiBrain, OfflineBrain, OnPremBrain

from .test_flow import as_, web  # noqa: F401
from .test_missing_tools import start

KEY = "made-up-key-123"
RIGHT = {"fields": {"loan_amount": 1400000, "tenure_months": 48}}


@pytest.fixture(autouse=True)
def nothing_chosen(web, monkeypatch):  # noqa: F811
    for k in ("SAARATHI_BRAIN", "GEMINI_API_KEY", "ANTHROPIC_API_KEY", "ONPREM_BASE_URL", "ONPREM_MODEL", "ONPREM_API_KEY", "SAARATHI_CLAUDE_CODE"):
        monkeypatch.delenv(k, raising=False)
    brains.choice_file().unlink(missing_ok=True)
    monkeypatch.setitem(kapp.state, "brain", OfflineBrain())
    yield
    brains.choice_file().unlink(missing_ok=True)


@pytest.fixture()
def server():
    """A real local model server, as small as one can be. It remembers what it was sent."""
    seen = []

    class H(BaseHTTPRequestHandler):
        reply = "<think>Fourteen lakh is {1400000}</think>" + json.dumps(RIGHT)

        def _send(self, d):
            b = json.dumps(d).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            self._send({"data": [{"id": "qwen3:8b"}, {"id": "gemma3:4b"}]})

        def do_POST(self):
            seen.append((self.headers.get("Authorization"), json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            self._send({"choices": [{"message": {"content": H.reply}}]})

        def log_message(self, *a):
            pass
    s = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}/v1", seen, H
    s.shutdown()


def test_a_fresh_copy_uses_no_ai_and_offers_every_choice(web):  # noqa: F811
    d = as_(web, "anitha").get("/api/ai").json()
    assert d["use"] == "off" and [c["use"] for c in d["cards"]] == ["off", "gemini", "local", "claude_code", "claude"]
    assert next(c for c in d["cards"] if c["use"] == "gemini")["model"] == "gemini-3.8-flash"
    assert web.post("/api/ai", json={"use": "off"}).status_code == 403  # only the senior head chooses
    assert web.post("/api/ai/models", json={"use": "local", "url": "http://localhost:1"}).status_code == 403
    assert "/data/" not in (Path(__file__).parents[2] / ".env.example").read_text() and "data/*" in (Path(__file__).parents[2] / ".gitignore").read_text()


def test_a_local_model_is_tested_then_used_for_speech(web, server):  # noqa: F811
    url, seen, H = server
    as_(web, "meera")
    assert web.post("/api/ai/models", json={"use": "local", "url": url}).json() == ["gemma3:4b", "qwen3:8b"]
    assert web.post("/api/ai", json={"use": "local", "url": url}).status_code == 422  # no model chosen yet
    d = web.post("/api/ai", json={"use": "local", "url": url, "model": "qwen3:8b"}).json()
    assert d["use"] == "local" and d["model"] == "qwen3:8b" and "Asha" not in json.dumps(seen)
    H.reply = '{"fields": {"existing_emi": 18000}}'
    u = start(web, "cv")
    web.post(u + "/field", json={"key": "applicant_name", "value": "Ramesh Naidu"})
    r = web.post(u + "/said", json={"text": "I am Ramesh Naidu, 9876543210, and I part with eighteen grand"}).json()
    assert "existing_emi" in r["changed"] and not any(x in json.dumps(seen) for x in ("Ramesh", "Naidu", "9876543210"))
    row = next(f for f in r["session"]["fields"] if f["key"] == "existing_emi")
    assert row["state"] == "amber" and row["source"] == "local"  # the officer still has to confirm it
    assert brains.get_brain().name == "local"  # the choice is kept for the next start


def test_a_model_that_fails_or_misreads_is_not_used(web, server):  # noqa: F811
    url, _, H = server
    as_(web, "meera")
    for reply, word in (("sorry", "could not be read"), ('{"fields": {"loan_amount": 14}}', "misread")):
        H.reply = reply
        r = web.post("/api/ai", json={"use": "local", "url": url, "model": "m"})
        assert r.status_code == 422 and word in r.json()["detail"] and "still in use" in r.json()["detail"]
    r = web.post("/api/ai", json={"use": "local", "url": "http://127.0.0.1:9/v1", "model": "m"})
    assert "could not be reached" in r.json()["detail"]
    assert web.get("/api/ai").json()["use"] == "off" and not brains.saved()


def test_a_key_goes_in_and_never_comes_out(web, monkeypatch):  # noqa: F811
    sent = []

    async def fine(self, system, text):
        sent.append(self.key)
        return json.dumps(RIGHT)
    monkeypatch.setattr(GeminiBrain, "_ask", fine)
    as_(web, "meera")
    assert "Paste the API key" in web.post("/api/ai", json={"use": "gemini"}).json()["detail"]
    r = web.post("/api/ai", json={"use": "gemini", "key": f" {KEY}\n"})
    assert r.status_code == 200 and sent == [KEY] and KEY not in r.text
    assert next(c for c in r.json()["cards"] if c["use"] == "gemini")["has_key"]
    if os.name != "nt":
        assert stat.S_IMODE(brains.choice_file().stat().st_mode) == 0o600
    assert web.post("/api/ai", json={"use": "gemini"}).status_code == 200 and sent[-1] == KEY  # a saved key need not be typed again
    assert KEY not in web.get("/api/ai").text + as_(web, "lakshmi").get("/api/records/history?q=AI").text + web.get("/api/setup").text
    as_(web, "meera")
    assert web.post("/api/ai/forget", json={"use": "gemini"}).status_code == 409  # in use
    assert web.post("/api/ai", json={"use": "off"}).status_code == 200
    d = web.post("/api/ai/forget", json={"use": "gemini"}).json()
    assert not next(c for c in d["cards"] if c["use"] == "gemini")["has_key"] and KEY not in brains.choice_file().read_text()


async def test_a_local_address_must_be_inside_the_company(monkeypatch):
    assert await brains.local_address(" localhost:11434 ") == "http://localhost:11434/v1"
    assert await brains.local_address("http://10.1.2.3:8000/api/v1/") == "http://10.1.2.3:8000/api/v1"
    for bad in ("http://8.8.8.8/v1", "http://169.254.169.254/latest", "ftp://localhost", "http://user:pw@localhost/v1", "", "http://0.0.0.0/v1"):
        with pytest.raises(ValueError):
            await brains.local_address(bad)


async def test_a_saved_local_key_is_not_sent_to_a_new_address():
    brains.keep({"use": "local", "local": {"url": "http://localhost:11434/v1", "model": "m", "key": KEY}})
    same = (await ai_choice._given({"use": "local", "url": "http://localhost:11434/v1", "model": "m"}))[1]
    other = (await ai_choice._given({"use": "local", "url": "http://localhost:1234/v1", "model": "m"}))[1]
    assert same["key"] == KEY and not other["key"]


async def test_gemini_is_asked_the_way_google_wants(tmp_path):
    sent = []

    def handle(req):
        sent.append((str(req.url), dict(req.headers), json.loads(req.content)))
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(RIGHT)}}], "usage": {"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 400}})
    b = GeminiBrain(httpx.MockTransport(handle), tmp_path / "s.json", KEY)
    assert (await brains.test(b))["right"]
    url, headers, body = sent[0]
    assert url == "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions" and headers["authorization"] == f"Bearer {KEY}" and KEY not in url
    assert body["model"] == "gemini-3.8-flash" and body["reasoning_effort"] == "low" and not {"temperature", "top_p", "max_tokens"} & set(body) and "Asha" not in json.dumps(body)
    assert b.spent() == pytest.approx(100 * 3e-6 + 300 * 15e-6)  # its thinking is counted


@pytest.mark.parametrize("code,body,word", [(400, "Please pass a valid API key", "did not accept the key"), (401, "", "did not accept the key"), (404, "", "does not know that model"), (429, "", "busy"), (503, "", "error 503")])
async def test_what_went_wrong_is_said_plainly(tmp_path, code, body, word):
    b = GeminiBrain(httpx.MockTransport(lambda r: httpx.Response(code, text=f"{body} {KEY}")), tmp_path / "s.json", KEY)
    with pytest.raises(BrainError, match=word) as e:
        await b._ask("s", "t")
    assert KEY not in str(e.value)


@pytest.mark.skipif(os.name == "nt", reason="uses a small script as the program")
async def test_claude_code_gets_no_tools_no_files_and_no_keys(tmp_path, monkeypatch):
    out, prog = tmp_path / "seen.json", tmp_path / "claude"
    prog.write_text(f"#!{sys.executable}\nimport json,os,sys\njson.dump([sys.argv[1:], dict(os.environ), sys.stdin.read(), os.listdir('.')], open({str(out)!r}, 'w'))\nprint(json.dumps({{'is_error': False, 'result': {json.dumps(RIGHT)!r}}}))\n")
    prog.chmod(0o700)
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    monkeypatch.setenv("SAARATHI_CLAUDE_CODE", str(prog))
    assert (await brains.test(ClaudeCodeBrain()))["right"]
    args, env, text, files = json.loads(out.read_text())
    assert args[args.index("--tools") + 1] == "" and args[args.index("--setting-sources") + 1] == "" and {"--strict-mcp-config", "--no-session-persistence", "--disable-slash-commands"} <= set(args)
    assert KEY not in json.dumps(env) and files == [] and "Asha" not in text + json.dumps(args) and "fourteen lakh" in text and "fourteen lakh" not in json.dumps(args)
    prog.write_text(f"#!{sys.executable}\nimport time\ntime.sleep(30)\n")
    b = ClaudeCodeBrain()
    b.WAIT = 0.5
    with pytest.raises(BrainError, match="too long"):
        await b._ask("s", "t")
    monkeypatch.setenv("SAARATHI_CLAUDE_CODE", str(tmp_path / "missing"))
    with pytest.raises(BrainError, match="not on this computer"):
        await b._ask("s", "t")
    assert not next(c for c in ai_choice.view(OfflineBrain())["cards"] if c["use"] == "claude_code")["ready"]


QUOTES = "- Home loans up to **Rs. 30 lakh**: at most **90%** of the value. [PRACTICE/HL/2026/01]\n- Above Rs. 30 lakh: **80%**. [PRACTICE/HL/2026/09]"
IDS = ["PRACTICE/HL/2026/01", "PRACTICE/HL/2026/09"]


@pytest.mark.parametrize("said,ok", [
    ("Up to Rs. 30 lakh it is 90%. [PRACTICE/HL/2026/01]", True),
    ("Up to Rs. 30 lakh it is 80%. [PRACTICE/HL/2026/01]", False),  # a real figure, from the other circular
    ("Up to Rs. 30 lakh it is 95%. [PRACTICE/HL/2026/01]", False),
    ("It is ninety percent. [PRACTICE/HL/2026/01]", False),
    ("Up to Rs. 30 lakh it is 90%.", False), ("It is 90%. [PRACTICE/HL/2026/77]", False), ("", False)])
def test_a_policy_answer_may_not_add_anything(said, ok):
    assert answers.honest(said, QUOTES, IDS) is ok


async def test_policy_answers_keep_the_quotes_and_hide_names(web, monkeypatch):  # noqa: F811
    seen = []

    class B(OnPremBrain):
        reply = "Up to Rs. 30 lakh it is 90%. [PRACTICE/HL/2026/01]"

        async def _ask(self, system, text):
            seen.append(text)
            return self.reply
    monkeypatch.setattr(answers, "_names", lambda: ["Ramesh Naidu"])
    answers._kept.clear()
    out, user = {"status": "sure", "answer": QUOTES, "circulars": IDS, "ai": False}, {"id": "anitha", "role": "officer"}
    b = B(url="http://localhost/v1", model="m", key="")
    r = await answers.clearer(user, "Can Ramesh Naidu, 9876543210, get 90%?", out, b)
    assert r["ai"] and r["quotes"] == QUOTES and r["answer"] == B.reply and not any(x in seen[0] for x in ("Ramesh", "Naidu", "9876543210"))
    B.reply = "It is 95%. [PRACTICE/HL/2026/01]"
    assert await answers.clearer(user, "another question", out, b) == out  # not honest: the quotes stay as they were
    assert await answers.clearer(user, "x", out, OfflineBrain()) == out
    assert await answers.clearer(user, "x", {"status": "sent", "answer": "", "circulars": []}, b) == {"status": "sent", "answer": "", "circulars": []}


async def test_managers_circulars_do_not_leave_the_company(monkeypatch):
    class Out(OnPremBrain):
        outside = True

        async def _ask(self, system, text):
            raise AssertionError("it was sent")

    async def call(user, method, path, **kw):
        return httpx.Response(200, json={"circulars": [{"circular_number": IDS[0], "access_tier": "general"}, {"circular_number": IDS[1], "access_tier": "manager"}]})
    monkeypatch.setattr(intelligence, "call", call)
    monkeypatch.setattr(answers, "_names", lambda: [])
    answers._kept.clear()
    r = await answers.clearer({"id": "karthik", "role": "credit"}, "q", {"status": "sure", "answer": QUOTES, "circulars": IDS}, Out(url="http://x/v1", model="m", key=""))
    assert r["answer"] == QUOTES and "managers only" in r["note"]


def test_ai_has_one_home():
    """SF Intelligence finds and quotes; it must not have a model of its own beside the one people choose."""
    root = Path(__file__).parents[2]
    assert 'OPENROUTER_API_KEY: ""' in (root / "sf_intelligence/compose.yml").read_text() and "OPENROUTER" not in (root / ".env.example").read_text()


async def test_the_page_says_whether_a_local_model_is_here():
    def handle(req):
        if req.url.port == 11434:
            return httpx.Response(200, json={"data": [{"id": "gemma3:4b"}]})
        raise httpx.ConnectError("nobody there")
    assert await brains.on_this_computer(httpx.MockTransport(handle)) == [{"name": "Ollama", "url": "http://localhost:11434/v1", "models": ["gemma3:4b"]}]
    assert await brains.on_this_computer(httpx.MockTransport(lambda r: httpx.Response(500))) == []


def test_every_choice_can_be_opened_by_everyone(web):  # noqa: F811
    """A row is never switched off without a word: the page says who chooses and offers to carry on as that person."""
    page = (Path(__file__).parents[2] / "web/ai.js").read_text()
    assert "disabled: !!busy" in page and "disabled: !mine" not in page and "Continue as ${boss.name}" in page
    assert as_(web, "anitha").get("/api/ai/here").status_code == 200
