"""Seed SF Intelligence with synthetic NBFC policy data, then benchmark chat latency.

Creates 500 synthetic Sundaram Finance circulars (Home Loans, LAP, e-NACH Mandates,
KYC/AML, Credit Appraisal, Collections) holding 100,000 policy chunks in total,
80% general tier and 20% manager tier. Points go to Qdrant in batches of 500 and
one row per circular goes to Postgres document_registry. Re-running is safe: ids
are deterministic, so existing points and rows are overwritten, not duplicated.

Usage (inside the api container):
    python -m scripts.seed_100k_policies                 # seed + latency test
    python -m scripts.seed_100k_policies --bench-only    # latency test only
    python -m scripts.seed_100k_policies --chunks 5000 --circulars 50   # small trial

The data is synthetic demo content. Remove it with scripts/reset_demo_data.py.
"""
import argparse
import asyncio
import hashlib
import json
import os
import random
import statistics
import sys
import time
import uuid

import asyncpg
import httpx
import redis.asyncio as redis
from qdrant_client import AsyncQdrantClient, models

from core.embeddings_and_cache import compute_sparse_bm25_vector, get_dense_embedding
from core.rag_engine import ensure_payload_indexes, ensure_qdrant_collection, load_hot_config

BATCH = 500
CHAT_URL = os.getenv("BENCH_BASE_URL", "http://localhost:8000") + "/api/v1/chat"

# topic -> (circulars, department, title)
TOPICS = [
    ("home_loans", 90, "Retail Lending", "Home Loan Policy"),
    ("lap", 80, "Retail Lending", "Loan Against Property Policy"),
    ("enach", 80, "Operations", "e-NACH Mandate Operations"),
    ("kyc_aml", 90, "Compliance", "KYC and AML Guidelines"),
    ("credit_appraisal", 80, "Credit", "Credit Appraisal Standards"),
    ("collections", 80, "Collections", "Collections and Recovery Code"),
]

R = random.Random


def _t(rng):  # template helpers return lambdas that render one sentence
    return rng


