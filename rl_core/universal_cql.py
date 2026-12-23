"""Universal policy-masked Conservative Q-Learning.

Q(StateSet, ActionEmb): a variable-size set encoder (hashed feature-key embedding + value MLP, self-attention, learnable CLS)
is queried by action embeddings through cross-attention. Any app / field set / action list is representable without retraining
a head: unseen fields map to hash buckets and unseen actions inherit their `kind` embedding.
Hard-cap masking happens OUTSIDE the network (rl_core.policy_mask), so violations are impossible by construction."""
from __future__ import annotations

import math
import random
import threading
import time
from pathlib import Path
from typing import Optional

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

from rl_core.features import N_BUCKETS, action_ids, feature_names, featurize
from rl_core.policy_mask import MASK_LOGIT, PolicyLimits, action_mask, merge_caps, modified_terms, violations  # re-exported

torch.set_num_threads(max(1, min(4, torch.get_num_threads())))


class SetQNet(nn.Module):
    def __init__(self, d: int = 64, heads: int = 4, zero_head: bool = False):
        super().__init__()
        self.d = d
        self.key_emb = nn.Embedding(N_BUCKETS, d)
        self.val_proj = nn.Sequential(nn.Linear(1, d), nn.GELU(), nn.Linear(d, d))
        self.cls = nn.Parameter(torch.randn(1, 1, d) * 0.1)
        self.self_attn = nn.MultiheadAttention(d, heads, batch_first=True)
        self.ln1, self.ln2 = nn.LayerNorm(d), nn.LayerNorm(d)
        self.ff = nn.Sequential(nn.Linear(d, 2 * d), nn.GELU(), nn.Linear(2 * d, d))
        self.act_kind, self.act_name, self.act_app = nn.Embedding(5, d), nn.Embedding(N_BUCKETS, d), nn.Embedding(512, d)
        self.cross = nn.MultiheadAttention(d, heads, batch_first=True)
        self.q_head = nn.Sequential(nn.Linear(3 * d, d), nn.GELU(), nn.Linear(d, 1))
        if zero_head:
            nn.init.zeros_(self.q_head[-1].weight)
            nn.init.zeros_(self.q_head[-1].bias)

    def encode(self, keys, vals, mask):
        B = keys.shape[0]
        tok = self.key_emb(keys) + self.val_proj(vals.unsqueeze(-1))
        x = torch.cat([self.cls.expand(B, 1, -1), tok], 1)
        pad = torch.cat([torch.zeros(B, 1, dtype=torch.bool), ~mask], 1)
        h, _ = self.self_attn(x, x, x, key_padding_mask=pad)
        x = self.ln1(x + h)
        x = self.ln2(x + self.ff(x))
        return x, pad

    def forward(self, keys, vals, mask, ak, an, aa):
        x, pad = self.encode(keys, vals, mask)
        act = self.act_kind(ak) + self.act_name(an) + self.act_app(aa)
        ctx, _ = self.cross(act, x, x, key_padding_mask=pad)
        pooled = x[:, 0:1, :].expand(-1, act.shape[1], -1)
        return self.q_head(torch.cat([ctx, act, pooled], -1)).squeeze(-1)


# ----------------------------------------------------------------------------- packing
def pack_states(feats: list[list[tuple[int, float]]]):
    B, N = len(feats), max(1, max((len(f) for f in feats), default=1))
    keys, vals, mask = torch.zeros(B, N, dtype=torch.long), torch.zeros(B, N), torch.zeros(B, N, dtype=torch.bool)
    for i, f in enumerate(feats):
        for j, (k, v) in enumerate(f):
            keys[i, j], vals[i, j], mask[i, j] = k, v, True
    return keys, vals, mask


def pack_actions(app_codes: list[str], actions: list[list[dict]]):
    B, A = len(actions), max(len(a) for a in actions)
    ak, an, aa = (torch.zeros(B, A, dtype=torch.long) for _ in range(3))
    amask = torch.zeros(B, A, dtype=torch.bool)
    for i, (app, acts) in enumerate(zip(app_codes, actions)):
        for j, a in enumerate(acts):
            ak[i, j], an[i, j], aa[i, j] = action_ids(app, a)
            amask[i, j] = True
    return ak, an, aa, amask


