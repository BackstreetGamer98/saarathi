"""Synthetic historical trajectories (senior-manager baseline + simulated outcomes) used for BC warm-start and episodic seeding."""
from __future__ import annotations

import math
import random
from typing import Optional

from engine.policy_bridge import DEFAULT_FALLBACK
from registry.app_manifest_engine import AppManifest, evaluate_criteria
from rl_core.policy_mask import PolicyLimits, action_mask, merge_caps, violations


def baseline_caps(m: AppManifest) -> dict:
    caps = dict(DEFAULT_FALLBACK.get(m.sf_intel_domain, {}))
    if m.query_credit_domain:
        for k, v in DEFAULT_FALLBACK["credit"].items():
            caps.setdefault(k, v)
    caps.update(m.fallback_hard_caps)
    return merge_caps([], caps)[0]


def gen_attrs(m: AppManifest, rng: random.Random) -> dict:
    prof = m.seed_profile
    a: dict = {}
    for k, spec in prof.items():
        t = spec[0]
        if t == "num":
            a[k] = round(rng.uniform(spec[1], spec[2]), 1)
        elif t == "int":
            a[k] = rng.randint(int(spec[1]), int(spec[2]))
        elif t == "cat":
            a[k] = rng.choice(spec[1])
        elif t == "bool":
            a[k] = rng.random() < 0.82
    if not prof:  # new app without a profile: derive plausible values from rule thresholds
        for r in m.criteria_rules:
            if r.field in a or isinstance(r.value, (list, str)) or r.value is None:
                continue
            v = r.value
            if isinstance(v, bool):
                a[r.field] = v if rng.random() < 0.8 else (not v)
            elif isinstance(v, (int, float)):
                a[r.field] = round(v * rng.uniform(0.6, 1.4), 1)
    return a


def teacher(m: AppManifest, attrs: dict, caps: dict, rng: random.Random, noise: float = 0.06) -> tuple[dict, dict]:
    actions = [a.model_dump() for a in m.candidate_actions]
    lim = PolicyLimits.from_caps(caps)
    viol = violations(attrs, lim)
    crit = evaluate_criteria(m, attrs)
    groups: dict = {}
    for a in actions:
        groups.setdefault(a["kind"], []).append(a)
    by = {k: rng.choice(v) for k, v in groups.items()}
    fails, flags = crit["counts"]["FAIL"], crit["counts"]["FLAG"]
    uncurable = any(not v["curable"] for v in viol)
    if fails >= 3 or (fails >= 1 and uncurable):
        pick = by.get("reject") or by.get("escalate") or by.get("hold") or actions[-1]
    elif fails >= 1:
        pick = by.get("escalate") or by.get("hold") or by.get("reject") or actions[-1]
    elif viol or flags >= 2:
        pick = by.get("approve_modified") or by.get("escalate") or by.get("hold") or actions[-1]
    elif flags == 1:
        pick = by.get("approve_modified") or by.get("approve") or actions[0]
    else:
        pick = by.get("approve") or actions[0]
    allowed, _ = action_mask(actions, attrs, lim)
    ok = {a["name"] for a, o in zip(actions, allowed) if o}
    if pick["name"] not in ok:  # a senior manager never picks a policy-barred action
        pick = by.get("escalate") or by.get("hold") or by.get("reject") or next(a for a in actions if a["name"] in ok)
    if rng.random() < noise:  # senior managers are not perfectly consistent
        pick = rng.choice([a for a in actions if a["name"] in ok])
    return pick, {"criteria": crit, "violations": viol}


def simulate_outcome(m: AppManifest, attrs: dict, action: dict, info: dict, rng: random.Random) -> dict:
    c = info["criteria"]["counts"]
    risk = 1 / (1 + math.exp(-(-2.2 + 1.3 * c["FAIL"] + 0.45 * c["FLAG"] + 0.9 * len(info["violations"]))))
    bad = rng.random() < risk
    kind = action["kind"]
    if kind in ("approve", "approve_modified"):
        reward = (-0.6 if kind == "approve_modified" else -1.0) if bad else 0.8
        dpd = rng.choice([35, 60, 95, 120]) if bad else 0
        ftr = (rng.random() > 0.55) if bad else (rng.random() > 0.08)
        return {"reward": reward, "dpd_90d": dpd, "ftr_7d": ftr, "bad": bad}
    reward = 0.5 if bad else -0.2
    return {"reward": reward, "dpd_90d": None, "ftr_7d": (rng.random() > 0.3), "bad": bad}


def make_trajectories(manifests: list[AppManifest], per_app: dict[str, int] | int = 40, seed: int = 7) -> list[dict]:
    rng = random.Random(seed)
    out = []
    for m in manifests:
        n = per_app if isinstance(per_app, int) else per_app.get(m.app_code, 12)
        caps = baseline_caps(m)
        actions = [a.model_dump() for a in m.candidate_actions]
        for i in range(n):
            attrs = gen_attrs(m, rng)
            lim = PolicyLimits.from_caps(caps)
            pick, info = teacher(m, attrs, caps, rng)
            allowed, _ = action_mask(actions, attrs, lim)
            oc = simulate_outcome(m, attrs, pick, info, rng)
            chosen = next(j for j, a in enumerate(actions) if a["name"] == pick["name"])
            out.append({"app_code": m.app_code, "attrs": attrs, "actions": actions, "chosen": chosen, "reward": oc["reward"], "allowed": allowed, "action": pick,
                        "outcome": oc, "propensity": 0.75, "idx": i})
    rng.shuffle(out)
    return out
