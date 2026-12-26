"""Saarathi's web server. Run it with ./start.sh, then open http://localhost:8600"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import os
import re
import signal
import time
from contextlib import asynccontextmanager
from urllib.parse import quote

import httpx
from fastapi import Depends, FastAPI, File, Form, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

import engine.policy_bridge as bridge
from config.db import get_db
from config.settings import ROOT, settings
from saarathi import ai_choice, answers, asking, brains, company, custom, dealer_desk, dealers as dl, evidence, inbox, intelligence as brain, overview, papers, project_desk, projects as pj, property as pr, property_desk, service as sv, service_desk, speech, store
from saarathi.brains import get_brain
from saarathi.languages import CONSENT, LANGS, SPEECH_TAG, sample
from saarathi import credit_note, entry, explain, mixed, practice, today as today_
from saarathi.loans import LOANS, manifests
from saarathi.service import Problem
from policy_brain import local
from workflow import downstream, ledger
from workflow import state_machine as sm

WEB = ROOT / "web"
USERS = {u["id"]: u for u in (  # practice people, from the field officer up to the top. There are no passwords: this is a demo sign-in, not real security.
    {"id": "anitha", "name": "Anitha", "role": "officer", "title": "Field officer", "level": 1, "does": "Meets the customer and fills in the loan form"},
    {"id": "kavya", "name": "Kavya", "role": "service", "title": "Customer service officer", "level": 1, "does": "Helps customers whose loan is already running"},
    {"id": "vikram", "name": "Vikram", "role": "collector", "title": "Collections officer", "level": 1, "does": "Calls and visits customers who missed an EMI"},
    {"id": "divya", "name": "Divya", "role": "legal", "title": "Legal officer", "level": 2, "does": "Checks who owns the property"},
    {"id": "arjun", "name": "Arjun", "role": "technical", "title": "Technical officer", "level": 2, "does": "Values the property and visits building sites"},
    {"id": "rohan", "name": "Rohan", "role": "projects", "title": "Project and dealer finance officer", "level": 2, "does": "Looks after builders and vehicle dealers"},
    {"id": "lakshmi", "name": "Lakshmi", "role": "expert", "title": "Policy expert", "level": 3, "does": "Adds circulars and answers policy questions"},
    {"id": "suresh", "name": "Suresh", "role": "cpc", "title": "CPC head", "level": 3, "does": "Checks the papers and releases the money"},
    {"id": "nalini", "name": "Nalini", "role": "collhead", "title": "Collections head", "level": 3, "does": "Decides on settlements and legal notices"},
    {"id": "karthik", "name": "Karthik", "role": "credit", "title": "Credit manager", "level": 3, "does": "Approves or turns down loans"},
    {"id": "meera", "name": "Meera", "role": "senior", "title": "Senior credit head", "level": 4, "does": "Signs second on anything outside policy"},
)}
LEVELS = [{"level": 1, "label": "Meet the customer"}, {"level": 2, "label": "Check the facts"}, {"level": 3, "label": "Decide"}, {"level": 4, "label": "Final word"}]
MAX_UPLOAD = 15 * 1024 * 1024
state: dict = {}


def prepare() -> None:
    from engine import episodic_memory
    from engine.runtime import bootstrap_rl
    from registry.app_manifest_engine import ensure_catalog, list_apps, register_app
    from rl_core.trajectories import make_trajectories
    from seed.seed_data import seed_episodic, seed_oracle
    settings.llm_provider = settings.jev_mode = "offline_sim"
    downstream.RATES[:] = company.rates()
    if company.own() and (mine := company.people()):
        USERS.clear()
        USERS.update(mine)
    state["brain"] = get_brain()  # stops here if the chosen brain is not set up
    mode = state["policy"] = brain.mode()
    if mode == "built_in":
        brain.use()
    bridge._bridge = bridge.PolicyBridge(transport={"practice": local.transport, "built_in": brain.Transport}.get(mode, lambda: None)())
    if mode != "sf_intelligence":  # a separate SF Intelligence allows only about 100 checks a minute
        bridge._bridge.limiter = bridge.RateLimiter(2500)
    ensure_catalog()
    mine = manifests()
    for m in mine:
        register_app(m, builtin=True, overwrite=True)
    store.init()
    service_desk.init()
    project_desk.init()
    dealer_desk.DESK.init()
    custom.init()
    sm._init()
    ledger._init()
    if not get_db().execute("SELECT name FROM sqlite_master WHERE name='episodic_memory'").fetchone() or not get_db().execute("SELECT 1 FROM episodic_memory LIMIT 1").fetchone():
        seed_oracle()
        seed_episodic(list_apps())
    have = {r["app_code"] for r in get_db().execute("SELECT DISTINCT app_code FROM episodic_memory")}
    for i, t in enumerate(make_trajectories([m for m in mine if m.app_code not in have], 30, seed=7)):  # made-up history for the newer loans
        o = t["outcome"]
        episodic_memory.add(f"HIST-{t['app_code']}-{i:04d}", t["app_code"], t["attrs"], t["action"]["name"], t["action"]["kind"], t["reward"], "seed", propensity=t["propensity"], ftr_7d=o["ftr_7d"], dpd_90d=o["dpd_90d"], ts=time.time() - 200 * 86400)
    bootstrap_rl(use_cache=True)


@asynccontextmanager
async def lifespan(_: FastAPI):
    await asyncio.to_thread(prepare)
    fill = asyncio.create_task(company.load(USERS)) if company.own() else asyncio.create_task(_first_customers()) if os.environ.get("SAARATHI_PRACTICE_CASES") == "1" else None
    yield
    if fill:
        fill.cancel()


async def _first_customers() -> None:
    """A new Saarathi starts with made-up customers at every stage, so that no page is empty."""
    if get_db().execute("SELECT 1 FROM saarathi_sessions LIMIT 1").fetchone():
        return
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost", timeout=60) as web:
        await practice.fill(web)


DOCS = os.environ.get("SAARATHI_API_DOCS", "").strip().lower() in ("1", "yes", "true")  # every address of Saarathi at /docs, for people who build on it
app = FastAPI(title="Saarathi", lifespan=lifespan, docs_url="/docs" if DOCS else None, redoc_url=None, openapi_url="/openapi.json" if DOCS else None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=os.environ.get("SAARATHI_HOSTS", "localhost,127.0.0.1,testserver").split(","))


PLUGIN_SITES = os.environ.get("SAARATHI_PLUGIN_SITES", "").replace(",", " ").split()  # other systems that may show Saarathi's side panel


PRACTICE = re.compile(r"^/api/.*(/practice(-[a-z]+)?(/|$)|/months$|/days$)")


@app.middleware("http")
async def _nothing_made_up(request: Request, call_next):
    """With the company's own data, no made-up details can be put in."""
    if company.own() and PRACTICE.search(request.url.path):
        return JSONResponse({"detail": "This is only for practice. Saarathi is using your company's own data."}, 403)
    return await call_next(request)


