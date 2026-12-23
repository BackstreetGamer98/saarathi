"""RLHF reward model (Bradley-Terry preference loss) updated live from manager feedback and T+7d / T+90d outcomes.

Approve  -> +1.0 : recommended action preferred over every alternative
Override -> -0.5 : human's final action preferred over the AI recommendation (+ structured diff / reason tags logged)
Outcome  -> FTR(T+7d) / EMI DPD(T+90d) reward shapes the preference for the action actually taken.
The output layer starts at zero, so Day-1 behaviour equals the behaviour-cloned senior baseline."""
from __future__ import annotations

import json
import random
import threading
import time
from pathlib import Path
from typing import Optional

import numpy as np
import torch
import torch.nn.functional as F

from config.db import get_db
from rl_core.features import featurize
from rl_core.universal_cql import RLAgent, SetQNet, pack_actions, pack_states


def _init_db():
    get_db().executescript("""
    CREATE TABLE IF NOT EXISTS rlhf_events(
      id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, case_id TEXT, app_code TEXT, kind TEXT NOT NULL, reward REAL NOT NULL,
      loss_before REAL, loss_after REAL, param_delta REAL, update_ms REAL, reviewer TEXT, payload TEXT);""")


class RewardModel:
    def __init__(self, agent: RLAgent, lr: float = 5e-3):
        self.net = SetQNet(d=32, heads=4, zero_head=True)
        self.lr = lr
        self.opt = torch.optim.Adam(self.net.parameters(), lr=lr)
        self.lock = threading.RLock()
        self.buffer: list[dict] = []  # replay of preference pairs
        self.updates = 0
        agent.reward_model = self

    # ---------------------------------------------------------------- inference
    @torch.no_grad()
    def score(self, app_code: str, attrs: dict, actions: list[dict]) -> np.ndarray:
        keys, vals, mask = pack_states([featurize(attrs)])
        ak, an, aa, _ = pack_actions([app_code], [actions])
        with self.lock:
            self.net.eval()
            return self.net(keys, vals, mask, ak, an, aa)[0].numpy()

    def param_vector(self) -> torch.Tensor:
        return torch.cat([p.detach().flatten() for p in self.net.parameters()]).clone()

    # ---------------------------------------------------------------- learning
    def _loss(self, pairs: list[dict]) -> torch.Tensor:
        feats = [featurize(p["attrs"]) for p in pairs]
        keys, vals, mask = pack_states(feats)
        ak, an, aa, _ = pack_actions([p["app_code"] for p in pairs], [p["actions"] for p in pairs])
        r = self.net(keys, vals, mask, ak, an, aa)  # [B,A]
        c = torch.tensor([p["chosen"] for p in pairs])
        j = torch.tensor([p["rejected"] for p in pairs])
        w = torch.tensor([p["weight"] for p in pairs], dtype=torch.float32)
        rc, rj = r.gather(1, c[:, None]).squeeze(1), r.gather(1, j[:, None]).squeeze(1)
        bt = -(w * F.logsigmoid(rc - rj)).mean()
        anchor = torch.tensor([p.get("anchor", 0.0) for p in pairs], dtype=torch.float32)
        has = torch.tensor([p.get("anchor_on", 0.0) for p in pairs], dtype=torch.float32)
        # reward calibration: pin the AI-recommended / taken action's reward to the human signal (+1.0 / -0.5)
        has_r = torch.tensor([p.get("anchor_rej_on", 0.0) for p in pairs], dtype=torch.float32)
        anchor_r = torch.tensor([p.get("anchor_rej", 0.0) for p in pairs], dtype=torch.float32)
        calib = ((has * (rc - anchor) ** 2) + (has_r * (rj - anchor_r) ** 2)).mean() * 0.1
        return bt + calib

    def update(self, new_pairs: list[dict], steps: int = 6, replay: int = 24) -> dict:
        t0 = time.time()
        with self.lock:
            before = self.param_vector()
            self.net.train()
            with torch.no_grad():
                self.net.eval()
                loss_before = float(self._loss(new_pairs))
                self.net.train()
            for _ in range(steps):
                batch = new_pairs + random.sample(self.buffer, min(replay, len(self.buffer)))
                loss = self._loss(batch)
                self.opt.zero_grad()
                loss.backward()
                torch.nn.utils.clip_grad_norm_(self.net.parameters(), 2.0)
                self.opt.step()
            self.net.eval()
            with torch.no_grad():
                loss_after = float(self._loss(new_pairs))
            self.buffer.extend(new_pairs)
            self.buffer = self.buffer[-500:]
            self.updates += 1
            delta = float(torch.norm(self.param_vector() - before))
        return {"loss_before": round(loss_before, 5), "loss_after": round(loss_after, 5), "param_delta": round(delta, 6), "update_ms": round((time.time() - t0) * 1000, 2), "n_pairs": len(new_pairs)}

    # ---------------------------------------------------------------- feedback entry points
    def feedback(self, kind: str, case_id: str, app_code: str, attrs: dict, actions: list[dict], recommended: int, final: int, reviewer: str = "",
                 payload: Optional[dict] = None, outcome_reward: Optional[float] = None, allowed: Optional[list[bool]] = None) -> dict:
        """kind: APPROVE | OVERRIDE | OUTCOME"""
        pairs = []
        others = [i for i in range(len(actions)) if i != final and (allowed is None or allowed[i])]
        if kind == "APPROVE":
            reward = 1.0
            for j in others:
                pairs.append({"attrs": attrs, "app_code": app_code, "actions": actions, "chosen": final, "rejected": j, "weight": 1.0, "anchor": 1.0, "anchor_on": 1.0})
        elif kind == "OVERRIDE" and final == recommended:  # same action, human corrected the form fields only
            reward = -0.5
            for j in others:
                pairs.append({"attrs": attrs, "app_code": app_code, "actions": actions, "chosen": final, "rejected": j, "weight": 0.3})
        elif kind == "OVERRIDE":
            reward = -0.5
            pairs.append({"attrs": attrs, "app_code": app_code, "actions": actions, "chosen": final, "rejected": recommended, "weight": 1.5, "anchor": 0.5, "anchor_on": 1.0, "anchor_rej": -0.5, "anchor_rej_on": 1.0})
            for j in others:
                if j != recommended:
                    pairs.append({"attrs": attrs, "app_code": app_code, "actions": actions, "chosen": final, "rejected": j, "weight": 0.5})
        else:  # OUTCOME
            reward = float(outcome_reward or 0.0)
            wgt = max(0.3, abs(reward) * 1.5)
            if reward >= 0:
                for j in others:
                    pairs.append({"attrs": attrs, "app_code": app_code, "actions": actions, "chosen": final, "rejected": j, "weight": wgt})
            else:
                alt = [j for j in others] or [final]
                for j in alt:
                    pairs.append({"attrs": attrs, "app_code": app_code, "actions": actions, "chosen": j, "rejected": final, "weight": wgt})
        if not pairs:
            pairs.append({"attrs": attrs, "app_code": app_code, "actions": actions, "chosen": final, "rejected": recommended if recommended != final else (final + 1) % len(actions), "weight": 0.2})
        r_before = float(self.score(app_code, attrs, actions)[recommended])
        res = self.update(pairs)
        r_after = float(self.score(app_code, attrs, actions)[recommended])
        _init_db()
        get_db().execute("INSERT INTO rlhf_events(ts,case_id,app_code,kind,reward,loss_before,loss_after,param_delta,update_ms,reviewer,payload) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                         (time.time(), case_id, app_code, kind, reward, res["loss_before"], res["loss_after"], res["param_delta"], res["update_ms"], reviewer,
                          json.dumps({**(payload or {}), "rm_reward_recommended_before": r_before, "rm_reward_recommended_after": r_after}, default=str)))
        return {**res, "reward": reward, "rm_reward_recommended_before": round(r_before, 4), "rm_reward_recommended_after": round(r_after, 4), "kind": kind}

    # ---------------------------------------------------------------- persistence
    def save(self, path: str):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        torch.save({"net": self.net.state_dict(), "updates": self.updates}, path)

    def load(self, path: str) -> bool:
        try:
            ck = torch.load(path, map_location="cpu", weights_only=True)
            self.net.load_state_dict(ck["net"])
            self.updates = ck.get("updates", 0)
            return True
        except Exception:
            return False


def governance_stats() -> dict:
    _init_db()
    rows = [dict(r) for r in get_db().execute("SELECT * FROM rlhf_events ORDER BY id").fetchall()]
    cum, curve = 0.0, []
    for r in rows:
        cum += r["reward"]
        curve.append({"i": len(curve) + 1, "ts": r["ts"], "kind": r["kind"], "reward": r["reward"], "cumulative": round(cum, 3), "loss_after": r["loss_after"], "case_id": r["case_id"]})
    hitl = [r for r in rows if r["kind"] in ("APPROVE", "OVERRIDE")]
    n_ap = sum(1 for r in hitl if r["kind"] == "APPROVE")
    return {"events": len(rows), "approvals": n_ap, "overrides": len(hitl) - n_ap, "outcomes": sum(1 for r in rows if r["kind"] == "OUTCOME"),
            "acceptance_rate": round(n_ap / len(hitl), 3) if hitl else None, "curve": curve[-200:], "mean_reward": round(cum / len(rows), 3) if rows else None,
            "mean_update_ms": round(sum(r["update_ms"] for r in rows) / len(rows), 2) if rows else None}
