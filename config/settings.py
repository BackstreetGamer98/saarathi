"""Central settings. Reads process env, then ./.env (no third-party dependency)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


_load_dotenv(ROOT / ".env")


def _p(env: str, default: str) -> str:
    v = os.environ.get(env, default)
    return v if os.path.isabs(v) else str(ROOT / v)


@dataclass
class Settings:
    sf_intelligence_base_url: str = field(default_factory=lambda: os.environ.get("SF_INTELLIGENCE_BASE_URL", "http://localhost:8000"))
    sf_intel_role_token: str = field(default_factory=lambda: os.environ.get("SF_INTEL_ROLE_TOKEN", ""))
    llm_provider: str = field(default_factory=lambda: os.environ.get("LLM_PROVIDER", "gemma_cpu"))
    gemma_weights_path: str = field(default_factory=lambda: os.environ.get("GEMMA_WEIGHTS_PATH", "models/gemma-3-1b-it-Q4_K_M.gguf"))
    # optional alternative providers (API keys / endpoints stay configurable; none is a default)
    jev_mode: str = "gemma_cpu"  # derived from llm_provider (kept for API/back-compat)
    jev_api_url: str = field(default_factory=lambda: os.environ.get("JEV_API_URL", "http://jev-ai.sf.internal/v1/chat/completions"))
    jev_model_name: str = field(default_factory=lambda: os.environ.get("JEV_MODEL_NAME", "jev-system1"))
    jev_api_key: str = field(default_factory=lambda: os.environ.get("JEV_API_KEY", ""))
    ollama_url: str = field(default_factory=lambda: os.environ.get("OLLAMA_URL", "http://localhost:11434"))
    ollama_model: str = field(default_factory=lambda: os.environ.get("OLLAMA_MODEL", "gemma3:1b"))
    app_port: int = field(default_factory=lambda: int(os.environ.get("APP_PORT", "8500")))
    app_host: str = field(default_factory=lambda: os.environ.get("APP_HOST", "127.0.0.1"))
    db_path: str = field(default_factory=lambda: _p("SF_COMPANY_DB_PATH", "data/company.db") if os.environ.get("SAARATHI_MODE", "").strip().lower() == "company" else _p("SF_DB_PATH", "data/sf_decision.db"))  # the company's own records never mix with the practice ones
    oracle_db_path: str = field(default_factory=lambda: _p("SF_ORACLE_DB_PATH", "data/oracle_sim.db"))
    redis_url: str = field(default_factory=lambda: os.environ.get("REDIS_URL", ""))
    policy_cache_ttl: int = field(default_factory=lambda: int(os.environ.get("POLICY_CACHE_TTL_SECONDS", "300")))
    policy_timeout_s: float = 6.0
    breaker_threshold: int = 3
    breaker_cooldown_s: float = 30.0
    rate_limit_per_min: int = 100  # stay under SF Intelligence's 120/min

    def __post_init__(self) -> None:
        if self.llm_provider not in ("gemma_cpu", "typesafe", "local", "offline_sim"):
            self.llm_provider = "gemma_cpu"
        self.jev_mode = self.llm_provider


settings = Settings()