@app.middleware("http")
async def _framing(request: Request, call_next):
    """Only Saarathi itself and the systems on the list may show these pages inside theirs."""
    r = await call_next(request)
    r.headers["Content-Security-Policy"] = "frame-ancestors " + " ".join(["'self'", *PLUGIN_SITES])
    return r


@app.exception_handler(Problem)
async def _problem(_, e):
    return JSONResponse({"detail": str(e)}, e.status)


@app.exception_handler(brain.Refused)
async def _refused(_, e):
    return JSONResponse({"detail": str(e)}, e.status)


@app.exception_handler(sm.ConflictError)
async def _conflict(_, e):
    return JSONResponse({"detail": "Someone else changed this case. Reload and check it again."}, 409)


@app.exception_handler(ValueError)
async def _value(_, e):
    return JSONResponse({"detail": str(e)}, 422)


def _sign(uid: str) -> str:
    return hmac.new(store.secret("login"), uid.encode(), hashlib.sha256).hexdigest()


def me(request: Request) -> dict:
    uid, _, sig = request.cookies.get("saarathi", "").partition(".")
    if uid not in USERS or not hmac.compare_digest(sig, _sign(uid)):
        raise Problem("Choose who you are first.", 401)
    return USERS[uid]


def role(*allowed: str):
    def check(user: dict = Depends(me)) -> dict:
        if user["role"] not in allowed:
            raise Problem(f"A {user['title'].lower()} can't do this step.", 403)
        return user
    return Depends(check)


async def _file(f: UploadFile) -> bytes:
    data = await f.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise Problem("That file is too big. The limit is 15 MB.", 413)
    return data


@app.get("/api/setup")
async def setup():
    return {"users": list(USERS.values()), "levels": LEVELS, "words": explain.WORDS, "languages": LANGS, "speech_tags": SPEECH_TAG, "consent": CONSENT, "loans": [{"key": x.key, "label": x.label, "group": x.group} for x in LOANS.values()], "brain": state["brain"].name, "ai": state["brain"].label,
            "speech": speech.available(), "policy": state["policy"], "own": company.own(), "connected": company.ready()}


@app.get("/api/waiting")
async def waiting():
    return overview.waiting()


class Login(BaseModel):
    user: str


@app.post("/api/login")
async def login(b: Login, response: Response):
    if b.user not in USERS:
        raise Problem("That person is not on the practice list.", 404)
    response.set_cookie("saarathi", f"{b.user}.{_sign(b.user)}", httponly=True, samesite="strict")
    return USERS[b.user]


@app.get("/api/me")
async def who(user: dict = Depends(me)):
    return user


class Start(BaseModel):
    language: str
    loan: str = "cv"


@app.post("/api/sessions", status_code=201)
async def session_start(b: Start, user: dict = role("officer")):
    return await sv.view(sv.start(user, b.language, b.loan))


@app.get("/api/sessions/{sid}")
async def session_get(sid: str, user: dict = role("officer")):
    return await sv.view(sv.mine(user, sid, editing=False))


@app.post("/api/sessions/{sid}/consent")
async def session_consent(sid: str, agreed: bool = Form(), method: str = Form(pattern="^(voice|practice|signed)$"), clip: UploadFile | None = File(None), user: dict = role("officer")):
    s = sv.mine(user, sid)
    if company.own() and method == "practice":
        raise Problem("Record the customer's answer, or have them sign the consent form.")
    return await sv.view(sv.consent(user, s, agreed, method, await _file(clip) if clip and agreed else b""))


@app.get("/api/sessions/{sid}/practice")
async def session_practice(sid: str, user: dict = role("officer")):
    """What the made-up customer says, for practice conversations."""
    s = sv.mine(user, sid, editing=False)
    return sample(s["loan"], s["language"])


class Said(BaseModel):
    text: str = Field(max_length=2000)


@app.post("/api/sessions/{sid}/said")
async def session_said(sid: str, b: Said, user: dict = role("officer")):
    s = sv.mine(user, sid)
    out = await sv.hear(user, s, b.text, state["brain"])
    return {**out, "session": await sv.view(s)}


@app.post("/api/sessions/{sid}/audio")
async def session_audio(sid: str, audio: UploadFile = File(), user: dict = role("officer")):
    s = sv.mine(user, sid)
    if s["status"] != "listening":
        raise Problem("The customer has not agreed to listening, so fill in the form by hand.")
    if not speech.available():
        raise Problem("Speech reading is not installed. Run ./start.sh --voice once to add it.", 501)
    data = await _file(audio)
    try:
        text, spoken = await asyncio.to_thread(speech.to_text, data, s["language"])
    except Exception as e:  # model download, bad audio, out of memory: the officer can still type
        raise Problem(f"That recording could not be turned into text ({type(e).__name__}). Try again or type it.", 422) from None
    s = sv.mine(user, sid)  # it may have changed while the audio was being read
    out = await sv.hear(user, s, text, state["brain"], spoken)
    return {**out, "session": await sv.view(s)}


class Language(BaseModel):
    language: str


@app.post("/api/sessions/{sid}/language")
async def session_language(sid: str, b: Language, user: dict = role("officer")):
    return await sv.view(sv.set_language(user, sv.mine(user, sid), b.language))


class Value(BaseModel):
    key: str
    value: str | int | float


@app.post("/api/sessions/{sid}/field")
async def session_field(sid: str, b: Value, user: dict = role("officer")):
    return await sv.view(sv.set_field(user, sv.mine(user, sid), b.key, b.value))


class Score(BaseModel):
    score: int


@app.post("/api/sessions/{sid}/bureau")
async def session_bureau(sid: str, b: Score, user: dict = role("officer")):
    return await sv.view(sv.practice_bureau(user, sv.mine(user, sid), b.score))