TEMPLATES = {
    "home_loans": [
        lambda r: f"The maximum loan-to-value (LTV) ratio for home loans up to Rs. {r.choice([30, 75, 150, 300])} lakh is {r.choice([75, 80, 85, 90])}% of the property value.",
        lambda r: f"Home loan tenure shall not exceed {r.choice([15, 20, 25, 30])} years, and the borrower's age at maturity must not exceed {r.choice([60, 65, 70])} years.",
        lambda r: f"The processing fee for home loans is {r.choice([0.5, 0.75, 1.0])}% of the sanctioned amount plus applicable GST, subject to a minimum of Rs. {r.choice([5000, 7500, 10000])}.",
        lambda r: "Pre-closure of floating-rate home loans taken by individual borrowers attracts no pre-payment charge.",
        lambda r: "Staged disbursement must be linked to construction progress certified by an empanelled technical valuer.",
        lambda r: f"The fixed obligation to income ratio (FOIR) must not exceed {r.choice([50, 55, 60])}% of net monthly income for salaried applicants.",
        lambda r: f"Legal and technical verification must be completed within {r.choice([5, 7, 10])} working days of file login.",
        lambda r: f"The interest rate is linked to the external benchmark and resets every {r.choice([3, 6, 12])} months.",
        lambda r: f"A top-up home loan is permitted only after {r.choice([6, 12, 18])} months of regular repayment on the existing loan.",
        lambda r: f"Co-applicants who are legal heirs of the property owner must be included, and each shall sign the sanction letter within {r.choice([7, 15, 30])} days.",
    ],
    "lap": [
        lambda r: f"The maximum LTV for loan against property on residential property is {r.choice([55, 60, 65])}% and on commercial property is {r.choice([50, 55, 60])}% of the market value.",
        lambda r: f"Loan against property tenure shall not exceed {r.choice([10, 12, 15])} years for salaried and {r.choice([10, 12, 15])} years for self-employed borrowers.",
        lambda r: f"Two empanelled valuers must assess the property where the loan exceeds Rs. {r.choice([50, 100, 200])} lakh.",
        lambda r: "A registered mortgage or mortgage by deposit of title deeds must be created before the first disbursement.",
        lambda r: "Loan proceeds must not be used for speculative activity, capital market investment or purchase of agricultural land.",
        lambda r: f"The processing fee for loan against property is {r.choice([0.75, 1.0, 1.25])}% of the sanctioned amount plus applicable GST.",
        lambda r: f"Original title documents must be held in safe custody and returned within {r.choice([15, 30])} days of loan closure.",
        lambda r: f"Property insurance is mandatory for the full loan tenure and must be renewed at least {r.choice([15, 30])} days before expiry.",
        lambda r: f"A legal search report covering at least {r.choice([13, 30])} years of title history is required before sanction.",
    ],
    "enach": [
        lambda r: f"A one-time e-NACH mandate registration charge of Rs. {r.choice([100, 150, 250])} applies to every new retail loan.",
        lambda r: f"If an e-NACH presentation fails because of insufficient balance, a bounce charge of Rs. {r.choice([300, 400, 500])} shall be levied per instance.",
        lambda r: f"Customers must not be charged more than {r.choice([2, 3, 4])} bounce charges in a single quarter.",
        lambda r: "The e-NACH mandate must be registered before the first EMI is due.",
        lambda r: f"The e-NACH debit must be presented at least {r.choice([2, 3])} working days before the EMI due date.",
        lambda r: f"A mandate cancellation request must be actioned within {r.choice([3, 5, 7])} working days of receipt.",
        lambda r: f"The maximum debit limit on an e-NACH mandate shall not exceed {r.choice([110, 120, 150])}% of the EMI amount.",
        lambda r: f"Failed mandate registrations must be retried with the customer within {r.choice([2, 5])} working days.",
        lambda r: f"Customers must receive an SMS intimation {r.choice([2, 3])} days before each e-NACH debit.",
    ],
    "kyc_aml": [
        lambda r: "KYC must be refreshed every 10 years for low-risk customers, every 8 years for medium-risk customers and every 2 years for high-risk customers.",
        lambda r: f"Suspicious transaction reports must be filed with FIU-IND within {r.choice([7, 7, 10])} days of arriving at the conclusion that a transaction is suspicious.",
        lambda r: f"Cash transactions above Rs. {r.choice([10, 10, 5])} lakh in a month must be reported as cash transaction reports.",
        lambda r: "Customer due diligence is mandatory before establishing an account-based relationship.",
        lambda r: "Beneficial owners of non-individual customers must be identified and verified before onboarding.",
        lambda r: f"Customer identification records must be preserved for {r.choice([5, 5, 10])} years after the end of the business relationship.",
        lambda r: "Politically exposed persons require senior management approval before onboarding.",
        lambda r: f"Video-based customer identification must be completed by a trained official and recorded with a timestamp within {r.choice([24, 48])} hours.",
        lambda r: "Customers who refuse to provide mandatory KYC documents must not be onboarded.",
    ],
    "credit_appraisal": [
        lambda r: f"The minimum credit bureau score for retail loan approval is {r.choice([700, 725, 750])}.",
        lambda r: f"Applicants with more than {r.choice([30, 60, 90])} days past due in the last {r.choice([6, 12, 24])} months must be referred to the credit committee.",
        lambda r: f"The debt service coverage ratio (DSCR) must be at least {r.choice([1.2, 1.25, 1.5])} for business loans.",
        lambda r: f"A credit appraisal memo must be approved by the sanctioning authority within the delegated limit of Rs. {r.choice([25, 50, 100, 500])} lakh.",
        lambda r: "Income documents must be verified against bank statements for the last six months.",
        lambda r: "Any deviation from the credit policy requires written approval from the designated deviation authority.",
        lambda r: f"Reference checks must be completed with at least {r.choice([2, 3])} independent contacts before sanction.",
        lambda r: f"Self-employed applicants must have at least {r.choice([2, 3])} years of business continuity.",
        lambda r: f"The fixed obligation to income ratio (FOIR) must not exceed {r.choice([50, 55, 60])}% of net monthly income for salaried applicants.",
    ],
    "collections": [
        lambda r: f"A soft reminder must be sent {r.choice([3, 5, 7])} days before the EMI due date.",
        lambda r: f"The first collection call is made {r.choice([1, 2, 3])} days after the EMI becomes overdue.",
        lambda r: "Field collection visits are permitted only between 8:00 AM and 7:00 PM.",
        lambda r: f"Penal charges of {r.choice([2, 3, 4])}% per annum apply on the overdue amount and must not be capitalised.",
        lambda r: f"Repossession may begin only after a {r.choice([60, 60, 90])} day notice has been served under the SARFAESI Act.",
        lambda r: f"Customer grievances on collection conduct must be resolved within {r.choice([7, 15, 30])} days.",
        lambda r: "Collection agents must carry a company authorisation letter and photo identification at all times.",
        lambda r: "Third parties, including relatives and employers, must not be contacted about the customer's dues.",
        lambda r: f"Accounts overdue by more than {r.choice([90, 120, 180])} days must be escalated to the legal recovery team.",
    ],
}

# Natural-language questions whose wording matches the generated policy text.
BENCH_QUERIES = [
    "maximum LTV ratio for home loans",
    "e-NACH bounce charge per instance",
    "KYC must be refreshed every 10 years for low-risk customers",
    "FOIR must not exceed net monthly income for salaried applicants",
    "field collection visits permitted between 8:00 AM and 7:00 PM",
]


