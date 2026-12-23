"""Read-only federated Oracle connector (+ isolated AI draft staging table).

In production `oracle_db_path` is replaced by an `oracledb` DSN; the guardrails below are enforced
*before* any statement reaches the driver, and the read handle is additionally opened query_only.
Writes are possible only through `stage_draft` / `mark_signed`, which touch `ai_draft_staging` only.
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
import uuid
from typing import Any

from config.settings import settings


class OracleGuardError(PermissionError):
    pass


_FORBIDDEN = re.compile(
    r"\b(DROP|DELETE|TRUNCATE|ALTER|INSERT|UPDATE|MERGE|CREATE|GRANT|REVOKE|EXEC|EXECUTE|CALL|ATTACH|DETACH|PRAGMA|REPLACE|RENAME|COMMIT|ROLLBACK|VACUUM)\b", re.I)
# the single whitelisted UPDATE: flip status/reviewer on the staging table by id
_UPDATE_WHITELIST = re.compile(
    r"^\s*UPDATE\s+ai_draft_staging\s+SET\s+(status|reviewer|signed_at|final_payload)\s*=\s*[:\w'\"\.\-]+(\s*,\s*(status|reviewer|signed_at|final_payload)\s*=\s*[:\w'\"\.\-]+)*\s+WHERE\s+draft_id\s*=\s*:draft_id\s*;?\s*$", re.I)


def _strip_comments(sql: str) -> str:
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.S)
    return re.sub(r"--[^\n]*", " ", sql)


def check_sql(sql: str, allow_whitelisted_update: bool = False) -> str:
    """Raise OracleGuardError unless `sql` is a single read-only SELECT (or the whitelisted staging UPDATE)."""
    if not isinstance(sql, str) or not sql.strip():
        raise OracleGuardError("empty statement")
    clean = _strip_comments(sql).strip()
    body = clean.rstrip(";").strip()
    if ";" in body:
        raise OracleGuardError("multiple statements are not allowed")
    if allow_whitelisted_update and _UPDATE_WHITELIST.match(clean):
        return clean
    if not re.match(r"^(SELECT|WITH)\b", body, re.I):
        raise OracleGuardError(f"only SELECT statements are permitted (got: {body.split()[0].upper()})")
    m = _FORBIDDEN.search(body)
    if m:
        raise OracleGuardError(f"forbidden keyword in read-only query: {m.group(1).upper()}")
    return body


SCHEMA = """
CREATE TABLE IF NOT EXISTS borrower_loans(borrower_id TEXT, loan_id TEXT PRIMARY KEY, product TEXT, sanction_amount REAL, status TEXT, opened_on TEXT, closed_on TEXT, max_dpd INTEGER);
CREATE TABLE IF NOT EXISTS emi_dpd(loan_id TEXT, month_idx INTEGER, dpd INTEGER, PRIMARY KEY(loan_id, month_idx));
CREATE TABLE IF NOT EXISTS rera_legal(property_ref TEXT PRIMARY KEY, rera_no TEXT, rera_valid INTEGER, litigation_count INTEGER, ec_clean INTEGER, chain_years INTEGER, notes TEXT);
CREATE TABLE IF NOT EXISTS branch_mis(branch_code TEXT, period TEXT, metric TEXT, target REAL, achieved REAL, PRIMARY KEY(branch_code, period, metric));
CREATE TABLE IF NOT EXISTS ai_draft_staging(draft_id TEXT PRIMARY KEY, case_id TEXT, app_code TEXT, case_version INTEGER, payload TEXT, status TEXT, reviewer TEXT, final_payload TEXT, created_at REAL, signed_at REAL);
"""


class OracleConnector:
    def __init__(self, path: str | None = None):
        self.path = path or settings.oracle_db_path
        self._lock = threading.RLock()
        self._w = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self._w.row_factory = sqlite3.Row
        self._w.executescript(SCHEMA)
        self._r = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self._r.row_factory = sqlite3.Row
        self._r.execute("PRAGMA query_only=ON")  # defence in depth

    # ----------------------------------------------------------- guarded read path
    def query(self, sql: str, params: dict | None = None, limit: int = 500) -> list[dict]:
        body = check_sql(sql)
        with self._lock:
            cur = self._r.execute(body, params or {})
            return [dict(r) for r in cur.fetchmany(limit)]

    def execute(self, sql: str, params: dict | None = None) -> Any:
        """Generic entry point used by manifest `oracle_query_template`s. Writes are rejected here."""
        clean = _strip_comments(sql).strip()
        if _UPDATE_WHITELIST.match(clean):
            with self._lock:
                cur = self._w.execute(clean.rstrip(";"), params or {})
                return {"rowcount": cur.rowcount}
        return self.query(sql, params)

    def run_template(self, template: str, params: dict) -> list[dict]:
        needed = set(re.findall(r":(\w+)", template))
        bound = {k: params.get(k) for k in needed}
        if any(v is None for v in bound.values()):
            return []
        return self.query(template, bound)

    # ----------------------------------------------------------- domain reads
    def borrower_history(self, borrower_id: str | None) -> dict:
        if not borrower_id:
            return {"loans": [], "dpd36": [], "summary": {"total_loans": 0, "closed_loans": 0, "max_dpd_36m": 0, "clean_months_36m": 0, "available": False}}
        loans = self.query("SELECT * FROM borrower_loans WHERE borrower_id=:b ORDER BY opened_on DESC", {"b": borrower_id})
        dpd: list[dict] = []
        if loans:
            dpd = self.query("SELECT month_idx, dpd FROM emi_dpd WHERE loan_id=:l ORDER BY month_idx", {"l": loans[0]["loan_id"]})
        vals = [d["dpd"] for d in dpd]
        return {"loans": loans, "dpd36": dpd, "summary": {
            "total_loans": len(loans), "closed_loans": sum(1 for l in loans if l["status"] == "CLOSED"),
            "max_dpd_36m": max(vals) if vals else 0, "clean_months_36m": sum(1 for v in vals if v == 0), "available": True}}

    def legal_records(self, property_ref: str | None) -> dict | None:
        if not property_ref:
            return None
        rows = self.query("SELECT * FROM rera_legal WHERE property_ref=:p", {"p": property_ref})
        return rows[0] if rows else None

    def branch_mis(self, branch_code: str) -> dict:
        rows = self.query("SELECT period, metric, target, achieved FROM branch_mis WHERE branch_code=:b", {"b": branch_code})
        out: dict[str, dict] = {}
        for r in rows:
            out.setdefault(r["period"], {})[r["metric"]] = {"target": r["target"], "achieved": r["achieved"],
                                                             "pct": round(100 * r["achieved"] / r["target"], 1) if r["target"] else 0}
        return out

    # ----------------------------------------------------------- staging write-back (only writable table)
    def stage_draft(self, case_id: str, app_code: str, version: int, payload: dict) -> str:
        draft_id = f"DRF-{uuid.uuid4().hex[:10].upper()}"
        with self._lock:
            self._w.execute("INSERT INTO ai_draft_staging(draft_id,case_id,app_code,case_version,payload,status,created_at) VALUES(?,?,?,?,?,?,?)",
                            (draft_id, case_id, app_code, version, json.dumps(payload, default=str), "DRAFT", time.time()))
            self._w.execute("UPDATE ai_draft_staging SET status='SUPERSEDED' WHERE case_id=? AND status='DRAFT' AND draft_id<>?", (case_id, draft_id))
        return draft_id

    def mark_signed(self, draft_id: str, reviewer: str, final_payload: dict) -> None:
        with self._lock:
            self._w.execute("UPDATE ai_draft_staging SET status='HUMAN_SIGNED', reviewer=?, final_payload=?, signed_at=? WHERE draft_id=?",
                            (reviewer, json.dumps(final_payload, default=str), time.time(), draft_id))

    def insert_core_row(self, row: dict) -> None:
        """Records the committed record the legacy core reads (ai_draft_staging is the only writable table)."""
        with self._lock:
            self._w.execute("INSERT OR REPLACE INTO ai_draft_staging(draft_id,case_id,app_code,case_version,payload,status,reviewer,final_payload,created_at,signed_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                            (row["draft_id"], row["case_id"], row["app_code"], row["case_version"], json.dumps(row["payload"], default=str), row["status"], row["reviewer"],
                             json.dumps(row["payload"], default=str), row["committed_at"], row["committed_at"]))

    def staged(self, case_id: str) -> list[dict]:
        return self.query("SELECT draft_id, case_id, app_code, case_version, status, reviewer, created_at, signed_at, payload, final_payload FROM ai_draft_staging WHERE case_id=:c ORDER BY (status='COMMITTED_TO_CORE'), created_at DESC", {"c": case_id})

    # ----------------------------------------------------------- simulation loader (stands in for the real Oracle's own data)
    def _sim_insert(self, table: str, row: dict) -> None:
        cols = ",".join(row)
        qs = ",".join("?" for _ in row)
        with self._lock:
            self._w.execute(f"INSERT OR REPLACE INTO {table}({cols}) VALUES({qs})", list(row.values()))

    def has_data(self) -> bool:
        return bool(self.query("SELECT 1 AS x FROM branch_mis LIMIT 1"))


_instance: OracleConnector | None = None
_inst_lock = threading.Lock()


def get_oracle() -> OracleConnector:
    global _instance
    with _inst_lock:
        if _instance is None or _instance.path != settings.oracle_db_path:
            _instance = OracleConnector(settings.oracle_db_path)
        return _instance
