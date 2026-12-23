"""Append-only, SHA-256 hash-chained audit ledger (tamper-evident)."""
from __future__ import annotations

import hashlib
import json
import time
from typing import Optional

from config.db import get_db, locked

GENESIS = "0" * 64


def _init():
    get_db().execute("""CREATE TABLE IF NOT EXISTS audit_ledger(
        seq INTEGER PRIMARY KEY, ts REAL NOT NULL, case_id TEXT, actor TEXT NOT NULL, event_type TEXT NOT NULL,
        payload TEXT NOT NULL, prev_hash TEXT NOT NULL, hash TEXT NOT NULL)""")
    get_db().execute("CREATE INDEX IF NOT EXISTS ix_audit_case ON audit_ledger(case_id)")


def _digest(seq, ts, case_id, actor, event_type, payload, prev):
    return hashlib.sha256(f"{seq}|{ts!r}|{case_id}|{actor}|{event_type}|{payload}|{prev}".encode()).hexdigest()


def append(case_id: Optional[str], event_type: str, payload: dict, actor: str = "system") -> dict:
    _init()
    body = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    with locked() as db:
        last = db.execute("SELECT seq, hash FROM audit_ledger ORDER BY seq DESC LIMIT 1").fetchone()
        seq, prev = (last["seq"] + 1, last["hash"]) if last else (1, GENESIS)
        ts = time.time()
        h = _digest(seq, ts, case_id, actor, event_type, body, prev)
        db.execute("INSERT INTO audit_ledger(seq,ts,case_id,actor,event_type,payload,prev_hash,hash) VALUES(?,?,?,?,?,?,?,?)", (seq, ts, case_id, actor, event_type, body, prev, h))
    return {"seq": seq, "hash": h, "prev_hash": prev}


def verify() -> dict:
    _init()
    prev, n = GENESIS, 0
    for r in get_db().execute("SELECT * FROM audit_ledger ORDER BY seq"):
        n += 1
        if r["prev_hash"] != prev or _digest(r["seq"], r["ts"], r["case_id"], r["actor"], r["event_type"], r["payload"], r["prev_hash"]) != r["hash"]:
            return {"valid": False, "checked": n, "first_bad_seq": r["seq"], "head": prev}
        prev = r["hash"]
    return {"valid": True, "checked": n, "first_bad_seq": None, "head": prev}


def entries(case_id: Optional[str] = None, limit: int = 200, event_type: Optional[str] = None) -> list[dict]:
    _init()
    q, args = "SELECT * FROM audit_ledger", []
    cond = []
    if case_id:
        cond.append("case_id=?")
        args.append(case_id)
    if event_type:
        cond.append("event_type=?")
        args.append(event_type)
    if cond:
        q += " WHERE " + " AND ".join(cond)
    q += " ORDER BY seq DESC LIMIT ?"
    out = []
    for r in get_db().execute(q, (*args, limit)):
        d = dict(r)
        d["payload"] = json.loads(d["payload"])
        out.append(d)
    return out