class RLAgent:
    """Holds Q-network + (late-bound) reward model; thread-safe inference."""

    def __init__(self, seed: int = 7):
        torch.manual_seed(seed)
        random.seed(seed)
        np.random.seed(seed)
        self.q = SetQNet()
        self.lock = threading.RLock()
        self.trained = False
        self.train_report: dict = {}
        self.reward_model = None  # set by rl_core.reward_model.attach
        self.blend = 1.0
        self.temperature = 0.35

    # ---------------------------------------------------------------- scoring
    @torch.no_grad()
    def q_values(self, app_code: str, attrs: dict, actions: list[dict]) -> np.ndarray:
        keys, vals, mask = pack_states([featurize(attrs)])
        ak, an, aa, _ = pack_actions([app_code], [actions])
        with self.lock:
            self.q.eval()
            return self.q(keys, vals, mask, ak, an, aa)[0].numpy()

    def rm_values(self, app_code: str, attrs: dict, actions: list[dict]) -> np.ndarray:
        if self.reward_model is None:
            return np.zeros(len(actions), dtype=np.float32)
        return self.reward_model.score(app_code, attrs, actions)

    def scores(self, app_code: str, attrs: dict, actions: list[dict]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        q = self.q_values(app_code, attrs, actions)
        r = self.rm_values(app_code, attrs, actions)
        return q, r, q + self.blend * r

    def recommend(self, app_code: str, attrs: dict, actions: list[dict], caps: dict, with_shap: bool = True) -> dict:
        lim = PolicyLimits.from_caps(caps)
        allowed, viol = action_mask(actions, attrs, lim)
        q, r, s = self.scores(app_code, attrs, actions)
        logits = np.where(np.array(allowed), s, MASK_LOGIT)
        idx = int(np.argmax(logits))
        z = np.where(np.array(allowed), s / self.temperature, -1e9)
        z = np.exp(z - z.max())
        p = z / z.sum()
        rows = []
        for i, a in enumerate(actions):
            rows.append({"name": a["name"], "kind": a["kind"], "label": a.get("label", ""), "q": round(float(q[i]), 4), "reward_model": round(float(r[i]), 4),
                         "score": round(float(s[i]), 4), "allowed": bool(allowed[i]), "logit": float(logits[i]), "prob": round(float(p[i]), 4),
                         "mask_reason": None if allowed[i] else "; ".join(f"{v['cap']} {v['actual']:.1f} vs {v['limit']:.1f}" for v in viol) or "policy"})
        out = {"recommended": actions[idx], "recommended_index": idx, "actions": rows, "violations": viol, "limits": lim.as_dict(),
               "confidence": round(float(p[idx]), 4), "modified_terms": modified_terms(attrs, lim), "n_masked": int(sum(1 for x in allowed if not x))}
        out["drivers"] = self.shap(app_code, attrs, actions[idx]) if with_shap else []
        return out

    # ---------------------------------------------------------------- SHAP (Shapley sampling over feature-set removal)
    @torch.no_grad()
    def shap(self, app_code: str, attrs: dict, action: dict, n_perm: int = 24, top: int = 8, seed: int = 11) -> list[dict]:
        feats, names = featurize(attrs), feature_names(attrs)
        n = len(feats)
        if n == 0:
            return []
        rng = random.Random(seed)
        sets, index = [], []
        for _ in range(n_perm):
            perm = list(range(n))
            rng.shuffle(perm)
            for j in range(n + 1):
                sets.append([feats[i] for i in perm[:j]])
            index.append(perm)
        keys, vals, mask = pack_states(sets)
        B = len(sets)
        ak, an, aa, _ = pack_actions([app_code] * B, [[action]] * B)
        with self.lock:
            self.q.eval()
            qv = self.q(keys, vals, mask, ak, an, aa)[:, 0].numpy().reshape(n_perm, n + 1)
        contrib = np.zeros(n)
        for p, perm in enumerate(index):
            for j, f in enumerate(perm):
                contrib[f] += qv[p, j + 1] - qv[p, j]
        contrib /= n_perm
        order = np.argsort(-np.abs(contrib))[:top]
        return [{"feature": names[i], "contribution": round(float(contrib[i]), 4), "value": attrs.get(names[i].split("=")[0])} for i in order]

    # ---------------------------------------------------------------- behaviour-cloning warm start + CQL
    def pretrain(self, samples: list[dict], epochs: int = 30, bs: int = 128, lr: float = 3e-3, alpha: float = 0.5, tau: float = 0.35) -> dict:
        """samples: {app_code, attrs, actions[list], chosen:int, reward:float, allowed:list[bool]}"""
        t0 = time.time()
        opt = torch.optim.Adam(self.q.parameters(), lr=lr)
        feats = [featurize(s["attrs"]) for s in samples]
        idx = list(range(len(samples)))
        hist = []
        with self.lock:
            self.q.train()
            for ep in range(epochs):
                random.shuffle(idx)
                tot = 0.0
                for b in range(0, len(idx), bs):
                    ids = idx[b:b + bs]
                    keys, vals, mask = pack_states([feats[i] for i in ids])
                    ak, an, aa, am = pack_actions([samples[i]["app_code"] for i in ids], [samples[i]["actions"] for i in ids])
                    allowed = torch.zeros_like(am)
                    for r, i in enumerate(ids):
                        allowed[r, :len(samples[i]["allowed"])] = torch.tensor(samples[i]["allowed"])
                    chosen = torch.tensor([samples[i]["chosen"] for i in ids])
                    rew = torch.tensor([samples[i]["reward"] for i in ids], dtype=torch.float32)
                    q = self.q(keys, vals, mask, ak, an, aa)
                    valid = am & allowed
                    logits = torch.where(valid, q / tau, torch.full_like(q, MASK_LOGIT))
                    bc = F.cross_entropy(logits, chosen)
                    q_data = q.gather(1, chosen[:, None]).squeeze(1)
                    td = F.mse_loss(q_data, rew)
                    cql = (torch.logsumexp(torch.where(valid, q, torch.full_like(q, MASK_LOGIT)), 1) - q_data).mean()
                    loss = bc + td + alpha * cql
                    opt.zero_grad()
                    loss.backward()
                    nn.utils.clip_grad_norm_(self.q.parameters(), 5.0)
                    opt.step()
                    tot += float(loss.detach()) * len(ids)
                hist.append(tot / len(idx))
            self.q.eval()
            acc = self._baseline_agreement(samples, feats)
        self.trained = True
        self.train_report = {"samples": len(samples), "epochs": epochs, "final_loss": round(hist[-1], 4), "first_loss": round(hist[0], 4),
                             "baseline_agreement": round(acc, 4), "seconds": round(time.time() - t0, 2)}
        return self.train_report

    @torch.no_grad()
    def _baseline_agreement(self, samples, feats, n: int = 400) -> float:
        ids = list(range(len(samples)))[:: max(1, len(samples) // n)]
        hit = 0
        for i in ids:
            s = samples[i]
            q = self.q_values(s["app_code"], s["attrs"], s["actions"])
            lg = np.where(np.array(s["allowed"]), q, MASK_LOGIT)
            hit += int(np.argmax(lg) == s["chosen"])
        return hit / max(1, len(ids))

    # ---------------------------------------------------------------- persistence
    def save(self, path: str):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        torch.save({"q": self.q.state_dict(), "report": self.train_report}, path)

    def load(self, path: str) -> bool:
        try:
            ck = torch.load(path, map_location="cpu", weights_only=True)
            self.q.load_state_dict(ck["q"])
            self.train_report, self.trained = ck.get("report", {}), True
            return True
        except Exception:
            return False
