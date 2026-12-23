"""Kural's web server. Run it with ./start.sh, then open http://localhost:8600"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, File, Form, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

import engine.policy_bridge as bridge
from config.db import get_db
from config.settings import ROOT, settings
from kural import papers, service as sv, speech, store
from kural.brains import get_brain
from kural.languages import CONSENT, LANGS, SAMPLES, SPEECH_TAG
from kural.service import Problem
from policy_brain import local
from workflow import ledger
from workflow import state_machine as sm

WEB = ROOT / "web"
USERS = {  # practice people. There are no passwords: this is a demo sign-in, not real security.
    "anitha": {"id": "anitha", "name": "Anitha", "role": "officer", "title": "Field officer"},
    "karthik": {"id": "karthik", "name": "Karthik", "role": "credit", "title": "Credit manager"},
    "meera": {"id": "meera", "name": "Meera", "role": "senior", "title": "Senior credit head"},
    "suresh": {"id": "suresh", "name": "Suresh", "role": "cpc", "title": "CPC head"},
}
MAX_UPLOAD = 15 * 1024 * 1024
state: dict = {}


def prepare() -> None:
    from engine.runtime import bootstrap_rl
    from registry.app_manifest_engine import ensure_catalog, get_app, list_apps
    from seed.seed_data import seed_episodic, seed_oracle
    settings.llm_provider = settings.jev_mode = "offline_sim"
    state["brain"] = get_brain()  # stops here if the chosen brain is not set up
    mode = os.environ.get("POLICY_MODE", "practice")
    if mode not in ("practice", "sf_intelligence"):
        raise RuntimeError("POLICY_MODE must be practice or sf_intelligence")
    state["policy"] = mode
    bridge._bridge = bridge.PolicyBridge(transport=local.transport() if mode == "practice" else None)
    if mode == "practice":
        bridge._bridge.limiter = bridge.RateLimiter(1_000_000)
    ensure_catalog()
    get_app(sv.APP)
    store.init()
    sm._init()
    ledger._init()
    if not get_db().execute("SELECT name FROM sqlite_master WHERE name='episodic_memory'").fetchone() or not get_db().execute("SELECT 1 FROM episodic_memory LIMIT 1").fetchone():
        seed_oracle()
        seed_episodic(list_apps())
    bootstrap_rl(use_cache=True)


@asynccontextmanager
async def lifespan(_: FastAPI):
    await asyncio.to_thread(prepare)
    yield


app = FastAPI(title="Kural", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=os.environ.get("KURAL_HOSTS", "localhost,127.0.0.1,testserver").split(","))


@app.exception_handler(Problem)
async def _problem(_, e):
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
    uid, _, sig = request.cookies.get("kural", "").partition(".")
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
    return {"users": list(USERS.values()), "languages": LANGS, "speech_tags": SPEECH_TAG, "consent": CONSENT, "samples": SAMPLES, "brain": state["brain"].name,
            "speech": speech.available(), "policy": state["policy"], "papers": papers.PAPERS, "ids": papers.IDS}


class Login(BaseModel):
    user: str


@app.post("/api/login")
async def login(b: Login, response: Response):
    if b.user not in USERS:
        raise Problem("That person is not on the practice list.", 404)
    response.set_cookie("kural", f"{b.user}.{_sign(b.user)}", httponly=True, samesite="strict")
    return USERS[b.user]


@app.get("/api/me")
async def who(user: dict = Depends(me)):
    return user


class Start(BaseModel):
    language: str


@app.post("/api/sessions", status_code=201)
async def session_start(b: Start, user: dict = role("officer")):
    return await sv.view(sv.start(user, b.language))


@app.get("/api/sessions/{sid}")
async def session_get(sid: str, user: dict = role("officer")):
    return await sv.view(sv.mine(user, sid, editing=False))


@app.post("/api/sessions/{sid}/consent")
async def session_consent(sid: str, agreed: bool = Form(), method: str = Form(pattern="^(voice|practice)$"), clip: UploadFile | None = File(None), user: dict = role("officer")):
    s = sv.mine(user, sid)
    return await sv.view(sv.consent(user, s, agreed, method, await _file(clip) if clip and agreed else b""))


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
        text = await asyncio.to_thread(speech.to_text, data, s["language"])
    except Exception as e:  # model download, bad audio, out of memory: the officer can still type
        raise Problem(f"That recording could not be turned into text ({type(e).__name__}). Try again or type it.", 422) from None
    s = sv.mine(user, sid)  # it may have changed while the audio was being read
    out = await sv.hear(user, s, text, state["brain"])
    return {**out, "session": await sv.view(s)}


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


@app.post("/api/cases/{cid}/decide")
async def case_decide(cid: str, b: Decision, user: dict = role("credit", "senior")):
    sv.decide(user, cid, b.action, b.version, b.reason)
    return await sv.case_view(cid)


@app.post("/api/cases/{cid}/heard")
async def case_heard(cid: str, user: dict = role("officer")):
    sv.terms_heard(user, cid)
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
async def case_release(cid: str, user: dict = role("cpc")):
    sv.release(user, cid)
    return await sv.case_view(cid)


@app.get("/api/policy-map")
async def policy_map(user: dict = Depends(me)):
    return await sv.policy_map()


@app.get("/api/audit")
async def audit(user: dict = Depends(me)):
    return ledger.verify()


# ---------------------------------------------------------------- plug-in
class Teach(BaseModel):
    host: str = Field(max_length=200)
    field: str = Field(max_length=60)
    selector: str = Field(max_length=300)


@app.get("/api/plugin/cases/{cid}")
async def plugin_case(cid: str, user: dict = Depends(me)):
    return await sv.plugin_fields(cid)


@app.get("/api/plugin/map")
async def plugin_map(host: str, user: dict = Depends(me)):
    return {r["field"]: r["selector"] for r in get_db().execute("SELECT field, selector FROM kural_maps WHERE host=?", (host,))}


@app.post("/api/plugin/map")
async def plugin_teach(b: Teach, user: dict = Depends(me)):
    get_db().execute("INSERT INTO kural_maps(host,field,selector,by_user) VALUES(?,?,?,?) ON CONFLICT(host,field) DO UPDATE SET selector=excluded.selector, by_user=excluded.by_user",
                     (b.host, b.field, b.selector, user["id"]))
    ledger.append(None, "PLUGIN_FIELD_TAUGHT", b.model_dump(), actor=user["id"])
    return {"ok": True}


for path, page in {"/": "index", "/field": "field", "/desk": "desk", "/map": "map", "/demo/new": "demo_new", "/demo/old": "demo_old"}.items():
    app.add_api_route(path, (lambda p: (lambda: FileResponse(WEB / f"{p}.html", headers={"Cache-Control": "no-cache"})))(page), include_in_schema=False)
app.mount("/web", StaticFiles(directory=WEB), name="web")