class Number(BaseModel):
    number: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_.-]+$")


async def _backend(name: str, given):
    try:
        return await asyncio.to_thread(company.ask, name, given)
    except company.BackendError as e:
        raise Problem(f"{e}.", 502) from None


@app.post("/api/sessions/{sid}/find")
async def session_find(sid: str, b: Number, user: dict = role("officer")):
    if sv.mine(user, sid)["status"] == "new":
        raise Problem("Ask the customer for consent first.")
    known = await _backend("find_customer", b.number)
    s = sv.mine(user, sid)
    added = sv.found_customer(user, s, b.number, known)
    return {"added": added, "session": await sv.view(s)}


@app.post("/api/sessions/{sid}/bureau/fetch")
async def session_score(sid: str, user: dict = role("officer")):
    s = sv.mine(user, sid)
    v = sv.values(s)
    if s["status"] == "new" or not v.get("applicant_name"):
        raise Problem("Fill in the customer's name first.")
    score = await _backend("credit_score", {"customer_number": s.get("customer_number", ""), "applicant_name": v["applicant_name"], "loan": s["loan"], "loan_amount": v.get("loan_amount")})
    return await sv.view(sv.bureau_score(user, sv.mine(user, sid), score))


@app.get("/api/brought")
async def brought(user: dict = role("officer")):
    """Customers from customers.csv whose officer has not started with them yet."""
    out = []
    for r in get_db().execute("SELECT id FROM saarathi_sessions WHERE officer=? AND case_id IS NULL ORDER BY created_at DESC LIMIT 500", (user["id"],)):
        s = store.load(r["id"])
        if s["status"] == "new" and s.get("brought"):
            out.append({"id": s["id"], "name": s["brought"]["applicant_name"], "loan": sv.loan_of(s).label, "number": s.get("customer_number", "")})
    return out


@app.post("/api/accounts/{cid}/emis")
async def account_emis(cid: str, user: dict = role("service", "collector")):
    _, s = sv._case(cid)
    said = await service_desk.from_backend(user, cid, await _backend("emis", {"case_id": cid, "customer_number": s.get("customer_number", "")}))
    await service_desk.limits(cid)
    return service_desk.view(cid) | {"said": said}


@app.get("/api/ready")
async def ready_now(user: dict = Depends(me)):
    return await company.status(state["brain"].label, speech.available())


@app.post("/api/ready/load")
async def ready_load(user: dict = role("expert", "senior")):
    return await company.load(USERS)


# ---------------------------------------------------------------- any file into the company folder: look, agree, save
KEEPERS = ("expert", "senior")


def _own_data() -> None:
    if not company.own():
        raise Problem("Saarathi is using the made-up customers now. Switch to your own data first.")


@app.post("/api/inbox/look")
async def inbox_look(file: UploadFile | None = File(None), waiting: str = Form("", max_length=200), kind: str = Form("", max_length=20), user: dict = role(*KEEPERS)):
    """What a file is and what was read from it. Nothing is saved."""
    _own_data()
    if file:
        name, data = file.filename or "file", await _file(file)
    else:
        name = waiting
        if name not in _waiting():
            raise Problem("That file is not in company/inbox any more.", 404)
        path = company.FOLDER / "inbox" / name
        if path.stat().st_size > MAX_UPLOAD:
            raise Problem("That file is too big. The limit is 15 MB.", 413)
        data = path.read_bytes()
    try:
        return {"name": name} | await asyncio.to_thread(inbox.look, name, data, dict(USERS), kind)
    except inbox.Unreadable as e:
        raise Problem(str(e), 422) from None


def _waiting() -> list[str]:
    folder = company.FOLDER / "inbox"
    return sorted(p.name for p in folder.iterdir() if p.is_file() and not p.is_symlink() and p.name.lower().endswith(inbox.KINDS))[:50] if folder.is_dir() else []


@app.get("/api/inbox")
async def inbox_waiting(user: dict = role(*KEEPERS)):
    return _waiting() if company.own() else []


class Agreed(BaseModel):
    kind: str = Field(pattern="^(customers|people|rates|circular)$")
    rows: list[dict] = Field([], max_length=inbox.MOST)
    circular: dict = {}
    waiting: str = Field("", max_length=200)


@app.post("/api/inbox/save")
async def inbox_save(b: Agreed, user: dict = role(*KEEPERS)):
    """Saves what a person looked at and agreed to."""
    _own_data()
    async with _saving:
        if b.kind == "circular":
            out = await inbox.save_circular(b.circular, USERS)
        elif b.kind == "customers":
            out = inbox.save_customers(b.rows, USERS)
        else:
            out = {"say": inbox.save_people(b.rows, USERS) if b.kind == "people" else inbox.save_rates(b.rows)}
    if "say" in out:
        ledger.append(None, "FILE_SAVED", {"kind": b.kind, "rows": len(b.rows), "circular": str(b.circular.get("number") or "")[:64]}, actor=user["id"])
        if b.waiting in _waiting():
            done = company.FOLDER / "inbox" / "done"
            done.mkdir(exist_ok=True)
            (company.FOLDER / "inbox" / b.waiting).replace(done / b.waiting)
    return out


_saving = asyncio.Lock()


class Mode(BaseModel):
    mode: str = Field(pattern="^(company|practice)$")


@app.post("/api/ready/mode")
async def ready_mode(b: Mode, user: dict = role("senior")):
    """Asks run.py to start Saarathi again with the company's own data, or with the made-up customers. Nothing is lost either way."""
    if os.environ.get("SAARATHI_RUN") != "1":
        raise Problem(f"Type this in the terminal instead: python run.py {b.mode}, then python run.py")
    (ROOT / "data" / "restart").write_text(b.mode, encoding="utf-8")
    ledger.append(None, "DATA_CHOSEN", {"mode": b.mode}, actor=user["id"])
    asyncio.get_running_loop().call_later(0.7, os.kill, os.getpid(), signal.SIGTERM)
    return {"ok": True}


@app.post("/api/sessions/{sid}/send")
async def session_send(sid: str, user: dict = role("officer")):
    return {"case_id": await sv.send(user, sv.mine(user, sid))}


@app.get("/api/cases")
async def cases(user: dict = Depends(me)):
    return sv.cases()


@app.get("/api/cases/{cid}")
async def case_get(cid: str, user: dict = Depends(me)):
    return await sv.case_view(cid)


