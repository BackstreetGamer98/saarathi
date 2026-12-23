"""Security incident log and automated Manager escalation.

Every blocked attack is written to Postgres (`security_incidents`) and a Manager alert is dispatched in the
background: an SMTP email when SMTP_HOST is configured, otherwise a structured [MANAGER_SECURITY_ALERT] log line.
Blocked attacks never create SME review tickets."""
import asyncio
import json
import logging
import os
import smtplib
from email.message import EmailMessage
from typing import Dict, Optional, Set

import asyncpg

from core.security_firewall import redact_pii

log = logging.getLogger("uvicorn.error")
_tasks: Set[asyncio.Task] = set()  # keep references so background alerts are not garbage collected

DEFAULT_MANAGER = "security.manager@example.com"

CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS security_incidents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_email VARCHAR(254) NOT NULL,
    user_role VARCHAR(32) DEFAULT 'general',
    branch VARCHAR(64) DEFAULT '',
    malicious_query TEXT NOT NULL,
    attack_type VARCHAR(48) NOT NULL,
    trace_id VARCHAR(24),
    escalated_to_manager BOOLEAN DEFAULT FALSE,
    escalation_channel VARCHAR(16),
    source VARCHAR(16) DEFAULT 'chat',
    created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_incidents_created ON security_incidents(created_at DESC);
"""


async def ensure_incident_table(pg_pool: asyncpg.Pool) -> None:
    async with pg_pool.acquire() as conn:
        await conn.execute(CREATE_TABLE_SQL)


def _send_email(alert: Dict) -> None:
    msg = EmailMessage()
    msg["Subject"] = f"[SF Intelligence] Security alert: {alert['attack_type']} by {alert['offender_email']}"
    msg["From"] = os.getenv("SMTP_FROM", "sf-intelligence@example.com")
    msg["To"] = alert["manager_recipient"]
    msg.set_content(
        "A request was blocked by the SF Intelligence security firewall.\n\n"
        f"Offender: {alert['offender_email']}\nBranch: {alert['branch'] or 'n/a'}\nSource: {alert['source']}\n"
        f"Attack type: {alert['attack_type']}\nTrace ID: {alert['trace_id']}\n\nBlocked text:\n{alert['blocked_question']}\n"
    )
    host, port = os.environ["SMTP_HOST"], int(os.getenv("SMTP_PORT", "587"))
    with smtplib.SMTP(host, port, timeout=10) as smtp:
        if os.getenv("SMTP_STARTTLS", "true").lower() != "false":
            smtp.starttls()
        if os.getenv("SMTP_USER"):
            smtp.login(os.environ["SMTP_USER"], os.getenv("SMTP_PASSWORD", ""))
        smtp.send_message(msg)


async def _dispatch_alert(pg_pool: asyncpg.Pool, incident_id: str, alert: Dict) -> None:
    channel = "log"
    if os.getenv("SMTP_HOST", "").strip():
        try:
            await asyncio.to_thread(_send_email, alert)
            channel = "smtp"
        except Exception as exc:
            alert["smtp_error"] = type(exc).__name__
    if channel == "log":
        log.warning("[MANAGER_SECURITY_ALERT] %s", json.dumps(alert, ensure_ascii=False))
    try:
        async with pg_pool.acquire() as conn:
            await conn.execute(
                "UPDATE security_incidents SET escalated_to_manager = TRUE, escalation_channel = $1 WHERE id = $2::uuid",
                channel, incident_id,
            )
    except Exception:
        pass


async def record_incident(
    pg_pool: asyncpg.Pool,
    *,
    user_email: str,
    user_role: str,
    branch: str,
    malicious_query: str,
    attack_type: str,
    trace_id: str,
    source: str = "chat",
) -> Optional[str]:
    """Log the incident and start the Manager escalation in the background. Returns the incident id."""
    text = redact_pii(malicious_query)[:1000]  # exact prompt, but never store PII or secrets
    try:
        async with pg_pool.acquire() as conn:
            incident_id = await conn.fetchval(
                """
                INSERT INTO security_incidents (user_email, user_role, branch, malicious_query, attack_type, trace_id, source)
                VALUES ($1, $2, $3, $4, $5, $6, $7) RETURNING id::text
                """,
                user_email, user_role, branch, text, attack_type, trace_id, source,
            )
    except Exception as exc:
        log.error("security incident could not be stored: %s", type(exc).__name__)
        return None
    alert = {
        "alert": "MANAGER_SECURITY_ALERT",
        "incident_id": incident_id,
        "manager_recipient": os.getenv("MANAGER_ALERT_EMAIL", DEFAULT_MANAGER),
        "offender_email": user_email,
        "branch": branch,
        "attack_type": attack_type,
        "trace_id": trace_id,
        "source": source,
        "blocked_question": text,
    }
    task = asyncio.create_task(_dispatch_alert(pg_pool, incident_id, alert))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return incident_id
