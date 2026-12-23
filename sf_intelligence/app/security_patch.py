import hmac
import os
import time
import uuid
from pathlib import Path
from fastapi import Header, HTTPException, UploadFile
import redis.asyncio as redis

MAX_UPLOAD_BYTES = 25 * 1024 * 1024
ALLOWED_EXTENSIONS = {".pdf", ".txt", ".md"}


def sanitize_upload_filename(raw_filename: str) -> str:
    base = Path(raw_filename or "upload.txt").name
    ext = Path(base).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Unsupported file type: {ext}")
    safe_stem = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in Path(base).stem)[:60]
    return f"{uuid.uuid4().hex[:8]}_{safe_stem}{ext}"


async def read_bounded_upload(upload: UploadFile) -> bytes:
    data = await upload.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File exceeds 25MB security limit")
    if len(data.strip()) < 20:
        raise HTTPException(status_code=422, detail="File is empty or too short to index")
    return data


async def verify_sme_admin(x_sme_admin_key: str = Header(default="")) -> None:
    expected = os.environ["SME_ADMIN_SECRET"]
    if not x_sme_admin_key or not hmac.compare_digest(x_sme_admin_key, expected):
        raise HTTPException(status_code=401, detail="Unauthorized: Invalid X-SME-Admin-Key")


def resolve_verified_role(requested_tier: str, x_role_token: str = Header(default="")) -> str:
    if requested_tier == "general":
        return "general"
    manager_secret = os.environ["MANAGER_ROLE_SECRET"]
    if requested_tier == "manager" and hmac.compare_digest(x_role_token, manager_secret):
        return "manager"
    raise HTTPException(status_code=403, detail="Forbidden: Unverified role escalation attempt")


async def enforce_rate_limit(redis_client: redis.Redis, client_id: str, limit_per_min: int = 30) -> None:
    try:
        bucket = f"ratelimit:{client_id}:{int(time.time() // 60)}"
        count = await redis_client.incr(bucket)
        if count == 1:
            await redis_client.expire(bucket, 65)
        if count > limit_per_min:
            raise HTTPException(status_code=429, detail="Rate limit exceeded. Please wait a minute.")
    except HTTPException:
        raise
    except Exception:
        pass
