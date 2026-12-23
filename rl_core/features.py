"""Feature hashing shared by the Q-network, reward model and episodic memory.
A case is an arbitrary *set* of (feature_key_hash, normalized_value) pairs – no fixed schema."""
from __future__ import annotations

import hashlib
import math
from typing import Any

import numpy as np

N_BUCKETS = 2048
ID_KEYS = {"applicant_name", "borrower_id", "property_address", "survey_number", "file_id", "loan_account", "project_name", "dealer_name", "pan",
           "property_ref", "case_id", "notes", "remarks", "ai_rationale", "ai_decision"}
KIND_IDX = {"approve": 0, "approve_modified": 1, "escalate": 2, "reject": 3, "hold": 4}


def h(s: str, mod: int = N_BUCKETS) -> int:
    return int(hashlib.md5(s.encode()).hexdigest()[:8], 16) % mod


def normalize_value(v: float) -> float:
    a = abs(v)
    if a <= 1.5:
        return float(v)
    if a <= 100:
        return float(v) / 100.0
    if a <= 1000:
        return float(v) / 1000.0
    return math.copysign(math.log10(a) / 10.0, v)


def featurize(attrs: dict[str, Any]) -> list[tuple[int, float]]:
    out: list[tuple[int, float]] = []
    for k, v in sorted(attrs.items()):
        if k in ID_KEYS or v is None or isinstance(v, (dict, list)):
            continue
        if isinstance(v, bool):
            out.append((h("f:" + k), 1.0 if v else 0.0))
        elif isinstance(v, (int, float)):
            if math.isfinite(v):
                out.append((h("f:" + k), normalize_value(float(v))))
        elif isinstance(v, str) and len(v) <= 30:
            out.append((h(f"c:{k}={v.strip().lower()}"), 1.0))
    return out


def feature_names(attrs: dict[str, Any]) -> list[str]:
    names = []
    for k, v in sorted(attrs.items()):
        if k in ID_KEYS or v is None or isinstance(v, (dict, list)):
            continue
        if isinstance(v, (bool, int, float)):
            if isinstance(v, float) and not math.isfinite(v):
                continue
            names.append(k)
        elif isinstance(v, str) and len(v) <= 30:
            names.append(f"{k}={v}")
    return names


def action_ids(app_code: str, action: dict) -> tuple[int, int, int]:
    """(kind_idx, action_name_bucket, app_bucket) – unseen apps/actions still map to a usable embedding via `kind`."""
    return KIND_IDX.get(action["kind"], 0), h("a:" + action["name"]), h("app:" + app_code, 512)


def state_embedding(attrs: dict, dim: int = 256) -> np.ndarray:
    v = np.zeros(dim, dtype=np.float32)
    for idx, val in featurize(attrs):
        sign = 1.0 if (idx * 2654435761) & 1 else -1.0
        v[idx % dim] += sign * (0.25 + val)  # presence + magnitude
    n = np.linalg.norm(v)
    return v / n if n else v