def build_plan(total_chunks: int, circulars: int):
    """Return a list of (topic, department, title, circular_number, tier) for each circular."""
    weights = [t[1] for t in TOPICS]
    scale = circulars / sum(weights)
    counts = [max(1, round(w * scale)) for w in weights]
    counts[0] += circulars - sum(counts)
    plan, i = [], 0
    for (topic, _, dept, title), n in zip(TOPICS, counts):
        for _ in range(n):
            circ = f"SFL/POL/2026/{9000 + i:05d}"
            tier = "manager" if i % 5 == 4 else "general"  # exactly 20% manager
            plan.append((topic, dept, title, circ, tier))
            i += 1
    return plan


def make_chunk(topic: str, title: str, circ: str, idx: int, rng: random.Random) -> str:
    sentences = rng.sample(TEMPLATES[topic], k=3)
    body = " ".join(fn(rng) for fn in sentences)
    return f"{title}, clause {1 + idx // 20}.{idx % 20 + 1}\n\n{body}"


async def embed_batch(texts):
    def work():
        return [(None, compute_sparse_bm25_vector(t)) for t in texts]
    sparse = await asyncio.to_thread(work)
    dense = await asyncio.gather(*(get_dense_embedding(t, None) for t in texts))
    return dense, [s for _, s in sparse]


async def seed(args) -> None:
    if os.getenv("OPENROUTER_API_KEY", "").strip() and os.getenv("USE_OPENROUTER_EMBEDDINGS", "").strip().lower() in {"1", "true", "yes"} and not args.force:
        sys.exit("USE_OPENROUTER_EMBEDDINGS is on: seeding would make 100k paid embedding API calls. Re-run with --force to proceed anyway.")

    coll = load_hot_config()["retrieval"]["qdrant_collection"]
    per_circ = args.chunks // args.circulars
    plan = build_plan(args.chunks, args.circulars)
    total = per_circ * len(plan)
    pg = await asyncpg.create_pool(os.getenv("POSTGRES_URL"), min_size=1, max_size=2)
    qd = AsyncQdrantClient(url=os.getenv("QDRANT_URL"), api_key=os.getenv("QDRANT_API_KEY") or None, timeout=180)
    await ensure_qdrant_collection(qd, coll)
    await ensure_payload_indexes(qd, coll)

    docs = {}
    async with pg.acquire() as conn:
        for topic, dept, title, circ, tier in plan:
            doc_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"sf-seed:{circ}"))
            docs[circ] = doc_id
            await conn.execute(
                """INSERT INTO document_registry (doc_id, file_name, file_sha256, circular_number, department, access_tier, ingest_status)
                   VALUES ($1::uuid, $2, $3, $4, $5, $6, 'PROCESSING')
                   ON CONFLICT (file_sha256) DO UPDATE SET ingest_status = 'PROCESSING'""",
                doc_id, f"{topic}_{circ.split('/')[-1]}.txt", hashlib.sha256(f"sf-seed:{circ}".encode()).hexdigest(),
                circ, dept, tier,
            )
    print(f"Seeding {total:,} chunks across {len(plan)} circulars (batches of {BATCH}) into '{coll}'", flush=True)

    t0 = time.perf_counter()
    done, batch_no, upsert_task = 0, 0, None
    buf = []  # (doc_id, idx, circ, dept, tier, text)

    async def flush(items):
        nonlocal done, batch_no, upsert_task
        dense, sparse = await embed_batch([it[5] for it in items])
        points = []
        for (doc_id, idx, circ, dept, tier, text), d, (si, sv) in zip(items, dense, sparse):
            points.append(models.PointStruct(
                id=str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{doc_id}:{idx}")),
                vector={"dense": d, "bm25": models.SparseVector(indices=si, values=sv)},
                payload={"doc_id": doc_id, "chunk_index": idx, "circular_number": circ, "department": dept,
                         "access_tier": tier, "policy_status": "ACTIVE", "source": "document", "text": text},
            ))
        if upsert_task:
            await upsert_task  # overlap: embed next batch while previous uploads
        upsert_task = asyncio.create_task(qd.upsert(collection_name=coll, points=points, wait=True))
        done += len(points); batch_no += 1
        if batch_no % 10 == 0 or done == total:
            el = time.perf_counter() - t0
            print(f"  batch {batch_no:>3} | {done:>7,}/{total:,} chunks | {el:6.1f}s | {done / el:6.0f} chunks/s", flush=True)

    for topic, dept, title, circ, tier in plan:
        rng = R(f"sf-seed:{circ}")
        for idx in range(per_circ):
            buf.append((docs[circ], idx, circ, dept, tier, make_chunk(topic, title, circ, idx, rng)))
            if len(buf) == BATCH:
                await flush(buf); buf = []
    if buf:
        await flush(buf)
    if upsert_task:
        await upsert_task

    async with pg.acquire() as conn:
        await conn.execute(
            "UPDATE document_registry SET ingest_status = 'INDEXED', chunk_count = $1, indexed_at = NOW() WHERE doc_id = ANY($2::uuid[])",
            per_circ, list(docs.values()),
        )
    n_pts = (await qd.count(coll, exact=True)).count
    n_mgr = (await qd.count(coll, count_filter=models.Filter(must=[models.FieldCondition(key="access_tier", match=models.MatchValue(value="manager"))]), exact=True)).count
    n_docs = await pg.fetchval("SELECT count(*) FROM document_registry WHERE ingest_status = 'INDEXED'")
    print(f"Done in {time.perf_counter() - t0:.1f}s. Qdrant points={n_pts:,} (manager tier {n_mgr:,} = {n_mgr / max(1, n_pts):.0%}); registry INDEXED circulars={n_docs}", flush=True)
    await pg.close(); await qd.close()


