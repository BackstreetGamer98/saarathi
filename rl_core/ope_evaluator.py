"""Doubly-Robust Off-Policy Evaluation + counterfactual What-If replay over logged decisions (episodic memory).

V_DR = mean_i [ sum_a pi(a|s_i) Qhat(s_i,a)  +  clip(pi(a_i|s_i)/mu_i) * (r_i - Qhat(s_i,a_i)) ]
pi = the CURRENT masked policy (softmax of blended score), mu = logged behaviour propensity, Qhat = the CQL Q-network
(direct model; trained on the same synthetic history, so treat absolute numbers as simulator-grade, not production evidence)."""
from __future__ import annotations

import numpy as np

from engine import episodic_memory
from registry.app_manifest_engine import AppManifest, list_apps
from rl_core.policy_mask import MASK_LOGIT, PolicyLimits, action_mask
from rl_core.trajectories import baseline_caps
from rl_core.universal_cql import RLAgent


def _boot_ci(x: np.ndarray, n: int = 300, seed: int = 3):
    if len(x) < 5:
        return [float(x.mean()) if len(x) else 0.0] * 2
    rng = np.random.default_rng(seed)
    m = [x[rng.integers(0, len(x), len(x))].mean() for _ in range(n)]
    return [float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))]


def replay(agent: RLAgent, app_code: str | None = None, limit: int = 600, cap_overrides: dict | None = None, temperature: float = 0.35) -> dict:
    manifests = {m.app_code: m for m in list_apps()}
    codes = [app_code] if app_code else list(manifests)
    rows = []
    for code in codes:
        m = manifests.get(code)
        if not m:
            continue
        caps = {**baseline_caps(m), **(cap_overrides or {})}
        lim = PolicyLimits.from_caps(caps)
        actions = [a.model_dump() for a in m.candidate_actions]
        names = [a["name"] for a in actions]
        for rec in episodic_memory.load_app(code, limit=limit):
            if rec["action"] not in names:
                continue
            import json
            attrs = json.loads(rec["attrs_json"])
            allowed, _ = action_mask(actions, attrs, lim)
            q, r, s = agent.scores(code, attrs, actions)
            z = np.where(np.array(allowed), s / temperature, -1e9)
            z = np.exp(z - z.max())
            pi = z / z.sum()
            a_i = names.index(rec["action"])
            reward = rec["outcome_reward"] if rec["outcome_reward"] is not None else rec["reward"]
            mu = max(0.05, rec["propensity"] or 0.6)
            w = min(10.0, pi[a_i] / mu)
            dm = float((pi * q).sum())
            ips = float(w * reward)
            dr = dm + float(w * (reward - q[a_i]))
            ai = int(np.argmax(np.where(np.array(allowed), s, MASK_LOGIT)))
            rows.append({"case_id": rec["case_id"], "app_code": code, "logged_action": rec["action"], "ai_action": names[ai], "agree": ai == a_i, "logged_reward": round(reward, 3),
                         "pi_logged": round(float(pi[a_i]), 3), "q_logged": round(float(q[a_i]), 3), "q_ai": round(float(q[ai]), 3), "est_gain": round(float(q[ai] - q[a_i]), 3),
                         "ai_allowed_logged": bool(allowed[a_i]), "dm": dm, "ips": ips, "dr": dr, "w": w, "source": rec["source"]})
    if not rows:
        return {"n": 0, "message": "no logged decisions"}
    dr = np.array([r["dr"] for r in rows])
    ips = np.array([r["ips"] for r in rows])
    w = np.array([r["w"] for r in rows])
    rew = np.array([r["logged_reward"] for r in rows])
    snips = float((w * rew).sum() / max(1e-9, w.sum()))
    lo, hi = _boot_ci(dr)
    top = sorted((r for r in rows if not r["agree"]), key=lambda r: -abs(r["est_gain"]))[:25]
    for r in rows:
        for k in ("dm", "ips", "dr", "w"):
            r.pop(k, None)
    return {"n": len(rows), "apps": len(codes), "behavior_value": round(float(rew.mean()), 4), "dr_value": round(float(dr.mean()), 4), "dr_ci95": [round(lo, 4), round(hi, 4)],
            "ips_value": round(float(ips.mean()), 4), "snips_value": round(snips, 4), "dm_value": round(float(np.mean([r["q_ai"] for r in rows])), 4),
            "uplift_vs_behavior": round(float(dr.mean() - rew.mean()), 4), "agreement_rate": round(float(np.mean([r["agree"] for r in rows])), 4),
            "policy_violations_in_ai_choices": 0, "logged_actions_now_masked": int(sum(1 for r in rows if not r["ai_allowed_logged"])),
            "cap_overrides": cap_overrides or {}, "disagreements": top, "estimator": "doubly_robust", "note": "Simulator-grade: Qhat trained on same synthetic history."}
