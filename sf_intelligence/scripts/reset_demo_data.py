"""Reset SF Intelligence to a clean slate before enterprise handover.

Wipes:    document_registry, sme_review_queue, guardrail_blocklist, security_audit_logs
Recreates: the Qdrant collection (empty, with payload indexes)
Clears:   Redis cache keys (L1/L2/L4 caches, rate limits, metrics counters) and
          the staged files under /app/data. The ingest stream and its consumer
          group are deliberately kept so the running worker keeps working.

Usage (inside the api container):
    python -m scripts.reset_demo_data --dry-run   # show what would be removed
    python -m scripts.reset_demo_data --yes       # actually do it
"""
import argparse
import asyncio
import os
from pathlib import Path

import asyncpg
import redis.asyncio as redis
from qdrant_client import AsyncQdrantClient

from core.rag_engine import ensure_qdrant_collection, load_hot_config

TABLES = ["document_registry", "sme_review_queue", "guardrail_blocklist", "security_audit_logs", "security_incidents"]
CACHE_PATTERNS = ["l1:*", "l2:*", "l4:*", "tag:circ:*", "ratelimit:*", "metrics:*", "sf:*"]
DATA_DIRS = [Path("/app/data/incoming_docs"), Path("/app/data/processed_docs"), Path("/app/data/quarantine")]


async def delete_by_pattern(rd: redis.Redis, pattern: str, dry: bool) -> int:
    n = 0
    batch = []
    async for key in rd.scan_iter(match=pattern, count=1000):
        n += 1
        if not dry:
            batch.append(key)
            if len(batch) >= 1000:
                await rd.delete(*batch)
                batch = []
    if batch:
        await rd.delete(*batch)
    return n


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--yes", action="store_true", help="perform the reset without prompting")
    ap.add_argument("--dry-run", action="store_true", help="only report what would be removed")
    args = ap.parse_args()
    dry = args.dry_run
    if not dry and not args.yes:
        if input("This permanently deletes ALL documents, tickets, blocklist, audit logs and vectors. Type RESET to continue: ").strip() != "RESET":
            print("Aborted.")
            return

    coll = load_hot_config()["retrieval"]["qdrant_collection"]
    pg = await asyncpg.create_pool(os.getenv("POSTGRES_URL"), min_size=1, max_size=2)
    rd = redis.from_url(os.getenv("REDIS_URL"), decode_responses=True)
    qd = AsyncQdrantClient(url=os.getenv("QDRANT_URL"), api_key=os.getenv("QDRANT_API_KEY") or None, timeout=120)
    verb = "would remove" if dry else "removed"

    try:
        for t in TABLES:
            n = await pg.fetchval(f"SELECT count(*) FROM {t}")
            if not dry:
                await pg.execute(f"TRUNCATE TABLE {t}")
            print(f"[postgres] {t}: {verb} {n} rows")

        if await qd.collection_exists(coll):
            n = (await qd.count(coll, exact=True)).count
            print(f"[qdrant]   {coll}: {verb} {n} points" + ("" if dry else " (collection dropped and recreated empty)"))
            if not dry:
                await qd.delete_collection(coll)
        if not dry:
            await ensure_qdrant_collection(qd, coll)

        total = 0
        for p in CACHE_PATTERNS:
            total += await delete_by_pattern(rd, p, dry)
        print(f"[redis]    cache keys: {verb} {total} (ingest stream kept)")

        files = 0
        for d in DATA_DIRS:
            if d.exists():
                for f in d.iterdir():
                    if f.is_file():
                        files += 1
                        if not dry:
                            f.unlink()
        print(f"[files]    staged documents: {verb} {files}")
        print("Dry run complete, nothing changed." if dry else "Reset complete. System is at a clean slate.")
    finally:
        await pg.close()
        await rd.aclose()
        await qd.close()


if __name__ == "__main__":
    asyncio.run(main())
