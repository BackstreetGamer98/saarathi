"""Sessions in the shared database. Consent clips and the running transcript are encrypted on disk."""
from __future__ import annotations

import json
import os
import threading
import time
import uuid

from cryptography.fernet import Fernet

from config.db import get_db, locked
from config.settings import settings
from pathlib import Path

_key_lock = threading.Lock()


def secret(name: str) -> bytes:
    path = Path(settings.db_path).parent / f"{name}.key"
    with _key_lock:
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(Fernet.generate_key())
        return path.read_bytes()


def seal(data: bytes) -> bytes:
    return Fernet(secret("saarathi")).encrypt(data)


def unseal(data: bytes) -> bytes:
    return Fernet(secret("saarathi")).decrypt(data)


def init() -> None:
    get_db().execute("""CREATE TABLE IF NOT EXISTS saarathi_sessions(id TEXT PRIMARY KEY, officer TEXT NOT NULL, case_id TEXT, body TEXT NOT NULL,
        transcript BLOB, clip BLOB, created_at REAL NOT NULL, updated_at REAL NOT NULL)""")
    get_db().execute("CREATE TABLE IF NOT EXISTS saarathi_maps(host TEXT NOT NULL, field TEXT NOT NULL, selector TEXT NOT NULL, by_user TEXT, PRIMARY KEY(host, field))")


def create(officer: str, language: str, loan: str) -> dict:
    now = time.time()
    s = {"id": "S-" + uuid.uuid4().hex[:8].upper(), "officer": officer, "language": language, "loan": loan, "status": "new", "case_id": None, "bureau": None, "asked": "applicant_name", "fields": {}}
    get_db().execute("INSERT INTO saarathi_sessions(id,officer,body,created_at,updated_at) VALUES(?,?,?,?,?)", (s["id"], officer, json.dumps(s), now, now))
    return s


def _read(r) -> dict | None:
    s = json.loads(r["body"]) if r else None
    if s and "loan" not in s:  # from before there was more than one loan: always a used commercial vehicle
        s["loan"] = "cv"
        s["fields"].setdefault("condition", {"value": "Used", "state": "amber" if not s["case_id"] else "green", "source": "typed"})
    return s


def load(sid: str) -> dict | None:
    r = get_db().execute("SELECT body FROM saarathi_sessions WHERE id=?", (sid,)).fetchone()
    return _read(r)


def save(s: dict) -> None:
    get_db().execute("UPDATE saarathi_sessions SET body=?, case_id=?, updated_at=? WHERE id=?", (json.dumps(s, ensure_ascii=False), s["case_id"], time.time(), s["id"]))


def for_case(case_id: str) -> dict | None:
    r = get_db().execute("SELECT body FROM saarathi_sessions WHERE case_id=?", (case_id,)).fetchone()
    return _read(r)


def add_line(sid: str, text: str) -> None:
    with locked() as db:
        lines = transcript(sid) + [text]
        db.execute("UPDATE saarathi_sessions SET transcript=? WHERE id=?", (seal(json.dumps(lines, ensure_ascii=False).encode()), sid))


def transcript(sid: str) -> list[str]:
    r = get_db().execute("SELECT transcript FROM saarathi_sessions WHERE id=?", (sid,)).fetchone()
    return json.loads(unseal(r["transcript"])) if r and r["transcript"] else []


def drop_transcript(sid: str) -> None:
    get_db().execute("UPDATE saarathi_sessions SET transcript=NULL WHERE id=?", (sid,))


def save_clip(sid: str, clip: bytes) -> None:
    get_db().execute("UPDATE saarathi_sessions SET clip=? WHERE id=?", (seal(clip), sid))
