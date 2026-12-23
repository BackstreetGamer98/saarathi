"""Process-wide RL runtime: Q-agent + reward model, trained/loaded at startup."""
from __future__ import annotations

import hashlib
import threading
from pathlib import Path

from config.settings import ROOT, settings
from registry.app_manifest_engine import list_apps
from rl_core.reward_model import RewardModel
from rl_core.trajectories import make_trajectories
from rl_core.universal_cql import RLAgent

_agent: RLAgent | None = None
_rm: RewardModel | None = None
_lock = threading.Lock()


def _paths():
    d = Path(settings.db_path).parent
    return str(d / "cql.pt"), str(d / "reward_model.pt")


def get_agent() -> RLAgent:
    global _agent, _rm
    with _lock:
        if _agent is None:
            _agent = RLAgent()
            _rm = RewardModel(_agent)
        return _agent


def get_reward_model() -> RewardModel:
    get_agent()
    return _rm  # type: ignore


def bootstrap_rl(per_app: dict | int | None = None, epochs: int = 30, use_cache: bool = True) -> dict:
    """Behaviour-cloning warm start from seeded senior-manager trajectories (cached on disk keyed by catalog fingerprint)."""
    agent = get_agent()
    manifests = list_apps()
    deep = {"CV_UNDERWRITING", "HOME_LOAN_UW", "LAP_UW", "APF_TRANCHE", "CPC_FTR_ROUTING", "LEGAL_TITLE", "DEALER_TA", "ENACH_RECOVERY"}
    spec = per_app if per_app is not None else {m.app_code: (70 if m.app_code in deep else 14) for m in manifests}
    fp = hashlib.sha1((f"{epochs}|{sorted(spec.items()) if isinstance(spec, dict) else spec}|" + "|".join(f"{m.app_code}:{len(m.candidate_actions)}" for m in manifests)).encode()).hexdigest()[:10]
    qpath, rpath = _paths()
    fp_file = Path(qpath + ".fp")
    if use_cache and Path(qpath).exists() and fp_file.exists() and fp_file.read_text() == fp and agent.load(qpath):
        get_reward_model().load(rpath)
        return {**agent.train_report, "cached": True}
    traj = make_trajectories(manifests, spec)
    rep = agent.pretrain([{k: t[k] for k in ("app_code", "attrs", "actions", "chosen", "reward", "allowed")} for t in traj], epochs=epochs)
    agent.save(qpath)
    fp_file.write_text(fp)
    return {**rep, "cached": False}


def onboard_app(m, n: int = 48, epochs: int = 10) -> dict:
    """Cold-start a freshly registered app: short behaviour-cloning fine-tune on its own synthetic trajectories (derived from its
    manifest rules/profile) mixed with replay from other apps (anti-forgetting), plus synthetic precedents for episodic memory.
    No Python changes, no from-scratch retraining; ~1-2 s."""
    import random as _r
    import time as _t
    from engine import episodic_memory
    agent = get_agent()
    own = make_trajectories([m], n, seed=sum(map(ord, m.app_code)) % 10_000)
    others = [x for x in list_apps() if x.app_code != m.app_code]
    _r.Random(3).shuffle(others)
    replay = make_trajectories(others[:8], 12, seed=5)
    keep = ("app_code", "attrs", "actions", "chosen", "reward", "allowed")
    old = dict(agent.train_report)
    rep = agent.pretrain([{k: t[k] for k in keep} for t in own + replay], epochs=epochs, lr=1.5e-3)
    agent.train_report = {**old, "last_onboarding": {"app": m.app_code, **rep}}
    for i, t in enumerate(own):
        oc = t["outcome"]
        episodic_memory.add(f"HIST-{m.app_code[:8]}-{i:04d}", m.app_code, t["attrs"], t["action"]["name"], t["action"]["kind"], t["reward"], "seed", propensity=t["propensity"],
                            ftr_7d=oc["ftr_7d"], dpd_90d=oc["dpd_90d"], ts=_t.time() - (95 + i * 3) * 86400)
    return {"app": m.app_code, "trajectories": len(own), **rep}
