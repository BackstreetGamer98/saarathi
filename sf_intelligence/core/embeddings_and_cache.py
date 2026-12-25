import hashlib
import json
import math
import os
import re
from collections import Counter
from typing import Dict, List, Optional, Tuple
import httpx
import redis.asyncio as redis

from saarathi.redaction import redact

VECTOR_DIM = 1024

STOPWORDS = {
    "the", "is", "at", "which", "on", "and", "a", "an", "for", "to", "of",
    "in", "with", "as", "by", "this", "that", "are", "was", "be", "or", "from",
    "what", "how", "when", "where", "who", "can", "i", "we", "our", "policy",
}

LUA_INVALIDATE_CIRCULAR = """
local circ = ARGV[1]
local tag_key = 'tag:circ:' .. circ
local exact_keys = redis.call('SMEMBERS', tag_key)
local deleted = 0
for _, k in ipairs(exact_keys) do
    deleted = deleted + redis.call('DEL', k)
end
redis.call('DEL', tag_key)

for _, role in ipairs({'general', 'manager'}) do
    local sem_key = 'l2:sem:' .. role
    local items = redis.call('LRANGE', sem_key, 0, -1)
    if #items > 0 then
        redis.call('DEL', sem_key)
        for i = #items, 1, -1 do
            local entry = cjson.decode(items[i])
            local keep = true
            if entry['circulars'] then
                for _, c in ipairs(entry['circulars']) do
                    if c == circ then
                        keep = false
                        deleted = deleted + 1
                        break
                    end
                end
            end
            if keep then
                redis.call('LPUSH', sem_key, items[i])
            end
        end
    end
end
return deleted
"""


def _deterministic_1024_vector(text: str) -> List[float]:
    vec = [0.0] * VECTOR_DIM
    tokens = re.findall(r"[a-z0-9/_-]+", text.lower())
    if not tokens:
        tokens = ["empty"]
    for tok in tokens:
        digest = hashlib.sha256(tok.encode("utf-8")).digest()
        for i in range(0, 32, 4):
            idx = int.from_bytes(digest[i : i + 2], "big") % VECTOR_DIM
            sign = 1.0 if (digest[i + 2] & 1) == 0 else -1.0
            vec[idx] += sign * (1.0 + (digest[i + 3] / 255.0))
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


async def get_dense_embedding(
    text: str,
    redis_client: Optional[redis.Redis] = None,
    ttl_seconds: int = 604800,
) -> List[float]:
    clean = text.strip()
    # External embeddings are opt-in: they are not a :free model (small cost) and live in a
    # different vector space from the seeded deterministic vectors. Re-embed all data before enabling.
    api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
    use_external = os.getenv("USE_OPENROUTER_EMBEDDINGS", "").strip().lower() in {"1", "true", "yes"}
    space_mode = "openrouter_bge_large_1024" if (api_key and use_external) else "deterministic_1024"
    cache_key = f"l4:emb:{space_mode}:{hashlib.sha256(clean.encode('utf-8')).hexdigest()}"

    if redis_client is not None:
        try:
            cached = await redis_client.get(cache_key)
            if cached:
                return json.loads(cached)
        except Exception:
            pass

    vec: Optional[List[float]] = None
    if space_mode == "openrouter_bge_large_1024" and api_key:
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    "https://openrouter.ai/api/v1/embeddings",
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={"model": "baai/bge-large-en-v1.5", "input": redact(clean[:4000], []).text},
                )
                if resp.status_code == 200:
                    data = resp.json()["data"][0]["embedding"]
                    if len(data) == VECTOR_DIM:
                        vec = data
        except Exception:
            vec = None

    if vec is None:
        vec = _deterministic_1024_vector(clean)

    if redis_client is not None:
        try:
            await redis_client.setex(cache_key, ttl_seconds, json.dumps(vec))
        except Exception:
            pass

    return vec


