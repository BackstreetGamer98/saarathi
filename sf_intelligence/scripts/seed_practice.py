"""Puts Saarathi's made-up circulars (policy_brain/practice_circulars.json) into the databases. Runs at every start and only adds
what is new, so a circular the policy expert replaced stays replaced. scripts/seed_100k_policies.py is the old load test; its
random rules contradict each other, so don't run it where loans are checked."""
import asyncio
import hashlib
import json
import os
import uuid
from pathlib import Path

import asyncpg
from qdrant_client import AsyncQdrantClient, models

from core.embeddings_and_cache import compute_sparse_bm25_vector, get_dense_embedding
from core.policy_bridge import DOMAINS
from core.rag_engine import ensure_qdrant_collection, load_hot_config

PACK = json.loads((Path(__file__).parent.parent / "practice_circulars.json").read_text(encoding="utf-8"))


async def main() -> None:
    coll = load_hot_config()["retrieval"]["qdrant_collection"]
    pg = await asyncpg.connect(os.environ["POSTGRES_URL"])
    qd = AsyncQdrantClient(url=os.environ["QDRANT_URL"], timeout=60)
    for i in range(30):  # qdrant has no health check of its own
        try:
            await qd.get_collections()
            break
        except Exception:
            if i == 29:
                raise
            await asyncio.sleep(1)
    await ensure_qdrant_collection(qd, coll)
    added = 0
    wanted = os.getenv("SAARATHI_PRACTICE_CIRCULARS", "yes").strip().lower() != "no"  # a company starts with its own circulars only
    for domain, cfg in DOMAINS.items() if wanted else ():
        for c in PACK.get(domain, []):
            text, tier, dept = f"{c['title']}\n{c['text']}", c.get("tier", "general"), cfg["departments"][0]
            sha = hashlib.sha256(json.dumps([c["id"], text, tier, dept]).encode()).hexdigest()
            if await pg.fetchval("SELECT 1 FROM document_registry WHERE file_sha256 = $1 AND ingest_status = 'INDEXED'", sha):
                continue
            if await pg.fetchval("SELECT 1 FROM document_registry WHERE circular_number = $1 AND policy_status = 'SUPERSEDED'", c["id"]):
                continue
            dense, (idx, val) = await get_dense_embedding(text), compute_sparse_bm25_vector(text)
            known = await pg.fetchval("SELECT doc_id FROM document_registry WHERE circular_number = $1 AND file_name = $2 LIMIT 1", c["id"], c["title"])
            doc = str(known or uuid.uuid5(uuid.NAMESPACE_URL, "practice:" + c["id"]))  # a changed practice circular replaces its older text
            await qd.upsert(coll, wait=True, points=[models.PointStruct(id=doc, vector={"dense": dense, "bm25": models.SparseVector(indices=idx, values=val)}, payload={
                "doc_id": doc, "chunk_index": 0, "circular_number": c["id"], "department": dept, "access_tier": tier, "policy_status": "ACTIVE", "source": "document", "text": text})])
            async with pg.transaction():
                await pg.execute("DELETE FROM document_registry WHERE doc_id = $1::uuid", doc)
                await pg.execute("""INSERT INTO document_registry (doc_id, file_name, file_sha256, circular_number, department, access_tier, chunk_count, ingest_status)
                                    VALUES ($1::uuid, $2, $3, $4, $5, $6, 1, 'INDEXED')""", doc, c["title"], sha, c["id"], dept, tier)
            added += 1
    print(f"Practice circulars: {added} added", flush=True)
    await pg.close()
    await qd.close()


if __name__ == "__main__":
    asyncio.run(main())
