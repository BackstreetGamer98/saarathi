import os
import tempfile
from pathlib import Path

import pytest

_TMP = tempfile.mkdtemp(prefix="sf_scrutiny_")
os.environ["SF_DB_PATH"] = str(Path(_TMP) / "t.db")
os.environ["SF_ORACLE_DB_PATH"] = str(Path(_TMP) / "o.db")
os.environ["SF_SKIP_SEED"] = "1"          # tests build their own fixtures
os.environ["LLM_PROVIDER"] = "offline_sim"  # suite is deterministic; Gemma tests switch provider explicitly
os.environ["SF_INTEL_ROLE_TOKEN"] = ""
os.environ["POLICY_MODE"] = "practice"

from config.settings import settings  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _boot():
    from registry.app_manifest_engine import ensure_catalog
    from seed.seed_data import seed_episodic, seed_oracle
    from engine.runtime import bootstrap_rl
    from registry.app_manifest_engine import list_apps
    ensure_catalog()
    seed_oracle()
    seed_episodic(list_apps())
    bootstrap_rl(per_app=30, epochs=20, use_cache=False)
    yield


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient
    from tests.engine_app import app
    with TestClient(app) as c:
        yield c