class Decision(BaseModel):
    action: str
    version: int
    reason: str = Field("", max_length=1000)
    amount: int | None = None
    months: int | None = None
    tags: list[str] = Field(default_factory=list, max_length=10)


@app.post("/api/cases/{cid}/decide")
async def case_decide(cid: str, b: Decision, user: dict = role("credit", "senior")):
    seen = credit_note.make(await sv.case_view(cid))  # what the person who signs had in front of them
    await sv.decide(user, cid, b.action, b.version, b.reason, b.amount, b.months, b.tags)
    if sv._case(cid)[0]["committed"]:
        credit_note.keep(cid, seen)
    await sv.work_out_fee(cid)
    return await sv.case_view(cid)


class Heard(BaseModel):
    language: str = ""


@app.post("/api/cases/{cid}/heard")
async def case_heard(cid: str, b: Heard | None = None, user: dict = role("officer")):
    sv.terms_heard(user, cid, b.language if b else "")
    return await sv.case_view(cid)


@app.post("/api/cases/{cid}/papers")
async def case_papers(cid: str, b: dict, user: dict = role("cpc")):
    sv.save_papers(user, cid, b)
    return await sv.case_view(cid)


@app.post("/api/cases/{cid}/practice-papers")
async def case_practice(cid: str, matching: bool = True, user: dict = role("cpc")):
    _, s = sv._case(cid)
    return papers.practice(s, matching)


@app.post("/api/read-paper")
async def read_paper(paper: UploadFile = File(), user: dict = role("cpc")):
    return await asyncio.to_thread(papers.read, paper.filename or "", await _file(paper))


class Tick(BaseModel):
    item: str
    done: bool


@app.post("/api/cases/{cid}/tick")
async def case_tick(cid: str, b: Tick, user: dict = role("cpc")):
    sv.tick(user, cid, b.item, b.done)
    return await sv.case_view(cid)


@app.post("/api/cases/{cid}/release")
async def case_release(cid: str, part: int | None = None, user: dict = role("cpc")):
    await sv.pay(user, cid, part)
    return await sv.case_view(cid)


# ---------------------------------------------------------------- the customer's papers, the visit note and the letter
@app.post("/api/sessions/{sid}/paper")
async def session_paper(sid: str, paper: UploadFile = File(), user: dict = role("officer")):
    data = await _file(paper)
    s = sv.mine(user, sid)
    out = await evidence.read_paper(user, s, paper.filename or "", data)
    return out | {"session": await sv.view(sv.mine(user, sid))}


@app.post("/api/sessions/{sid}/practice-paper")
async def session_practice_paper(sid: str, good: bool = True, user: dict = role("officer")):
    s = sv.mine(user, sid)
    out = await evidence.read_paper(user, s, *evidence.practice_paper(s, good))
    return out | {"session": await sv.view(sv.mine(user, sid))}


async def _practice_set(user: dict, load, good: bool) -> None:
    for name, data in evidence.practice_set(load(), good):
        await evidence.read_paper(user, load(), name, data)


@app.post("/api/sessions/{sid}/practice-set")
async def session_practice_set(sid: str, good: bool = True, user: dict = role("officer")):
    await _practice_set(user, lambda: sv.mine(user, sid), good)
    return await sv.view(sv.mine(user, sid))


@app.delete("/api/sessions/{sid}/paper/{sha}")
async def session_paper_out(sid: str, sha: str, user: dict = role("officer")):
    await evidence.remove_paper(user, sv.mine(user, sid), sha)
    return await sv.view(sv.mine(user, sid))


ADDS = ("officer", "credit", "cpc", "legal", "technical")  # who may add a document to a loan that was sent


@app.post("/api/cases/{cid}/documents")
async def case_document(cid: str, paper: UploadFile = File(), user: dict = role(*ADDS)):
    data = await _file(paper)
    out = await evidence.read_paper(user, evidence.for_case(user, cid), paper.filename or "", data)
    return out | {"case": await sv.case_view(cid)}


@app.post("/api/cases/{cid}/practice-documents")
async def case_practice_set(cid: str, good: bool = True, user: dict = role(*ADDS)):
    await _practice_set(user, lambda: evidence.for_case(user, cid), good)
    return await sv.case_view(cid)


@app.delete("/api/cases/{cid}/documents/{sha}")
async def case_document_out(cid: str, sha: str, user: dict = role(*(x for x in ADDS if x != "credit"))):  # not the person who approves
    await evidence.remove_paper(user, evidence.for_case(user, cid), sha)
    return await sv.case_view(cid)


class Note(BaseModel):
    note: str = Field(max_length=3000)


@app.post("/api/cases/{cid}/note")
async def case_note(cid: str, b: Note, user: dict = role("officer", "credit")):
    evidence.visit_note(user, cid, b.note)
    return await sv.case_view(cid)


async def _words(audio: UploadFile, language: str) -> tuple[str, str]:
    """Staff speaking about a case. The recording is turned into text here and forgotten."""
    if language not in LANGS:
        raise Problem("Choose Tamil, Telugu, Hindi or English.", 422)
    if not speech.available():
        raise Problem("Speech reading is not installed. Run ./start.sh --voice once to add it. Until then, type it.", 501)
    data = await _file(audio)
    try:
        return await asyncio.to_thread(speech.to_text, data, language)
    except Exception as e:
        raise Problem(f"That recording could not be turned into text ({type(e).__name__}). Try again or type it.", 422) from None


@app.post("/api/cases/{cid}/spoken-note")
async def case_spoken_note(cid: str, audio: UploadFile = File(), language: str = Form("en"), user: dict = role("officer", "credit")):
    """Gives back text for the note box. Nothing is saved until a person has read it."""
    _, s = sv._case(cid)
    text, _ = await _words(audio, language)
    return mixed.note_in_english(text, sv.loan_of(s))


@app.post("/api/questions/spoken")
async def question_spoken(audio: UploadFile = File(), language: str = Form("en"), user: dict = Depends(me)):
    text, spoken = await _words(audio, language)
    return {"text": text, "language": spoken}


class Question(BaseModel):
    kind: str = Field(pattern="^(case|account|project|dealer|request)$")
    id: str = Field(max_length=64)
    question: str = Field(max_length=300)


