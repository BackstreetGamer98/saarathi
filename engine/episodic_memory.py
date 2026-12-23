"""Episodic Case Memory: cosine search over state embeddings, with human reward + T+7d / T+90d outcomes."""
from __future__ import annotations

import json
import time
from typing import Optional

import numpy as np

from config.db import get_db
from rl_core.features import state_embedding


def _init():
    get_db().executescript("""
    CREATE TABLE IF NOT EXISTS episodic_memory(
      id INTEGER PRIMARY KEY AUTOINCREMENT, case_id TEXT, app_code TEXT NOT NULL, attrs_json TEXT NOT NULL, emb_json TEXT NOT NULL,
      action TEXT NOT NULL, kind TEXT, reward REAL NOT NULL, source TEXT NOT NULL, propensity REAL DEFAULT 0.6,
      ftr_7d INTEGER, dpd_90d INTEGER, outcome_reward REAL, override_tags TEXT, created_at REAL NOT NULL);
    CREATE INDEX IF NOT EXISTS ix_epi_app ON episodic_memory(app_code);
    CREATE INDEX IF NOT EXISTS ix_epi_case ON episodic_memory(case_id);""")


def add(case_id: str, app_code: str, attrs: dict, action: str, kind: str, reward: float, source: str, propensity: float = 0.6,
        ftr_7d: Optional[bool] = None, dpd_90d: Optional[int] = None, override_tags: Optional[list] = None, ts: Optional[float] = None) -> int:
    _init()
    emb = state_embedding(attrs)
    outcome_reward = outcome_to_reward(ftr_7d, dpd_90d)
    cur = get_db().execute(
        "INSERT INTO episodic_memory(case_id,app_code,attrs_json,emb_json,action,kind,reward,source,propensity,ftr_7d,dpd_90d,outcome_reward,override_tags,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (case_id, app_code, json.dumps(attrs, default=str), json.dumps(emb.round(5).tolist()), action, kind, reward, source, propensity,
         None if ftr_7d is None else int(ftr_7d), dpd_90d, outcome_reward, json.dumps(override_tags or []), ts or time.time()))
    return cur.lastrowid


def outcome_to_reward(ftr_7d: Optional[bool], dpd_90d: Optional[int]) -> Optional[float]:
    if ftr_7d is None and dpd_90d is None:
        return None
    r = 0.0
    if ftr_7d is not None:
        r += 0.4 if ftr_7d else -0.4
    if dpd_90d is not None:
        r += 0.6 if dpd_90d == 0 else (0.0 if dpd_90d <= 30 else -0.8 if dpd_90d <= 90 else -1.0) * (1 if dpd_90d else 0)
    return max(-1.0, min(1.0, r))


def set_outcome(case_id: str, ftr_7d: Optional[bool] = None, dpd_90d: Optional[int] = None) -> int:
    _init()
    rows = get_db().execute("SELECT id, ftr_7d, dpd_90d FROM episodic_memory WHERE case_id=? AND source!='seed'", (case_id,)).fetchall()
    n = 0
    for r in rows:
        f = ftr_7d if ftr_7d is not None else (None if r["ftr_7d"] is None else bool(r["ftr_7d"]))
        d = dpd_90d if dpd_90d is not None else r["dpd_90d"]
        get_db().execute("UPDATE episodic_memory SET ftr_7d=?, dpd_90d=?, outcome_reward=? WHERE id=?",
                         (None if f is None else int(f), d, outcome_to_reward(f, d), r["id"]))
        n += 1
    return n


def load_app(app_code: str, limit: int = 2000) -> list[dict]:
    _init()
    rows = get_db().execute("SELECT * FROM episodic_memory WHERE app_code=? ORDER BY id DESC LIMIT ?", (app_code, limit)).fetchall()
    return [dict(r) for r in rows]


def top_k(app_code: str, attrs: dict, k: int = 3, exclude_case: Optional[str] = None) -> list[dict]:
    rows = [r for r in load_app(app_code) if r["case_id"] != exclude_case]
    if not rows:
        return []
    q = state_embedding(attrs)
    M = np.array([json.loads(r["emb_json"]) for r in rows], dtype=np.float32)
    sims = M @ q  # unit vectors -> cosine
    out = []
    for i in np.argsort(-sims)[:k]:
        r = rows[int(i)]
        out.append({"memory_id": r["id"], "case_id": r["case_id"], "similarity": round(float(sims[i]), 4), "action": r["action"], "kind": r["kind"], "reward": r["reward"],
                    "source": r["source"], "ftr_7d": None if r["ftr_7d"] is None else bool(r["ftr_7d"]), "dpd_90d": r["dpd_90d"], "outcome_reward": r["outcome_reward"],
                    "attrs": json.loads(r["attrs_json"]), "created_at": r["created_at"], "override_tags": json.loads(r["override_tags"] or "[]")})
    return out


def count(app_code: Optional[str] = None) -> int:
    _init()
    if app_code:
        return get_db().execute("SELECT COUNT(*) c FROM episodic_memory WHERE app_code=?", (app_code,)).fetchone()["c"]
    return get_db().execute("SELECT COUNT(*) c FROM episodic_memory").fetchone()["c"]
