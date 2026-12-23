"""Shared governance operations used by the API and the ingestion worker:
atomic circular supersede and teaching verified SME rules into the Brain."""
import hashlib
import uuid
from typing import Dict, Optional

import asyncpg
import redis.asyncio as redis
from qdrant_client import AsyncQdrantClient, models

from core.embeddings_and_cache import (
    FourLayerCacheManager,
    compute_sparse_bm25_vector,
    get_dense_embedding,
)
from core.rag_engine import ensure_qdrant_collection


async def forget_recent_results(redis_client: redis.Redis) -> int:
    """Results shared between identical questions live for 30 seconds. Drop them when a rule changes, so nobody gets the old one."""
    keys = [k async for k in redis_client.scan_iter(match="sf:flightres:*", count=500)]
    return int(await redis_client.delete(*keys)) if keys else 0


async def circular_exists(pg: asyncpg.Pool, qdrant: AsyncQdrantClient, collection: str, circ: str) -> bool:
    if await pg.fetchval("SELECT count(*) FROM document_registry WHERE circular_number = $1", circ):
        return True
    try:
        flt = models.Filter(must=[models.FieldCondition(key="circular_number", match=models.MatchValue(value=circ))])
        return (await qdrant.count(collection, count_filter=flt, exact=True)).count > 0
    except Exception:
        return False


async def apply_supersede(
    pg: asyncpg.Pool,
    qdrant: AsyncQdrantClient,
    redis_client: redis.Redis,
    collection: str,
    old_circ: str,
    new_circ: str,
) -> Dict:
    """Mark `old_circ` inactive in Postgres and in every Qdrant chunk payload, then purge
    cached answers tagged with either circular so outdated rules are never served."""
    old_circ = (old_circ or "").strip()
    if not old_circ or old_circ == new_circ:
        return {"superseded": None, "registry_rows": 0, "cache_entries_purged": 0}
    result = await pg.execute(
        "UPDATE document_registry SET policy_status = 'SUPERSEDED' WHERE circular_number = $1 AND policy_status = 'ACTIVE'",
        old_circ,
    )
    rows = int(result.split()[-1]) if result.startswith("UPDATE") else 0
    await qdrant.set_payload(
        collection_name=collection,
        payload={"policy_status": "SUPERSEDED"},
        points=models.FilterSelector(
            filter=models.Filter(
                must=[models.FieldCondition(key="circular_number", match=models.MatchValue(value=old_circ))]
            )
        ),
        wait=True,
    )
    cache = FourLayerCacheManager(redis_client)
    purged = await cache.invalidate_by_circular(old_circ) + await cache.invalidate_by_circular(new_circ)
    await forget_recent_results(redis_client)
    return {"superseded": old_circ, "registry_rows": rows, "cache_entries_purged": purged}


async def index_sme_rule(
    pg: asyncpg.Pool,
    qdrant: AsyncQdrantClient,
    redis_client: redis.Redis,
    collection: str,
    *,
    question: str,
    answer: str,
    circular: str,
    department: str,
    tier: str,
    supersedes: str = "",
    ticket_id: Optional[str] = None,
) -> Dict:
    """Embed and index a verified Q&A as an `sme_verified` chunk, register it, supersede an
    older circular if asked, and purge stale cache entries for the circular and the topic."""
    await ensure_qdrant_collection(qdrant, collection)
    canonical = f"Question: {question.strip()}\nOfficial SME Policy Ruling: {answer.strip()}"
    dense = await get_dense_embedding(canonical, redis_client)
    s_idx, s_val = compute_sparse_bm25_vector(canonical)
    doc_id = f"sme-{ticket_id or uuid.uuid4().hex[:12]}"
    point_id = str(uuid.uuid4())

    await qdrant.upsert(
        collection_name=collection,
        wait=True,
        points=[
            models.PointStruct(
                id=point_id,
                vector={"dense": dense, "bm25": models.SparseVector(indices=s_idx, values=s_val)},
                payload={
                    "doc_id": doc_id,
                    "chunk_index": 0,
                    "circular_number": circular,
                    "department": department,
                    "access_tier": tier,
                    "policy_status": "ACTIVE",
                    "source": "sme_verified",
                    "text": canonical,
                },
            )
        ],
    )
    await pg.execute(
        """
        INSERT INTO document_registry
            (file_name, file_sha256, circular_number, department, access_tier, chunk_count, ingest_status)
        VALUES ($1, $2, $3, $4, $5, 1, 'INDEXED')
        ON CONFLICT (file_sha256) DO NOTHING
        """,
        f"SME rule: {question.strip()[:80]}",
        hashlib.sha256(f"{doc_id}:{point_id}".encode()).hexdigest(),
        circular, department, tier,
    )

    cache = FourLayerCacheManager(redis_client)
    purged = await cache.invalidate_by_circular(circular)
    q_vec = await get_dense_embedding(question.strip(), redis_client)
    purged += await cache.invalidate_similar(question.strip(), q_vec)
    await forget_recent_results(redis_client)

    sup = {"superseded": None, "registry_rows": 0, "cache_entries_purged": 0}
    if supersedes:
        sup = await apply_supersede(pg, qdrant, redis_client, collection, supersedes, circular)
        purged += sup["cache_entries_purged"]
    return {"point_id": point_id, "cache_entries_purged": purged, "superseded": sup["superseded"]}