@app.post("/api/questions")
async def question(b: Question, user: dict = Depends(me)):
    """Answers from the record itself, for people who may open that record."""
    allowed = {"account": desk_, "project": team, "dealer": dealer_team}.get(b.kind)
    if allowed and user["role"] not in allowed:
        raise Problem("This record is for other people.", 403)
    if b.kind == "case":
        v = await sv.case_view(b.id)
    elif b.kind == "account":
        await service_desk.limits(b.id)
        v = service_desk.view(b.id)
    else:
        v = custom.view(user, b.id) if b.kind == "request" else {"project": project_desk, "dealer": dealer_desk}[b.kind].view(b.id)
    return asking.answer(b.kind, v, b.question, user, {u["role"]: u for u in USERS.values()}) | {"try": asking.TRY[b.kind]}


@app.get("/api/today/board")
async def today_board(user: dict = Depends(me)):
    return await today_.board(user, set(USERS))


@app.get("/api/today")
async def today(user: dict = Depends(me)):
    return await today_.today(user)


@app.get("/api/cases/{cid}/practice-note")
async def case_practice_note(cid: str, user: dict = role("officer", "credit")):
    return {"note": evidence.practice_note(cid)}


@app.get("/api/cases/{cid}/credit-note")
async def case_credit_note(cid: str, user: dict = role("credit", "senior", "cpc")):
    return await credit_note.note(cid)


@app.get("/api/cases/{cid}/letter")
async def case_letter(cid: str, user: dict = role("officer", "credit", "senior", "cpc", "service")):
    await sv.work_out_fee(cid)
    return sv.letter(cid)


# ---------------------------------------------------------------- overview and records
heads = ("credit", "senior", "expert", "collhead", "cpc")


@app.get("/api/overview")
async def get_overview(user: dict = role("credit", "senior", "cpc")):
    return await overview.with_documents(overview.overview())


@app.get("/api/records/history")
async def records_history(q: str = Query("", max_length=80), user: dict = role(*heads)):
    return overview.history(q)


@app.get("/api/records/learning")
async def records_learning(user: dict = role(*heads)):
    return overview.learning()


@app.get("/api/records/system")
async def records_system(user: dict = role(*heads)):
    return await overview.system(state["policy"], state["brain"], speech.available())


@app.get("/api/records/limits")
async def records_limits(user: dict = role(*heads)):
    return overview.limits_to_try()


class WhatIf(BaseModel):
    app: str
    limit: str
    value: float


@app.post("/api/records/what-if")
async def records_what_if(b: WhatIf, user: dict = role(*heads)):
    return await overview.what_if(b.app, b.limit, b.value)


# ---------------------------------------------------------------- requests set up on screen
class ProjectDecision(BaseModel):
    action: str
    rev: int
    reason: str = Field("", max_length=1000)
    value: int | None = None


@app.get("/api/setups")
async def setups(user: dict = Depends(me)):
    all_ = user["role"] in ("expert", "senior")
    return {"setups": [s for s in custom.setups() if all_ or s["state"] == "on" and s["fills"] == user["role"]], "fills": custom.FILLS, "decides": custom.DECIDES, "types": custom.TYPES, "ops": custom.OPS}


@app.post("/api/setups", status_code=201)
async def setup_add(b: dict, user: dict = role("expert")):
    return {"code": await custom.set_up(user, b)}


class Switch(BaseModel):
    on: bool


@app.post("/api/setups/{code}/switch")
async def setup_switch(code: str, b: Switch, user: dict = role("senior", "expert")):
    if b.on and user["role"] != "senior":
        raise Problem("The senior credit head turns this on.", 403)
    custom.switch(user, code, b.on)
    return custom.setup(code)


@app.post("/api/setups/{code}/test")
async def setup_test(code: str, b: dict, user: dict = role("expert", "senior")):
    return custom.test(code, b)


@app.get("/api/requests")
async def requests(user: dict = Depends(me)):
    return custom.listing(user)


class NewRequest(BaseModel):
    code: str
    about: str = Field(max_length=200)
    data: dict


@app.post("/api/requests", status_code=201)
async def request_new(b: NewRequest, user: dict = Depends(me)):
    return custom.view(user, await custom.ask(user, b.code, b.about, b.data))


@app.get("/api/requests/{pid}")
async def request_get(pid: str, user: dict = Depends(me)):
    return custom.view(user, pid)


@app.post("/api/requests/{pid}/items/{code}")
async def request_fill(pid: str, code: str, b: dict, user: dict = Depends(me)):
    await custom.DESK.fill(user, pid, code, b)
    return custom.view(user, pid)


@app.post("/api/requests/{pid}/items/{code}/decide")
async def request_decide_custom(pid: str, code: str, b: ProjectDecision, user: dict = Depends(me)):
    await custom.DESK.decide(user, pid, code, b.action, b.rev, b.reason, b.value)
    return custom.view(user, pid)


# ---------------------------------------------------------------- after the loan
desk_ = ("service", "credit", "senior", "cpc", "collector", "collhead")


@app.get("/api/accounts")
async def accounts(user: dict = role(*desk_)):
    return service_desk.accounts()


@app.get("/api/accounts/{cid}")
async def account(cid: str, user: dict = role(*desk_)):
    await service_desk.limits(cid)
    return service_desk.view(cid)


class Months(BaseModel):
    paid: int = Field(ge=0, le=360)
    missed: int = Field(ge=0, le=12)


@app.post("/api/accounts/{cid}/months")
async def account_months(cid: str, b: Months, user: dict = role("service", "collector")):
    await service_desk.move_on(user, cid, b.paid, b.missed)
    await service_desk.limits(cid)
    acc = service_desk._account(cid)[0]
    overview.note_outcome(cid, acc["overdue"], acc["run"])
    return service_desk.view(cid)


@app.get("/api/accounts/{cid}/requests/{kind}/practice")
async def request_practice(cid: str, kind: str, good: bool = True, user: dict = role("service", "collector")):
    return service_desk._does(kind).practice(service_desk._kind(kind), service_desk._account(cid)[0], good)


@app.post("/api/accounts/{cid}/requests/{kind}")
async def request_ask(cid: str, kind: str, b: dict, user: dict = role("service", "collector")):
    await service_desk.ask(user, cid, kind, b)
    return service_desk.view(cid)


class RequestDecision(BaseModel):
    action: str
    rev: int
    reason: str = Field("", max_length=1000)
    value: float | None = None


