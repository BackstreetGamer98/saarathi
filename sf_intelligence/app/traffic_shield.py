"""Traffic shield for /api/v1/chat: identity, payload cap, burst limiter and daily fair-use cooldown.

Nothing here suspends an account or raises a security alert. Heavy users get a temporary cooldown that
ends on its own."""
import math
import re
import time
import uuid
from dataclasses import dataclass

import redis.asyncio as redis
from fastapi import HTTPException, Request

MAX_QUERY_CHARS = 1000
BURST_WINDOWS = ((10, 3), (60, 10))  # (seconds, max requests)
DAILY_LIMIT = 200
DAILY_TTL = 86400
COOLDOWN_SECONDS = 1800
DEFAULT_EMAIL = "staff.demo@example.com"

_EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,189}\.[^@\s]{2,}$")

# One atomic sliding window per key (sorted set of request timestamps in ms).
_SLIDING_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local w1, m1, w2, m2 = tonumber(ARGV[2]), tonumber(ARGV[3]), tonumber(ARGV[4]), tonumber(ARGV[5])
redis.call('ZREMRANGEBYSCORE', key, 0, now - w2)
local c1 = redis.call('ZCOUNT', key, now - w1, '+inf')
if c1 >= m1 then
  local first = redis.call('ZRANGEBYSCORE', key, now - w1, '+inf', 'WITHSCORES', 'LIMIT', 0, 1)
  return {1, math.max(1, tonumber(first[2]) + w1 - now)}
end
local c2 = redis.call('ZCARD', key)
if c2 >= m2 then
  local first = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
  return {1, math.max(1, tonumber(first[2]) + w2 - now)}
end
redis.call('ZADD', key, now, ARGV[6])
redis.call('PEXPIRE', key, w2 + 1000)
return {0, 0}
"""


@dataclass
class Identity:
    email: str
    role: str      # claimed by the client; only used for logging, never for access decisions
    branch: str
    ip: str


def get_identity(request: Request) -> Identity:
    """Identity comes from headers set by the gateway/SSO. Defaults to a demo user for local use."""
    h = request.headers
    email = (h.get("x-user-email") or DEFAULT_EMAIL).strip().lower()
    if not _EMAIL_RE.match(email) or len(email) > 254:
        raise HTTPException(status_code=400, detail="Invalid X-User-Email header")
    role = re.sub(r"[^a-z_]", "", (h.get("x-user-role") or "general").lower())[:32] or "general"
    branch = re.sub(r"[^A-Za-z0-9_\- ]", "", h.get("x-branch-code") or "")[:64]
    ip = email  # every call comes from Saarathi, so an address would make the whole office share one limit; Saarathi vouches for the person
    return Identity(email=email, role=role, branch=branch, ip=ip)


def enforce_query_cap(query: str) -> None:
    if len(query) > MAX_QUERY_CHARS:
        raise HTTPException(
            status_code=400,
            detail=f"Query is too long ({len(query):,} characters). The maximum is {MAX_QUERY_CHARS:,} characters.",
        )


async def enforce_burst_limit(redis_client: redis.Redis, identity: Identity) -> None:
    """Max 3 requests / 10 s and 10 requests / 60 s, per employee."""
    now_ms = int(time.time() * 1000)
    (w1, m1), (w2, m2) = BURST_WINDOWS
    try:
        for key in (f"sf:rl:email:{identity.email}",):
            limited, retry_ms = await redis_client.eval(
                _SLIDING_LUA, 1, key, now_ms, w1 * 1000, m1, w2 * 1000, m2, f"{now_ms}-{uuid.uuid4().hex[:6]}"
            )
            if int(limited):
                wait = max(1, math.ceil(int(retry_ms) / 1000))
                raise HTTPException(
                    status_code=429,
                    detail=f"Too many requests. Please wait {wait} second{'s' if wait != 1 else ''} before asking again.",
                    headers={"Retry-After": str(wait)},
                )
    except HTTPException:
        raise
    except Exception:
        pass  # fail open if Redis is unavailable


async def enforce_daily_quota(redis_client: redis.Redis, identity: Identity) -> None:
    """200 queries/day. Crossing the limit starts a 30-minute cooldown (no suspension, no alert)."""
    quota_key, cooldown_key = f"sf:quota:daily:{identity.email}", f"sf:cooldown:{identity.email}"
    try:
        ttl = await redis_client.ttl(cooldown_key)
        if ttl and ttl > 0:
            raise _cooldown_error(ttl)
        count = await redis_client.incr(quota_key)
        if count == 1:
            await redis_client.expire(quota_key, DAILY_TTL)
        if count > DAILY_LIMIT:
            await redis_client.set(cooldown_key, "1", ex=COOLDOWN_SECONDS)
            await redis_client.delete(quota_key)  # a fresh allowance once the cooldown ends
            raise _cooldown_error(COOLDOWN_SECONDS)
    except HTTPException:
        raise
    except Exception:
        pass


def _cooldown_error(ttl_seconds: int) -> HTTPException:
    minutes = max(1, math.ceil(ttl_seconds / 60))
    return HTTPException(
        status_code=429,
        detail=f"Daily fair-use limit ({DAILY_LIMIT} queries) reached. Cooldown active — access will resume automatically in {minutes} minutes.",
        headers={"Retry-After": str(ttl_seconds)},
    )
