import asyncio
import hashlib
import os
import re
import shutil
import uuid
from pathlib import Path
from typing import Dict, List
import asyncpg
import redis.asyncio as redis
from pypdf import PdfReader
from qdrant_client import AsyncQdrantClient, models

from core.embeddings_and_cache import compute_sparse_bm25_vector, get_dense_embedding
from core.governance import apply_supersede
from core.rag_engine import ensure_qdrant_collection, load_hot_config
from core.security_firewall import scan_text_for_injection

STREAM_NAME = "stream:doc_ingest"
GROUP_NAME = "sf_intel_ingest_workers"
INCOMING_DIR = Path("/app/data/incoming_docs")
PROCESSED_DIR = Path("/app/data/processed_docs")


def boundary_aware_chunk_text(text: str, max_chars: int = 1200, overlap: int = 180) -> List[str]:
    clean = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not clean:
        return []

    paragraphs = [p.strip() for p in clean.split("\n\n") if p.strip()]
    chunks: List[str] = []
    current = ""

    for para in paragraphs:
        if len(current) + len(para) + 2 <= max_chars:
            current = f"{current}\n\n{para}".strip()
        else:
            if current:
                chunks.append(current)
            if len(para) <= max_chars:
                current = para
            else:
                sentences = re.split(r"(?<=[.!?])\s+", para)
                sub = ""
                for s in sentences:
                    if len(sub) + len(s) + 1 <= max_chars:
                        sub = f"{sub} {s}".strip()
                    else:
                        if sub:
                            chunks.append(sub)
                        sub = s[:max_chars]
                current = sub

    if current:
        chunks.append(current)

    if len(chunks) <= 1:
        return chunks
    overlapped = [chunks[0]]
    for idx in range(1, len(chunks)):
        prev_tail = chunks[idx - 1][-overlap:]
        overlapped.append(f"...{prev_tail}\n{chunks[idx]}")
    return overlapped


def extract_text_from_file(file_path: Path) -> str:
    if file_path.suffix.lower() == ".pdf":
        reader = PdfReader(str(file_path))
        if reader.is_encrypted:
            raise ValueError("Encrypted PDF detected — unlock before upload")
        return "\n\n".join(page.extract_text() or "" for page in reader.pages)[:2_000_000]
    return file_path.read_text(encoding="utf-8", errors="ignore")[:2_000_000]


async def register_and_enqueue_file(
    file_path: Path,
    pg_pool: asyncpg.Pool,
    redis_client: redis.Redis,
    circular_number: str = "GENERAL",
    department: str = "Operations",
    access_tier: str = "general",
    supersedes_circular: str = "",
) -> Dict:
    raw_bytes = await asyncio.to_thread(file_path.read_bytes)
    file_hash = hashlib.sha256(raw_bytes).hexdigest()

    async with pg_pool.acquire() as conn:
        inserted = await conn.fetchrow(
            """
            INSERT INTO document_registry
                (file_name, file_sha256, circular_number, department, access_tier, ingest_status)
            VALUES ($1, $2, $3, $4, $5, 'QUEUED')
            ON CONFLICT (file_sha256) DO NOTHING
            RETURNING doc_id
            """,
            file_path.name,
            file_hash,
            circular_number,
            department,
            access_tier,
        )
        if not inserted:
            existing = await conn.fetchrow(
                "SELECT doc_id, ingest_status FROM document_registry WHERE file_sha256 = $1",
                file_hash,
            )
            return {
                "status": "SKIPPED_DUPLICATE",
                "doc_id": str(existing["doc_id"]) if existing else "",
                "file_name": file_path.name,
            }
        doc_id = str(inserted["doc_id"])

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    staged_path = PROCESSED_DIR / f"{doc_id[:8]}_{file_path.name}"
    await asyncio.to_thread(shutil.move, str(file_path), str(staged_path))

    await redis_client.xadd(
        STREAM_NAME,
        {
            "doc_id": doc_id,
            "file_path": str(staged_path),
            "circular_number": circular_number,
            "department": department,
            "access_tier": access_tier,
            "supersedes_circular": supersedes_circular,
        },
        maxlen=50000,
        approximate=True,
    )
    return {"status": "QUEUED", "doc_id": doc_id, "file_name": file_path.name}