@app.post("/api/accounts/{cid}/requests/{kind}/decide")
async def request_decide(cid: str, kind: str, b: RequestDecision, user: dict = role("service", "credit", "senior", "collector", "collhead")):
    await service_desk.decide(user, cid, kind, b.action, b.rev, b.reason, b.value)
    return service_desk.view(cid)


class CustomerAnswer(BaseModel):
    rev: int
    agreed: bool = False


@app.post("/api/accounts/{cid}/requests/{kind}/answer")
async def request_answer(cid: str, kind: str, b: CustomerAnswer, user: dict = role("service", "collector")):
    await service_desk.answered(user, cid, kind, b.rev, b.agreed)
    return service_desk.view(cid)


@app.post("/api/accounts/{cid}/requests/{kind}/withdraw")
async def request_withdraw(cid: str, kind: str, b: CustomerAnswer, user: dict = role("service", "collector")):
    service_desk.withdraw(user, cid, kind, b.rev)
    return service_desk.view(cid)


class Closing(BaseModel):
    kind: str = Field("close", pattern="^(close|settle)$")
    rev: int
    amount: int


@app.post("/api/accounts/{cid}/close")
async def account_close(cid: str, b: Closing, user: dict = role("cpc")):
    await service_desk.settle(user, cid, b.rev, b.amount, b.kind)
    return service_desk.view(cid)


class Call(BaseModel):
    hour: int
    outcome: str


@app.post("/api/accounts/{cid}/call")
async def account_call(cid: str, b: Call, user: dict = role("collector")):
    await service_desk.contact(user, cid, b.hour, b.outcome)
    return service_desk.view(cid)


class AfterPaper(BaseModel):
    key: str
    got: bool


@app.post("/api/accounts/{cid}/after")
async def account_after(cid: str, b: AfterPaper, user: dict = role("cpc")):
    service_desk.after_paper(user, cid, b.key, b.got)
    return service_desk.view(cid)


@app.post("/api/accounts/{cid}/pay-more")
async def account_pay_more(cid: str, b: CustomerAnswer, user: dict = role("cpc")):
    service_desk.pay_more(user, cid, b.rev)
    return service_desk.view(cid)


class Returned(BaseModel):
    item: int
    done: bool


@app.post("/api/accounts/{cid}/papers")
async def account_papers(cid: str, b: Returned, user: dict = role("cpc")):
    service_desk.return_paper(user, cid, b.item, b.done)
    return service_desk.view(cid)


# ---------------------------------------------------------------- builder projects
team = ("projects", "legal", "technical", "credit", "senior", "cpc")


@app.get("/api/projects")
async def projects(user: dict = role(*team)):
    return project_desk.listing()


@app.post("/api/projects", status_code=201)
async def project_add(b: dict, user: dict = role("projects")):
    return project_desk.view(project_desk.add(user, b))


@app.get("/api/projects/{pid}")
async def project(pid: str, user: dict = role(*team)):
    return project_desk.view(pid)


@app.get("/api/projects/{pid}/practice/{kind}")
async def project_practice(pid: str, kind: str, good: bool = True, user: dict = role("projects", "legal", "technical")):
    if kind != "work":
        project_desk._kind(kind)
    return pj.practice(kind, project_desk.load(pid), good)


@app.post("/api/projects/{pid}/items/{kind}")
async def project_fill(pid: str, kind: str, b: dict, user: dict = role("projects", "legal")):
    await project_desk.fill(user, pid, kind, b)
    return project_desk.view(pid)


@app.post("/api/projects/{pid}/items/{kind}/decide")
async def project_decide(pid: str, kind: str, b: ProjectDecision, user: dict = role("legal", "credit", "senior")):
    await project_desk.decide(user, pid, kind, b.action, b.rev, b.reason, b.value)
    return project_desk.view(pid)


@app.post("/api/projects/{pid}/work")
async def project_work(pid: str, b: dict, user: dict = role("technical")):
    await project_desk.certify(user, pid, b)
    return project_desk.view(pid)


class Rev(BaseModel):
    rev: int


@app.post("/api/projects/{pid}/release")
async def project_release(pid: str, b: Rev, user: dict = role("cpc")):
    await project_desk.release(user, pid, b.rev)
    return project_desk.view(pid)


class Why(BaseModel):
    reason: str = Field("", max_length=1000)


@app.post("/api/projects/{pid}/stop")
async def project_stop(pid: str, b: Why, user: dict = role(*project_desk.MAY_STOP)):
    project_desk.stop(user, pid, b.reason)
    return project_desk.view(pid)


@app.post("/api/projects/{pid}/restart")
async def project_restart(pid: str, b: Why, user: dict = role("senior")):
    project_desk.restart(user, pid, b.reason)
    return project_desk.view(pid)


# ---------------------------------------------------------------- dealers
dealer_team = ("projects", "credit", "senior", "cpc")


@app.get("/api/dealers")
async def dealers(user: dict = role(*dealer_team)):
    return dealer_desk.listing()


@app.post("/api/dealers", status_code=201)
async def dealer_add(b: dict, user: dict = role("projects")):
    return dealer_desk.view(dealer_desk.add(user, b))


@app.get("/api/dealers/{pid}")
async def dealer(pid: str, user: dict = role(*dealer_team)):
    return dealer_desk.view(pid)


@app.get("/api/dealers/{pid}/practice/{kind}")
async def dealer_practice(pid: str, kind: str, good: bool = True, user: dict = role("projects")):
    dealer_desk.DESK.kind(kind)
    return dl.practice(kind, dealer_desk.DESK.load(pid), good)


@app.post("/api/dealers/{pid}/items/{kind}")
async def dealer_fill(pid: str, kind: str, b: dict, user: dict = role("projects")):
    await dealer_desk.DESK.fill(user, pid, kind, b)
    return dealer_desk.view(pid)


@app.post("/api/dealers/{pid}/items/{kind}/decide")
async def dealer_decide(pid: str, kind: str, b: ProjectDecision, user: dict = role("credit", "senior")):
    await dealer_desk.DESK.decide(user, pid, kind, b.action, b.rev, b.reason, b.value)
    return dealer_desk.view(pid)


@app.post("/api/dealers/{pid}/release")
async def dealer_pay(pid: str, b: Rev, user: dict = role("cpc")):
    await dealer_desk.pay(user, pid, b.rev)
    return dealer_desk.view(pid)