async def one_request(client, query):
    t0 = time.perf_counter()
    ttfb, final = None, {}
    async with client.stream("POST", CHAT_URL, json={"query": query, "access_tier": "general"}) as resp:
        if resp.status_code == 429:
            return None
        resp.raise_for_status()
        async for line in resp.aiter_lines():
            if ttfb is None:
                ttfb = (time.perf_counter() - t0) * 1000
            if line.startswith("data: "):
                d = json.loads(line[6:])
                if d.get("done"):
                    final = d
    total = (time.perf_counter() - t0) * 1000
    return {"ttfb": ttfb, "total": total, "server": final.get("latency_ms"), "layer": final.get("cache_layer", "BLOCKED"),
            "conf": final.get("confidence"), "escalated": final.get("escalated", False)}


async def bench() -> None:
    rd = redis.from_url(os.getenv("REDIS_URL"), decode_responses=True)
    # Cold start: drop only cache keys (answer caches and the embedding cache).
    for pattern in ("l1:*", "l2:*", "l4:*"):
        async for k in rd.scan_iter(match=pattern, count=1000):
            await rd.delete(k)
    await rd.aclose()

    rows = []
    async with httpx.AsyncClient(timeout=60.0) as client:
        for q in BENCH_QUERIES:
            for phase in ("cold", "warm 1", "warm 2", "warm 3"):
                r = await one_request(client, q)
                if r is None:  # rate limited: wait for the next minute bucket
                    wait = 61 - (time.time() % 60)
                    print(f"  rate limit reached, waiting {wait:.0f}s...", flush=True)
                    await asyncio.sleep(wait)
                    r = await one_request(client, q)
                rows.append((q, phase, r))

    print("\nLatency test against /api/v1/chat (milliseconds)")
    print(f"{'query':<62}{'phase':<8}{'total':>9}{'1st byte':>10}{'server':>8}  cache layer / confidence")
    for q, phase, r in rows:
        flag = "  <-- ESCALATED, not cached" if r["escalated"] else ""
        print(f"{q[:60]:<62}{phase:<8}{r['total']:>9.1f}{r['ttfb']:>10.1f}{str(r['server']):>8}  {r['layer']} / {r['conf']}{flag}")
    cold = [r["total"] for _, p, r in rows if p == "cold"]
    warm = [r["total"] for _, p, r in rows if p != "cold"]
    cs = [r["server"] for _, p, r in rows if p == "cold" and r["server"] is not None]
    ws = [r["server"] for _, p, r in rows if p != "cold" and r["server"] is not None]
    print(f"\ncold: mean {statistics.mean(cold):.1f} ms, min {min(cold):.1f}, max {max(cold):.1f} (server-side mean {statistics.mean(cs):.1f} ms)")
    print(f"warm: mean {statistics.mean(warm):.1f} ms, min {min(warm):.1f}, max {max(warm):.1f} (server-side mean {statistics.mean(ws):.1f} ms)")
    print("total = full response incl. streamed tokens (streaming adds ~10-12 ms per word by design); server = latency_ms reported before streaming.")


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--chunks", type=int, default=100_000)
    ap.add_argument("--circulars", type=int, default=500)
    ap.add_argument("--bench-only", action="store_true")
    ap.add_argument("--no-bench", action="store_true")
    ap.add_argument("--force", action="store_true", help="seed even if an external embedding key is configured")
    args = ap.parse_args()
    if not args.bench_only:
        await seed(args)
    if not args.no_bench:
        await bench()


if __name__ == "__main__":
    asyncio.run(main())