async def process_single_job(
    msg_id: str,
    job: Dict[str, str],
    pg_pool: asyncpg.Pool,
    redis_client: redis.Redis,
    qdrant: AsyncQdrantClient,
    sem: asyncio.Semaphore,
) -> None:
    async with sem:
        doc_id = job["doc_id"]
        file_path = Path(job["file_path"])
        circular_number = job.get("circular_number", "GENERAL")
        department = job.get("department", "Operations")
        access_tier = job.get("access_tier", "general")
        cfg = load_hot_config()
        collection = cfg["retrieval"]["qdrant_collection"]

        try:
            async with pg_pool.acquire() as conn:
                await conn.execute(
                    "UPDATE document_registry SET ingest_status = 'PROCESSING' WHERE doc_id = $1::uuid",
                    doc_id,
                )

            text = await asyncio.to_thread(extract_text_from_file, file_path)
            chunks = boundary_aware_chunk_text(text)

            if not chunks:
                raise ValueError("Empty or scanned image-only document detected — OCR required")

            for idx, chunk in enumerate(chunks):
                safe, layer, reason = scan_text_for_injection(chunk)
                if not safe:
                    raise ValueError(f"Blocked malicious content in chunk {idx} ({layer}: {reason})")

            await ensure_qdrant_collection(qdrant, collection)

            points: List[models.PointStruct] = []
            for batch_start in range(0, len(chunks), 32):
                batch_chunks = chunks[batch_start : batch_start + 32]
                dense_vecs = await asyncio.gather(
                    *(get_dense_embedding(c, redis_client) for c in batch_chunks)
                )
                for offset, (chunk, d_vec) in enumerate(zip(batch_chunks, dense_vecs)):
                    idx = batch_start + offset
                    s_idx, s_val = compute_sparse_bm25_vector(chunk)
                    point_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{doc_id}:{idx}"))
                    points.append(
                        models.PointStruct(
                            id=point_id,
                            vector={
                                "dense": d_vec,
                                "bm25": models.SparseVector(indices=s_idx, values=s_val),
                            },
                            payload={
                                "doc_id": doc_id,
                                "chunk_index": idx,
                                "circular_number": circular_number,
                                "department": department,
                                "access_tier": access_tier,
                                "policy_status": "ACTIVE",
                                "source": "document",
                                "text": chunk,
                            },
                        )
                    )

            for u_start in range(0, len(points), 100):
                await qdrant.upsert(
                    collection_name=collection,
                    points=points[u_start : u_start + 100],
                )

            async with pg_pool.acquire() as conn:
                await conn.execute(
                    """
                    UPDATE document_registry
                    SET ingest_status = 'INDEXED', chunk_count = $1, indexed_at = NOW()
                    WHERE doc_id = $2::uuid
                    """,
                    len(points),
                    doc_id,
                )

            supersedes = job.get("supersedes_circular", "").strip()
            if supersedes:
                try:
                    await apply_supersede(pg_pool, qdrant, redis_client, collection, supersedes, circular_number)
                except Exception as sup_exc:
                    async with pg_pool.acquire() as conn:
                        await conn.execute(
                            "UPDATE document_registry SET error_message = $1 WHERE doc_id = $2::uuid",
                            f"Indexed, but superseding {supersedes} failed: {str(sup_exc)[:300]}",
                            doc_id,
                        )

            await redis_client.xack(STREAM_NAME, GROUP_NAME, msg_id)

        except Exception as exc:
            async with pg_pool.acquire() as conn:
                await conn.execute(
                    """
                    UPDATE document_registry
                    SET ingest_status = 'FAILED', error_message = $1
                    WHERE doc_id = $2::uuid
                    """,
                    str(exc)[:500],
                    doc_id,
                )
            await redis_client.xack(STREAM_NAME, GROUP_NAME, msg_id)


async def orphan_job_reaper(
    pg_pool: asyncpg.Pool,
    redis_client: redis.Redis,
    qdrant: AsyncQdrantClient,
    consumer_name: str,
    sem: asyncio.Semaphore,
) -> None:
    while True:
        await asyncio.sleep(60)
        try:
            res = await redis_client.xautoclaim(
                STREAM_NAME, GROUP_NAME, consumer_name, min_idle_time=300000, count=10
            )
            claimed = res[1] if isinstance(res, (list, tuple)) and len(res) > 1 else []
            for msg_id, fields in claimed:
                asyncio.create_task(process_single_job(msg_id, fields, pg_pool, redis_client, qdrant, sem))
        except Exception:
            pass


async def folder_watcher_loop(pg_pool: asyncpg.Pool, redis_client: redis.Redis) -> None:
    INCOMING_DIR.mkdir(parents=True, exist_ok=True)
    while True:
        for fpath in INCOMING_DIR.iterdir():
            if fpath.is_file() and fpath.suffix.lower() in {".pdf", ".txt", ".md"}:
                circ_match = re.search(r"(SFL[-_]POL[-_]\d+[-_]\d+)", fpath.stem, re.IGNORECASE)
                circ = circ_match.group(1).replace("_", "/").replace("-", "/").upper() if circ_match else fpath.stem[:40]
                res = await register_and_enqueue_file(fpath, pg_pool, redis_client, circular_number=circ)
                if res.get("status") == "SKIPPED_DUPLICATE" and fpath.exists():
                    fpath.unlink(missing_ok=True)
        await asyncio.sleep(5)


async def run_worker() -> None:
    pg_pool = await asyncpg.create_pool(os.getenv("POSTGRES_URL"), min_size=2, max_size=12)
    redis_client = redis.from_url(os.getenv("REDIS_URL"), decode_responses=True)
    qdrant = AsyncQdrantClient(
        url=os.getenv("QDRANT_URL"),
        api_key=os.getenv("QDRANT_API_KEY") or None,
    )

    try:
        await redis_client.xgroup_create(STREAM_NAME, GROUP_NAME, id="0", mkstream=True)
    except Exception:
        pass

    sem = asyncio.Semaphore(8)
    consumer_name = f"worker-{uuid.uuid4().hex[:6]}"
    asyncio.create_task(folder_watcher_loop(pg_pool, redis_client))
    asyncio.create_task(orphan_job_reaper(pg_pool, redis_client, qdrant, consumer_name, sem))

    try:
        while True:
            messages = await redis_client.xreadgroup(
                GROUP_NAME, consumer_name, {STREAM_NAME: ">"}, count=16, block=2000
            )
            tasks = []
            for _, entries in messages:
                for msg_id, fields in entries:
                    tasks.append(process_single_job(msg_id, fields, pg_pool, redis_client, qdrant, sem))
            if tasks:
                await asyncio.gather(*tasks)
    finally:
        await pg_pool.close()
        await redis_client.aclose()


if __name__ == "__main__":
    asyncio.run(run_worker())