class PaidBack(BaseModel):
    rev: int
    advance: int
    amount: int


@app.post("/api/dealers/{pid}/paid-back")
async def dealer_paid_back(pid: str, b: PaidBack, user: dict = role("cpc")):
    dealer_desk.paid_back(user, pid, b.rev, b.advance, b.amount)
    return dealer_desk.view(pid)


class Days(BaseModel):
    days: int = Field(ge=1, le=365)


@app.post("/api/dealers/{pid}/days")
async def dealer_days(pid: str, b: Days, user: dict = role("projects")):
    dealer_desk.days_pass(user, pid, b.days)
    return dealer_desk.view(pid)


@app.post("/api/dealers/{pid}/stop")
async def dealer_stop(pid: str, b: Why, user: dict = role(*dealer_desk.MAY_STOP)):
    dealer_desk.DESK.stop(user, pid, b.reason)
    return dealer_desk.view(pid)


@app.post("/api/dealers/{pid}/restart")
async def dealer_restart(pid: str, b: Why, user: dict = role("senior")):
    dealer_desk.DESK.restart(user, pid, b.reason)
    return dealer_desk.view(pid)


class Link(BaseModel):
    project: str


@app.post("/api/cases/{cid}/project")
async def case_project(cid: str, b: Link, user: dict = role("legal")):
    await property_desk.use_project(user, cid, b.project)
    return await sv.case_view(cid)


# ---------------------------------------------------------------- the property
@app.post("/api/cases/{cid}/checks/{key}")
async def check_save(cid: str, key: str, b: dict, user: dict = role("legal", "technical", "officer", "cpc")):
    await property_desk.save(user, cid, key, b)
    return await sv.case_view(cid)


@app.get("/api/cases/{cid}/checks/{key}/practice")
async def check_practice(cid: str, key: str, good: bool = True, user: dict = role("legal", "technical", "officer", "cpc")):
    _, s = sv._case(cid)
    if key not in pr.CHECKS:
        raise Problem("That check does not exist.", 404)
    return pr.practice(pr.CHECKS[key], s, good)


class CheckDecision(BaseModel):
    action: str
    rev: int
    reason: str = Field("", max_length=1000)
    value: int | None = None


@app.post("/api/cases/{cid}/checks/{key}/decide")
async def check_decide(cid: str, key: str, b: CheckDecision, user: dict = role("legal", "technical", "senior", "officer", "cpc")):
    await property_desk.decide(user, cid, key, b.action, b.rev, b.reason, b.value)
    return await sv.case_view(cid)


@app.post("/api/cases/{cid}/fixed")
async def case_fixed(cid: str, user: dict = role("officer")):
    property_desk.fixed(user, cid)
    return await sv.case_view(cid)


class Work(BaseModel):
    part: int
    done: int
    visited: str


@app.post("/api/cases/{cid}/work")
async def case_work(cid: str, b: Work, user: dict = role("technical")):
    property_desk.certify(user, cid, b.part, b.done, b.visited)
    return await sv.case_view(cid)


@app.post("/api/cases/{cid}/condition")
async def case_condition(cid: str, b: Tick, user: dict = role("cpc")):
    property_desk.condition(user, cid, b.item, b.done)
    return await sv.case_view(cid)


@app.get("/api/policy-map")
async def policy_map(user: dict = Depends(me)):
    return await sv.policy_map()


# ---------------------------------------------------------------- SF Intelligence
@app.get("/api/brain")
async def brain_state(user: dict = Depends(me)):
    return {"running": await brain.running(), "areas": brain.AREAS}


class Question(BaseModel):
    question: str = Field(min_length=2, max_length=1000)


@app.post("/api/brain/ask")
async def brain_ask(b: Question, user: dict = Depends(me)):
    return await answers.clearer(user, b.question, await brain.ask(user, b.question), state["brain"])


# ---------------------------------------------------------------- the AI model
class AiChoice(BaseModel):
    use: str = Field(max_length=20)
    model: str = Field("", max_length=120)
    url: str = Field("", max_length=300)
    key: str = Field("", max_length=400)


@app.get("/api/ai")
async def ai_now(user: dict = Depends(me)):
    return await asyncio.to_thread(ai_choice.view, state["brain"])


@app.post("/api/ai")
async def ai_use(b: AiChoice, user: dict = role(ai_choice.WHO)):
    state["brain"], tried = await ai_choice.use(user, b.model_dump(), state["brain"])
    return ai_choice.view(state["brain"]) | tried


@app.get("/api/ai/here")
async def ai_here(user: dict = Depends(me)):
    return await brains.on_this_computer()


@app.post("/api/ai/models")
async def ai_models(b: AiChoice, user: dict = role(ai_choice.WHO)):
    return await ai_choice.models(b.model_dump())


@app.post("/api/ai/forget")
async def ai_forget(b: AiChoice, user: dict = role(ai_choice.WHO)):
    ai_choice.forget(user, b.use, state["brain"])
    return ai_choice.view(state["brain"])


class Doubt(BaseModel):
    question: str = Field(min_length=2, max_length=1000)
    answer: str = Field("", max_length=4000)
    confidence: float = Field(0, ge=0, le=1)


@app.post("/api/brain/doubt")
async def brain_doubt(b: Doubt, user: dict = Depends(me)):
    return (await brain.call(user, "POST", "/flag", json={"query": b.question, "answer": b.answer, "confidence": b.confidence, "access_tier": brain.tier(user)})).json()


@app.get("/api/brain/circulars")
async def brain_circulars(q: str = Query("", max_length=300), user: dict = Depends(me)):
    return (await brain.call(user, "GET", "/circulars", params={"q": q})).json()


@app.get("/api/brain/circular")
async def brain_circular(id: str = Query(min_length=3, max_length=64), q: str = Query("", max_length=1000), user: dict = Depends(me)):
    return (await brain.call(user, "GET", "/circulars/" + quote(id, safe="/"), params={"q": q})).json()


@app.get("/api/brain/review")
async def brain_review(user: dict = role("expert")):
    paths = {"tickets": "/sme/queue", "documents": "/documents", "incidents": "/security/incidents", "metrics": "/metrics"}
    got = await asyncio.gather(*(brain.call(user, "GET", p) for p in paths.values()))
    return {k: r.json() if k == "metrics" else r.json()[k] for k, r in zip(paths, got)}