def compute_sparse_bm25_vector(text: str) -> Tuple[List[int], List[float]]:
    tokens = [
        t for t in re.findall(r"[a-z0-9/_-]+", text.lower())
        if len(t) > 1 and t not in STOPWORDS
    ]
    if not tokens:
        return [1], [1.0]

    counts = Counter(tokens)
    k1 = 1.5
    index_weights: Dict[int, float] = {}

    for token, tf in counts.items():
        boost = 2.5 if re.match(r"^[a-z]{2,8}/[a-z]{2,5}/\d+", token) else 1.0
        h = int.from_bytes(hashlib.md5(token.encode("utf-8")).digest()[:4], "big") % 2_000_000_000 + 1
        score = boost * ((tf * (k1 + 1.0)) / (tf + k1))
        index_weights[h] = index_weights.get(h, 0.0) + score

    sorted_items = sorted(index_weights.items())
    return [k for k, _ in sorted_items], [v for _, v in sorted_items]


def cosine_similarity(a: List[float], b: List[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


class FourLayerCacheManager:
    def __init__(self, redis_client: redis.Redis):
        self.redis = redis_client

    def _exact_key(self, query: str, role: str) -> str:
        norm = re.sub(r"\s+", " ", query.strip().lower())
        h = hashlib.sha256(norm.encode("utf-8")).hexdigest()
        return f"l1:exact:{role}:{h}"

    async def lookup(
        self,
        query: str,
        query_embedding: List[float],
        role: str,
        l2_threshold: float = 0.94,
    ) -> Optional[Dict]:
        try:
            exact_raw = await self.redis.get(self._exact_key(query, role))
            if exact_raw:
                hit = json.loads(exact_raw)
                hit["cache_layer"] = "L1_EXACT"
                return hit

            sem_items = await self.redis.lrange(f"l2:sem:{role}", 0, 4999)
            best_sim = 0.0
            best_entry = None
            for raw in sem_items:
                entry = json.loads(raw)
                sim = cosine_similarity(query_embedding, entry["embedding"])
                if sim > best_sim:
                    best_sim = sim
                    best_entry = entry

            if best_entry and best_sim >= l2_threshold:
                return {
                    "answer": best_entry["answer"],
                    "citations": best_entry["citations"],
                    "confidence": best_entry["confidence"],
                    "cache_layer": f"L2_SEMANTIC ({best_sim:.2f})",
                    "model": best_entry.get("model"),
                    "tier": best_entry.get("tier"),
                }
        except Exception:
            return None
        return None

    async def store(
        self,
        query: str,
        query_embedding: List[float],
        role: str,
        answer: str,
        citations: List[str],
        confidence: float,
        l1_ttl: int = 86400,
        l2_max: int = 5000,
        model: Optional[str] = None,
        extra: Optional[Dict] = None,
    ) -> None:
        try:
            ex_key = self._exact_key(query, role)
            payload = {
                "answer": answer,
                "citations": citations,
                "confidence": confidence,
                "circulars": citations,
                "model": model,
                **(extra or {}),
            }
            await self.redis.setex(ex_key, l1_ttl, json.dumps(payload))
            for circ in citations:
                if circ:
                    await self.redis.sadd(f"tag:circ:{circ}", ex_key)

            sem_entry = {
                "embedding": query_embedding,
                "answer": answer,
                "citations": citations,
                "confidence": confidence,
                "circulars": citations,
                "model": model,
                **(extra or {}),
            }
            sem_key = f"l2:sem:{role}"
            await self.redis.lpush(sem_key, json.dumps(sem_entry))
            await self.redis.ltrim(sem_key, 0, l2_max - 1)
        except Exception:
            pass

    async def invalidate_similar(self, query: str, embedding: List[float], threshold: float = 0.85) -> int:
        """Purge the exact-match entry for `query` and every semantic (L2) entry close to it,
        so a freshly taught rule replaces stale answers on the same topic."""
        removed = 0
        for role in ("general", "manager"):
            try:
                removed += int(await self.redis.delete(self._exact_key(query, role)))
                key = f"l2:sem:{role}"
                items = await self.redis.lrange(key, 0, -1)
                keep = [raw for raw in items if cosine_similarity(embedding, json.loads(raw)["embedding"]) < threshold]
                if len(keep) != len(items):
                    removed += len(items) - len(keep)
                    pipe = self.redis.pipeline()
                    pipe.delete(key)
                    if keep:
                        pipe.rpush(key, *keep)
                    await pipe.execute()
            except Exception:
                pass
        return removed

    async def invalidate_by_circular(self, circular_number: str) -> int:
        if not circular_number:
            return 0
        try:
            res = await self.redis.eval(LUA_INVALIDATE_CIRCULAR, 0, circular_number)
            return int(res or 0)
        except Exception:
            return 0