class Answer(BaseModel):
    ticket: str = Field(max_length=64)
    approve: bool
    answer: str = Field("", max_length=4000)
    circular: str = Field("", max_length=64)
    area: str = "Operations"
    replaces: str = Field("", max_length=64)


def _area(area: str) -> str:
    if area not in brain.AREAS:
        raise Problem("Choose an area from the list.", 422)
    return area


def _number(circular: str) -> str:
    if len(circular.strip()) < 3 or circular.strip().upper().startswith(("DEFAULT/", "FALLBACK/")):  # those names mean "no circular"
        raise Problem("Enter the circular number.", 422)
    return circular.strip()


@app.post("/api/brain/answer")
async def brain_answer(b: Answer, user: dict = role("expert")):
    body = {"ticket_id": b.ticket, "action": "APPROVE" if b.approve else "REJECT", "reviewed_by": user["id"], "department": _area(b.area)}
    if b.approve:
        body |= {"corrected_answer": b.answer, "circular_number": _number(b.circular), "supersedes_circular": b.replaces}
    out = (await brain.call(user, "POST", "/sme/decision", json=body)).json()
    brain.changed(user, "POLICY_ANSWER_APPROVED" if b.approve else "POLICY_QUESTION_REJECTED", {"ticket": b.ticket, "circular": b.circular, "area": b.area, "replaces": b.replaces})
    return out


class Rule(BaseModel):
    question: str = Field(min_length=5, max_length=500)
    rule: str = Field(min_length=10, max_length=4000)
    circular: str = Field(max_length=64)
    area: str
    managers_only: bool = False
    replaces: str = Field("", max_length=64)


@app.post("/api/brain/rule")
async def brain_rule(b: Rule, user: dict = role("expert")):
    out = (await brain.call(user, "POST", "/sme/teach", json={"rule_text": b.rule, "sample_question": b.question, "circular_number": _number(b.circular), "department": _area(b.area),
           "access_tier": "manager" if b.managers_only else "general", "supersedes_circular": b.replaces, "reviewed_by": user["id"]})).json()
    brain.changed(user, "POLICY_RULE_ADDED", {"circular": b.circular, "area": b.area, "replaces": b.replaces})
    return out


@app.post("/api/brain/upload")
async def brain_upload(file: UploadFile = File(), circular: str = Form(max_length=64), area: str = Form(), managers_only: bool = Form(False), replaces: str = Form("", max_length=64), user: dict = role("expert")):
    out = (await brain.call(user, "POST", "/ingest", files={"files": (file.filename or "circular.txt", await _file(file))},
           data={"circular_number": _number(circular), "department": _area(area), "access_tier": "manager" if managers_only else "general", "supersedes_circular": replaces})).json()["files"][0]
    if out["status"] == "SKIPPED_DUPLICATE":
        raise Problem("This file was already added.")
    brain.changed(user, "POLICY_CIRCULAR_UPLOADED", {"circular": circular, "area": area, "file": file.filename, "replaces": replaces})
    return out


@app.get("/api/audit")
async def audit(user: dict = Depends(me)):
    return ledger.verify()


# ---------------------------------------------------------------- plug-in
class Teach(BaseModel):
    host: str = Field(max_length=200)
    field: str = Field(max_length=60)
    selector: str = Field(max_length=300)


@app.get("/api/plugin/people")
async def plugin_people(user: dict = Depends(me)):
    return await entry.people(user)


@app.get("/api/plugin/work/{rid}")
async def plugin_work(rid: str, user: dict = Depends(me)):
    """What this person has to enter in the other system for one record."""
    return await entry.work(user, rid)


@app.get("/api/plugin/cases/{cid}")
async def plugin_case(cid: str, user: dict = Depends(me)):
    c, s = sv._case(cid)
    return {"id": cid, "name": c["applicant_name"], "loan": sv.loan_of(s).label, "rows": sv.plugin_rows(s)}


@app.get("/api/plugin/sessions/{sid}")
async def plugin_session(sid: str, user: dict = role("officer")):
    s = sv.mine(user, sid, editing=False)
    return {"id": s["case_id"] or sid, "name": sv.values(s).get("applicant_name") or "New customer", "loan": sv.loan_of(s).label, "rows": sv.plugin_rows(s)}


class FromPage(BaseModel):
    values: dict[str, str] = Field(max_length=60)


@app.post("/api/sessions/{sid}/from-page")
async def session_from_page(sid: str, b: FromPage, user: dict = role("officer")):
    return {"filled": sv.from_page(user, sv.mine(user, sid), b.values)}


@app.get("/api/plugin/map")
async def plugin_map(host: str, user: dict = Depends(me)):
    return {r["field"]: r["selector"] for r in get_db().execute("SELECT field, selector FROM saarathi_maps WHERE host=?", (host,))}


@app.post("/api/plugin/map")
async def plugin_teach(b: Teach, user: dict = Depends(me)):
    get_db().execute("INSERT INTO saarathi_maps(host,field,selector,by_user) VALUES(?,?,?,?) ON CONFLICT(host,field) DO UPDATE SET selector=excluded.selector, by_user=excluded.by_user",
                     (b.host, b.field, b.selector, user["id"]))
    ledger.append(None, "PLUGIN_FIELD_TAUGHT", b.model_dump(), actor=user["id"])
    return {"ok": True}


for path, page in {"/": "index", "/today": "today", "/field": "field", "/desk": "desk", "/map": "map", "/ask": "ask", "/expert": "expert", "/checks": "checks", "/accounts": "accounts", "/projects": "projects", "/dealers": "dealers", "/overview": "overview", "/records": "records", "/requests": "requests", "/letter": "letter", "/note": "note", "/look": "look", "/ai": "ai", "/ready": "ready", "/panel": "panel", "/demo/new": "demo_new", "/demo/old": "demo_old"}.items():
    app.add_api_route(path, (lambda p: (lambda: FileResponse(WEB / f"{p}.html", headers={"Cache-Control": "no-cache"})))(page), include_in_schema=False)
class Fresh(StaticFiles):
    """The browser asks each time whether a script, style or picture is newer, so a change is seen at once."""

    def file_response(self, *a, **kw):
        r = super().file_response(*a, **kw)
        r.headers["Cache-Control"] = "no-cache"
        return r


app.mount("/web", Fresh(directory=WEB), name="web")
