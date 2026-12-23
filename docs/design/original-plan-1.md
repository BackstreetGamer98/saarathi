# Plan 1 of 3: Foundation Merge — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn `SF_Decision_Command` into the single codebase that contains SF Intelligence in-process, a swappable `Brain` with Claude (PoC) and on-prem (ship) adapters behind a fail-closed redaction gateway, the design tokens, and a one-command deploy, so Plans 2 (Field Copilot) and 3 (Catalog, fraud gate, MITC) build on a tested base.

**Architecture:** SF Intelligence's FastAPI app becomes the package `policy_brain/`, mounted under `/policy` in Decision Command's API and called in-process by `engine/policy_bridge.py` (HTTP kept as fallback). A `Brain` Protocol in `brain/brain.py` is implemented by `ClaudeBrain` and `OnPremBrain`; both go through `copilot/redaction.py`, which tokenises identifiers before any outbound call and re-hydrates after. Venus's `company/` tooling is copied to `tools/company/` and used to X-ray both repos before anything moves.

**Tech Stack:** Python 3.11+, FastAPI, httpx, pydantic 2, asyncpg, qdrant-client, redis, anthropic SDK (PoC only), LiteLLM proxy (ship), React 18 + Vite + Tailwind 3 (existing frontend), Docker Compose. Tests: pytest + pytest-asyncio (`asyncio_mode = auto`).

**Spec:** `docs/superpowers/specs/2026-12-23-sf-decision-command-copilot-design.md`

## Global Constraints

- Python 3.11+. Both source repos are Python/FastAPI; keep that.
- The state-machine invariant stays: `run_pipeline()` can never reach `COMMITTED` (spec §4). No task in this plan touches `workflow/state_machine.py` except to add tests.
- No PII, documents or raw audio leave the process to Claude or any outside service. Redaction is fail-closed (spec §4, §7.2).
- `BRAIN_MODE=poc|ship` selects the adapter; both modes pass the same test suite (spec §7.2).
- Ship mode has **no Anthropic dependency**; it targets Sundaram's own LLM through an OpenAI-compatible endpoint via LiteLLM (spec §10).
- PoC runs on **synthetic** customers and circulars only (spec §7.2).
- Languages everywhere: Tamil (`ta`), Telugu (`te`), Hindi (`hi`), English (`en`) (spec §10).
- Freefall/Venus is MIT: every file copied from Venus is listed in `docs/ATTRIBUTION.md` with its origin path (spec §5).
- Secrets only via env; `.env` is never committed. SF Intelligence's existing `.env` is **not** copied (spec §7.7).
- Design: one accent colour (Sundaram blue), system/Noto type stack, status = colour + symbol, Indian number format (spec §7.8).
- No Venus-isms in product code: no Touch ID, no Mac-only paths, no persona name, no "Pranav" string (spec §4).

## Review Focus

Inputs the spec implies but no task's tests would otherwise exercise; each is pinned to a test in the owning task.

1. **Aadhaar or phone spoken as words** ("tommidi aidu aaru…", "nine five six…") in a transcript chunk must still be redacted before leaving the process → Task 6 `test_spoken_digits_are_redacted`.
2. **Brain echoes a token that was never issued** (`<PERSON_9>` when only `<PERSON_1>` exists): re-hydration must leave the token visible, not crash or substitute the wrong person → Task 6 `test_unknown_token_left_visible`.
3. **`BRAIN_MODE=ship` with no endpoint configured** must refuse to start rather than silently fall back to Claude → Task 5 `test_ship_mode_without_endpoint_refuses_startup`.
4. **Policy stores down** (Postgres/Qdrant unreachable): `/health/ready` must report not ready and `evaluate` must return the labelled fallback rules, never an unlabelled empty "no policies against" → Task 4 `test_evaluate_falls_back_when_stores_down`, Task 11 `test_ready_false_when_qdrant_down`.
5. **On-prem endpoint returns non-JSON or a truncated reply**: `OnPremBrain.extract` returns an `ExtractResult` with `error` set and zero fields, never an exception to the API layer → Task 8 `test_non_json_reply_yields_error_result`.

---

## File structure

```
SF_Decision_Command/
  .gitignore                      NEW  (Task 1)
  CLAUDE.md                       NEW  (Task 12)
  docs/ATTRIBUTION.md             NEW  (Task 1, appended by 2, 6)
  docs/superpowers/specs/…        spec (Task 1)
  docs/superpowers/plans/…        this plan (Task 1)
  docs/xray/                      NEW  X-ray + recovered specs of both repos (Task 2)
  tools/company/                  NEW  copied from Venus src/venus/company/ (Task 2)
  policy_brain/                   NEW  = Sf-Intelligence/sf-intelligence moved (Task 3)
    app/routes.py                 was app/main.py minus app creation; exports `router`, `init_state`, `close_state`
    core/…  ingestion/…  config/…  schema.sql  litellm_config.yaml
  api/server.py                   MOD  mount policy router, shared lifespan (Task 3), brain status (Task 5)
  config/settings.py              MOD  brain_mode, onprem_base_url, onprem_model, policy_inprocess (Tasks 4, 5)
  engine/policy_bridge.py         MOD  in-process call path (Task 4)
  brain/brain.py                  NEW  Protocol + result types (Task 5)
  brain/fake_brain.py             NEW  recorded-response brain for tests (Task 5)
  brain/select.py                 NEW  `get_brain()` by BRAIN_MODE (Task 5)
  brain/claude_brain.py           NEW  (Task 7)
  brain/onprem_brain.py           NEW  (Task 8)
  copilot/__init__.py             NEW
  copilot/redaction.py            NEW  tokenise / rehydrate / fail-closed (Task 6)
  copilot/_detect.py              NEW  copied+trimmed from Venus redact/detect.py (Task 6)
  scripts/brain_benchmark.py      NEW  (Task 9)
  tests/fixtures/brain_bench/{ta,te,hi,en}.jsonl  NEW (Task 9)
  frontend/tokens.json            NEW  (Task 10)
  frontend/tailwind.config.js     MOD  consume tokens (Task 10)
  frontend/src/index.css          MOD  font stack, hairlines (Task 10)
  docker-compose.yml              NEW  (Task 11)
  Dockerfile                      NEW  (Task 11)
  tests/policy_brain/             moved SF Intelligence tests (Task 3)
  tests/test_policy_inprocess.py  (Task 4)
  tests/test_brain_select.py      (Task 5)
  tests/test_redaction.py         (Task 6)
  tests/test_claude_brain.py      (Task 7)
  tests/test_onprem_brain.py      (Task 8)
  tests/test_benchmark.py         (Task 9)
  tests/test_tokens.py            (Task 10)
  tests/test_compose_health.py    (Task 11)
```

---

### Task 1: Repository baseline

**Files:**
- Create: `.gitignore`, `docs/ATTRIBUTION.md`, `docs/superpowers/specs/2026-12-23-sf-decision-command-copilot-design.md`, `docs/superpowers/plans/2026-12-23-plan-1-foundation-merge.md`
- Test: `tests/test_repo_hygiene.py`

**Interfaces:**
- Produces: a git repo at `~/Documents/SF_Decision_Command` on branch `main`; every later task commits here.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_repo_hygiene.py
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]

def test_no_env_file_tracked():
    tracked = (ROOT / ".gitignore").read_text()
    assert ".env" in tracked.splitlines()
    assert not (ROOT / "policy_brain" / ".env").exists()

def test_attribution_exists():
    text = (ROOT / "docs" / "ATTRIBUTION.md").read_text()
    assert "Freefall" in text and "MIT" in text
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd ~/Documents/SF_Decision_Command && python -m pytest tests/test_repo_hygiene.py -v`
Expected: FAIL (`.gitignore` missing)

- [ ] **Step 3: Initialise the repo and files**

`git init -b main`. `.gitignore` lines: `.env`, `.venv/`, `__pycache__/`, `*.pyc`, `.pytest_cache/`, `frontend/node_modules/`, `frontend/dist/`, `dist/`, `build/`, `models/*.gguf`, `data/`, `*.sqlite`. `docs/ATTRIBUTION.md` starts with a table `| File in this repo | Origin | Licence |` and one row: `tools/company/* | github.com/walidboulanouar/freefall (via Venus fork) src/venus/company/ | MIT`. Copy the spec and this plan into `docs/superpowers/`.

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_repo_hygiene.py -v` → PASS

- [ ] **Step 5: Commit**

```bash
git add -A && git commit -m "repo baseline: gitignore, attribution, spec and plan"
```

---

### Task 2: X-ray both source repos with Venus's company tooling

**Files:**
- Create: `tools/company/` (copy of `~/Documents/Free Fall/venus/src/venus/company/*.py`, excluding `binary.py` and `hq/`), `tools/company/__init__.py`, `docs/xray/decision_command.md`, `docs/xray/sf_intelligence.md`, `docs/xray/rules_decision_command.md`, `docs/xray/rules_sf_intelligence.md`
- Test: `tests/test_xray_outputs.py`

**Interfaces:**
- Consumes: Venus `company/xray.py` (module map, entry points, complexity), `company/specs.py` (`recover_spec`, `extract_rules`).
- Produces: `docs/xray/*.md` that Tasks 3–4 read before moving code; `tools/company` importable as `tools.company`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_xray_outputs.py
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]

def test_company_tools_import():
    import tools.company.xray, tools.company.specs, tools.company.review, tools.company.testfactory  # noqa

def test_xray_docs_exist_and_cite_files():
    for name in ["decision_command", "sf_intelligence"]:
        text = (ROOT / "docs" / "xray" / f"{name}.md").read_text()
        assert "entry point" in text.lower()
        rules = (ROOT / "docs" / "xray" / f"rules_{name}.md").read_text()
        assert ".py:" in rules  # every rule cites file:line
```

- [ ] **Step 2: Run test to verify it fails** → ImportError on `tools.company`

- [ ] **Step 3: Copy the tooling and strip Venus-only imports**

Copy the listed files. Remove imports of `venus.*` modules; where a function needs Venus's `Policy`/Touch ID (merge gating in `parallel.py`, approval in `review.py`), replace with a plain `approve: Callable[[str], bool]` parameter defaulting to `lambda msg: True`. Append each copied file to `docs/ATTRIBUTION.md`.

- [ ] **Step 4: Run the X-ray and spec recovery on both repos**

Run from repo root, writing to `docs/xray/`:
`python -m tools.company.xray . --out docs/xray/decision_command.md` and the same for `~/Documents/Sf-Intelligence/sf-intelligence` → `docs/xray/sf_intelligence.md`; `python -m tools.company.specs rules <path> --out docs/xray/rules_<name>.md` for both. (If the modules lack a CLI, add a 15-line `__main__` to each that calls the existing functions and writes markdown.)

- [ ] **Step 5: Run test to verify it passes** → PASS

- [ ] **Step 6: Commit**

```bash
git add tools docs/xray docs/ATTRIBUTION.md tests/test_xray_outputs.py
git commit -m "add company tooling from Venus (MIT) and x-ray both source repos"
```

---

### Task 3: Move SF Intelligence in as `policy_brain/`

**Files:**
- Create: `policy_brain/` (move of `~/Documents/Sf-Intelligence/sf-intelligence/` contents), `policy_brain/app/routes.py`
- Modify: `api/server.py` (lifespan + `include_router`), `requirements.txt` (add `asyncpg`, `qdrant-client`, `redis`, `pgvector` lines from SF Intelligence's requirements)
- Move: SF Intelligence `tests/*.py` → `tests/policy_brain/`
- Test: `tests/policy_brain/test_mounted.py`

**Interfaces:**
- Produces: `policy_brain.app.routes.router: APIRouter` with all former routes under prefix `/policy`; `async def init_state(app) -> None` and `async def close_state(app) -> None` that set/close `app.state.pg_pool`, `app.state.redis`, `app.state.qdrant`; `policy_brain.core.policy_bridge.evaluate_policy(pg, qdrant, *, domain, applicant_summary, attributes, tier) -> dict` unchanged.

- [ ] **Step 1: Write the failing test**

```python
# tests/policy_brain/test_mounted.py
from fastapi.testclient import TestClient
from api.server import app

def test_policy_routes_mounted_under_prefix():
    paths = {r.path for r in app.routes}
    assert "/policy/health/live" in paths
    assert "/policy/policy/evaluate" in paths or "/policy/evaluate" in paths  # see Step 3 for the final shape
    assert "/api/v1/health" in paths  # Decision Command routes still present
```

- [ ] **Step 2: Run test to verify it fails** → ImportError / assertion

- [ ] **Step 3: Move the package and split app creation from routes**

`git mv`-equivalent copy of the SF Intelligence tree to `policy_brain/` (not `.env`, not `__pycache__`, not `data/`). Rewrite imports `from core.` → `from policy_brain.core.`, `from app.` → `from policy_brain.app.`, `from ingestion.` → `from policy_brain.ingestion.`. In `policy_brain/app/routes.py`: everything from the old `main.py` except `app = FastAPI(...)` and the lifespan; routes go on `router = APIRouter(prefix="/policy")`. Final evaluate path is `/policy/evaluate` (drop the doubled segment). Lifespan body becomes `init_state(app)` / `close_state(app)`. In `api/server.py`'s existing `lifespan`, call `await init_state(app)` first and `await close_state(app)` last, guarded by `settings.policy_inprocess` (Task 4 adds the setting; for now read `os.getenv("POLICY_INPROCESS", "1") == "1"`). `app.include_router(router)`.

- [ ] **Step 4: Move and fix SF Intelligence's tests**

Move `test_redteam_exploits.py` and `test_policy_bridge.py` to `tests/policy_brain/`; fix imports. Their existing fixtures that spin a `TestClient(app)` now import `api.server.app`.

- [ ] **Step 5: Run the whole suite**

Run: `python -m pytest -q` → all PASS (policy tests may need `POSTGRES_URL`/`REDIS_URL`/`QDRANT_URL` from the compose stack in Task 11; until then mark those with `@pytest.mark.needs_stores` and run `-m "not needs_stores"`).

- [ ] **Step 6: Commit**

```bash
git add -A && git commit -m "move SF Intelligence in-process as policy_brain, mounted under /policy"
```

---

### Task 4: In-process policy bridge

**Files:**
- Modify: `engine/policy_bridge.py`, `config/settings.py`
- Test: `tests/test_policy_inprocess.py`

**Interfaces:**
- Consumes: `policy_brain.core.policy_bridge.evaluate_policy(...)`, `policy_brain.core.policy_bridge.fallback_rules(domain) -> tuple[list[dict], list[dict]]`.
- Produces: `PolicyBridge.__init__(self, transport=None, *, inprocess: bool | None = None)`; when in-process, `_call(...)` invokes `evaluate_policy` directly with `app.state` pools and returns the same dict shape the HTTP path returned; `settings.policy_inprocess: bool` (env `POLICY_INPROCESS`, default `True`).

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_policy_inprocess.py
import pytest
from engine.policy_bridge import PolicyBridge

async def test_inprocess_call_uses_evaluate_policy(monkeypatch):
    seen = {}
    async def fake_eval(pg, qdrant, *, domain, applicant_summary, attributes, tier):
        seen.update(domain=domain, tier=tier); return {"policies_for": [], "policies_against": [], "confidence": 0.9}
    monkeypatch.setattr("engine.policy_bridge.evaluate_policy", fake_eval)
    b = PolicyBridge(inprocess=True)
    out = await b.evaluate(domain="home_loan", summary="x", attrs={"ltv": 0.8}, role="BM", branch="TPT")
    assert seen["domain"] == "home_loan" and "policies_against" in out

async def test_evaluate_falls_back_when_stores_down(monkeypatch):
    async def boom(*a, **k): raise ConnectionError("qdrant down")
    monkeypatch.setattr("engine.policy_bridge.evaluate_policy", boom)
    b = PolicyBridge(inprocess=True)
    out = await b.evaluate(domain="lap", summary="x", attrs={}, role="RM", branch="TPT")
    assert out["source"] == "fallback_rules" and out["policies_against"]
    assert all("not Sundaram policy" in p.get("label", "").lower() or p.get("synthetic") for p in out["policies_against"])
```

- [ ] **Step 2: Run tests to verify they fail** → `evaluate_policy` not imported / `inprocess` unexpected kwarg

- [ ] **Step 3: Implement**

In `config/settings.py` add `policy_inprocess: bool` from env. In `engine/policy_bridge.py` import `evaluate_policy, fallback_rules` from `policy_brain.core.policy_bridge`; add a public `async def evaluate(self, *, domain, summary, attrs, role, branch) -> dict` wrapper around the existing dual-domain logic if one does not exist under that name; in `_call`, branch on `self.inprocess`: call `evaluate_policy` with pools from `api.server.app.state` (import lazily to avoid cycles), map `role`→`tier` with the existing `effective_tier` from `policy_brain`; on any exception return `{"source": "fallback_rules", "policies_for": f, "policies_against": a, "confidence": 0.0}` where `f, a = fallback_rules(domain)` and each rule carries `"synthetic": True`. HTTP path unchanged when `inprocess=False`.

- [ ] **Step 4: Run tests** → PASS; then `python -m pytest -q -m "not needs_stores"` → all PASS

- [ ] **Step 5: Commit** — `git commit -am "policy bridge: in-process evaluate with labelled fallback"`

---

### Task 5: `Brain` interface, fake brain, mode selection

**Files:**
- Create: `brain/brain.py`, `brain/fake_brain.py`, `brain/select.py`
- Modify: `config/settings.py`, `api/server.py` (`/api/v1/brain/status`)
- Test: `tests/test_brain_select.py`

**Interfaces:**
- Produces (used by Tasks 6–9 and Plans 2–3):

```python
# brain/brain.py
from dataclasses import dataclass, field
from typing import Literal, Protocol
Language = Literal["ta", "te", "hi", "en"]

@dataclass
class FieldValue:
    key: str; value: str | float | None; confidence: float; source_span: str | None = None

@dataclass
class ExtractResult:
    fields: list[FieldValue] = field(default_factory=list); error: str | None = None

@dataclass
class GroundedAnswer:
    text: str; citations: list[str]  # circular numbers

class Brain(Protocol):
    name: str
    async def extract(self, transcript_chunk: str, schema: dict, language: Language) -> ExtractResult: ...
    async def next_question(self, case_state: dict, missing: list[str], language: Language) -> str: ...
    async def explain(self, committed_case: dict, audience: Literal["customer", "officer"], language: Language) -> str: ...
    async def answer_policy(self, question: str, hits: list[dict], language: Language) -> GroundedAnswer: ...
```

- `brain/select.py`: `def get_brain() -> Brain` reading `settings.brain_mode: Literal["poc","ship","fake"]`; raises `RuntimeError("BRAIN_MODE=ship requires ONPREM_BASE_URL and ONPREM_MODEL")` when ship mode lacks `settings.onprem_base_url` or `settings.onprem_model`.
- `brain/fake_brain.py`: `FakeBrain(recordings: dict[str, object])` returns canned results keyed by method name; `name = "fake"`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_brain_select.py
import pytest
from brain.select import get_brain

def test_fake_mode(monkeypatch):
    monkeypatch.setenv("BRAIN_MODE", "fake")
    assert get_brain().name == "fake"

def test_ship_mode_without_endpoint_refuses_startup(monkeypatch):
    monkeypatch.setenv("BRAIN_MODE", "ship"); monkeypatch.delenv("ONPREM_BASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="ONPREM_BASE_URL"):
        get_brain()

def test_status_endpoint_reports_mode(monkeypatch):
    monkeypatch.setenv("BRAIN_MODE", "fake")
    from fastapi.testclient import TestClient
    from api.server import app
    assert TestClient(app).get("/api/v1/brain/status").json()["mode"] == "fake"
```

- [ ] **Step 2: Run to verify failure** → ModuleNotFoundError `brain.select`

- [ ] **Step 3: Implement** the three files and settings fields (`brain_mode`, `onprem_base_url`, `onprem_model`, `anthropic_api_key`, `anthropic_monthly_cap_usd: float = 20.0`), all read from env at call time (so tests can monkeypatch). `get_brain()` imports adapters lazily; `poc` → `ClaudeBrain` (Task 7), `ship` → `OnPremBrain` (Task 8); until those exist, importing them raises and the tests for those modes live in their tasks. Add `GET /api/v1/brain/status` → `{"mode": ..., "name": ...}`.

- [ ] **Step 4: Run tests** → PASS  
- [ ] **Step 5: Commit** — `git commit -am "brain: Protocol, fake adapter, BRAIN_MODE selection"`

---

### Task 6: Redaction gateway (tokenise / re-hydrate, fail-closed)

**Files:**
- Create: `copilot/__init__.py`, `copilot/_detect.py` (copy of Venus `redact/detect.py` trimmed to: `normalize`, `luhn_ok`, `verhoeff_ok`, `spoken_to_digits`, `rule_findings`, `address_findings`, `people_findings`, `Finding`), `copilot/redaction.py`
- Modify: `docs/ATTRIBUTION.md`
- Test: `tests/test_redaction.py`

**Interfaces:**
- Produces:

```python
# copilot/redaction.py
@dataclass
class Redacted:
    text: str                      # with tokens like <PERSON_1>, <ID_1>, <ADDR_1>
    mapping: dict[str, str]        # token -> original
    findings: int

class RedactionError(RuntimeError): ...

def redact(text: str, *, known_people: list[str] = ()) -> Redacted
    # raises RedactionError when an identifier-like pattern remains after masking (fail-closed)
def rehydrate(text: str, mapping: dict[str, str]) -> str   # unknown tokens are left as-is
```

Token classes and what they cover (spec §7.2): `PERSON` (known names + NER), `ID` (phone, Aadhaar via Verhoeff, PAN regex `[A-Z]{5}[0-9]{4}[A-Z]`, bank/UPI, card via Luhn, spoken-digit sequences ≥10), `ADDR`. Amounts, ratios, dates, tenures, asset names pass through untouched.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_redaction.py
import pytest
from copilot.redaction import redact, rehydrate, RedactionError

def test_name_phone_pan_tokenised_amount_kept():
    r = redact("Ramesh Naidu, phone 9876543210, PAN ABCDE1234F, wants 14,00,000 for a 2019 tipper", known_people=["Ramesh Naidu"])
    assert "Ramesh" not in r.text and "9876543210" not in r.text and "ABCDE1234F" not in r.text
    assert "14,00,000" in r.text and "2019 tipper" in r.text
    assert set(r.mapping.values()) == {"Ramesh Naidu", "9876543210", "ABCDE1234F"}

def test_spoken_digits_are_redacted():
    r = redact("number is nine eight seven six five four three two one zero")
    assert "nine eight seven" not in r.text and any(k.startswith("<ID_") for k in r.mapping)

def test_aadhaar_verhoeff_redacted_random_12_digits_kept_if_invalid():
    # 2234 5678 9012 is not Verhoeff-valid; 4997 2347 2011 is a documented valid test number
    assert "2234 5678 9012" in redact("ref 2234 5678 9012").text
    assert "4997" not in redact("aadhaar 4997 2347 2011").text

def test_unknown_token_left_visible():
    assert rehydrate("Hello <PERSON_9>", {"<PERSON_1>": "Ramesh"}) == "Hello <PERSON_9>"

def test_roundtrip():
    r = redact("Ramesh Naidu asked for 5,00,000", known_people=["Ramesh Naidu"])
    assert rehydrate(r.text, r.mapping) == "Ramesh Naidu asked for 5,00,000"

def test_fail_closed_on_residual_identifier(monkeypatch):
    import copilot.redaction as m
    monkeypatch.setattr(m, "_mask_findings", lambda text, findings: (text, {}))  # simulate a masking bug
    with pytest.raises(RedactionError):
        redact("call 9876543210")
```

- [ ] **Step 2: Run to verify failure** → ModuleNotFoundError

- [ ] **Step 3: Implement** `redact` as: `normalize` → collect findings (`rule_findings` + `address_findings` + `people_findings(known_people)` + spoken digits via `spoken_to_digits`) → `_mask_findings(text, findings)` assigning numbered tokens per class in order of first appearance → **post-check**: run `rule_findings` again on the masked text; if any finding remains, raise `RedactionError`. `rehydrate` is a single regex pass over `<[A-Z]+_\d+>` replacing only keys present in `mapping`. Record `copilot/_detect.py` in `docs/ATTRIBUTION.md`.

- [ ] **Step 4: Run tests** → PASS. Then `python -m tools.company.testfactory mutate copilot/redaction.py` (mutation run; record the score in the commit message, target ≥ 80%).

- [ ] **Step 5: Commit** — `git add copilot tests/test_redaction.py docs/ATTRIBUTION.md && git commit -m "copilot: fail-closed redaction gateway (mutation score N%)"`

---

### Task 7: `ClaudeBrain` (PoC adapter)

**Files:**
- Create: `brain/claude_brain.py`, `brain/prompts/{extract,next_question,explain,answer_policy}.md`
- Modify: `requirements.txt` (`anthropic>=0.40`)
- Test: `tests/test_claude_brain.py`

**Interfaces:**
- Consumes: `copilot.redaction.redact/rehydrate`, `brain.brain.*` types.
- Produces: `ClaudeBrain(client: anthropic.AsyncAnthropic | None = None, *, model_fast: str = "claude-haiku-5-5", model_standard: str = "claude-sonnet-5-6", monthly_cap_usd: float)`; `name = "claude"`; every method: redact → call → rehydrate; `extract` and `next_question` use `model_fast`, `explain` and `answer_policy` use `model_standard`; a running cost counter in Redis key `brain:claude:spend_usd:YYYY-MM` refuses calls above the cap with `ExtractResult(error="monthly cap reached")`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_claude_brain.py
import json, pytest
from brain.claude_brain import ClaudeBrain

class _Resp:  # minimal shape of anthropic Message
    def __init__(self, text): self.content = [type("B", (), {"text": text})()]; self.usage = type("U", (), {"input_tokens": 10, "output_tokens": 10})()

class _Client:
    def __init__(self): self.sent = []
    class messages:
        pass
    async def create(self, **kw):
        self.sent.append(kw)
        return _Resp(json.dumps({"fields": [{"key": "applicant_name", "value": "<PERSON_1>", "confidence": 0.9}, {"key": "loan_amount", "value": 1400000, "confidence": 0.95}]}))

async def test_no_raw_pii_leaves_process_and_rehydrates():
    c = _Client(); c.messages = type("M", (), {"create": c.create})()
    b = ClaudeBrain(client=c, monthly_cap_usd=100)
    out = await b.extract("Ramesh Naidu phone 9876543210 wants 14 lakh", {"fields": ["applicant_name", "loan_amount"]}, "te")
    body = json.dumps(c.sent[0], default=str)
    assert "Ramesh" not in body and "9876543210" not in body
    assert {f.key: f.value for f in out.fields}["applicant_name"] == "Ramesh Naidu"

async def test_cap_reached_returns_error(monkeypatch):
    b = ClaudeBrain(client=_Client(), monthly_cap_usd=0.0)
    out = await b.extract("anything", {"fields": []}, "en")
    assert out.error and "cap" in out.error
```

- [ ] **Step 2: Run to verify failure** → ModuleNotFoundError

- [ ] **Step 3: Implement** with prompts loaded from `brain/prompts/*.md` (system prompt states: return strict JSON per the given schema; the text contains placeholder tokens that must be copied verbatim, never guessed). Parse JSON; invalid JSON → `ExtractResult(error="invalid json")`. Cost estimate = tokens × published per-token price constants in the module (keep as named constants). Redis optional: if `settings.redis_url` unset, keep the counter in-process.

- [ ] **Step 4: Run tests** → PASS; also `BRAIN_MODE=poc python -m pytest tests/test_brain_select.py -q` with `ANTHROPIC_API_KEY=dummy` set → PASS

- [ ] **Step 5: Commit** — `git commit -am "brain: ClaudeBrain behind redaction gateway with monthly cap"`

---

### Task 8: `OnPremBrain` (ship adapter)

**Files:**
- Create: `brain/onprem_brain.py`
- Test: `tests/test_onprem_brain.py`

**Interfaces:**
- Consumes: `brain/field_note.py` extractor (existing Gemma path) via its current public function (import whatever `api/server.py` calls for `/api/v1/brain/extract`; keep that name), `copilot.redaction`, the same `brain/prompts/*.md` as Task 7.
- Produces: `OnPremBrain(base_url: str, model: str, *, transport: httpx.AsyncBaseTransport | None = None, gemma_first: bool = True)`; `name = "onprem"`; speaks OpenAI `POST {base_url}/chat/completions`; `extract` tries the Gemma path first and fills only missing fields from the endpoint. Redaction is still applied (the endpoint is on the company network, but tokenising costs nothing and keeps one code path).

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_onprem_brain.py
import httpx, json
from brain.onprem_brain import OnPremBrain

def _transport(body: str, status=200):
    return httpx.MockTransport(lambda req: httpx.Response(status, text=body))

async def test_openai_shape_and_fields():
    body = json.dumps({"choices": [{"message": {"content": json.dumps({"fields": [{"key": "loan_amount", "value": 1400000, "confidence": 0.9}]})}}]})
    b = OnPremBrain("http://llm.local/v1", "sf-standard", transport=_transport(body), gemma_first=False)
    out = await b.extract("wants 14 lakh", {"fields": ["loan_amount"]}, "ta")
    assert out.fields[0].value == 1400000 and out.error is None

async def test_non_json_reply_yields_error_result():
    b = OnPremBrain("http://llm.local/v1", "sf-standard", transport=_transport("<html>502</html>", 502), gemma_first=False)
    out = await b.extract("x", {"fields": []}, "hi")
    assert out.fields == [] and out.error

async def test_same_contract_as_fake_brain():
    from brain.brain import Brain
    assert isinstance(OnPremBrain("http://x/v1", "m", gemma_first=False), Brain)  # Protocol runtime check via typing.runtime_checkable
```

- [ ] **Step 2: Run to verify failure** → ModuleNotFoundError (also add `@runtime_checkable` to `Brain` in `brain/brain.py`)

- [ ] **Step 3: Implement**; timeouts 30 s; any `httpx.HTTPError`, non-2xx, or JSON error → `ExtractResult(error=f"onprem: {reason}")` / for text methods return `""` with the error logged.

- [ ] **Step 4: Run tests** → PASS; then `BRAIN_MODE=ship ONPREM_BASE_URL=http://x/v1 ONPREM_MODEL=m python -m pytest tests/test_brain_select.py -q` → PASS

- [ ] **Step 5: Commit** — `git commit -am "brain: OnPremBrain for OpenAI-compatible local endpoints, Gemma-first extract"`

---

### Task 9: Per-language brain benchmark

**Files:**
- Create: `scripts/brain_benchmark.py`, `tests/fixtures/brain_bench/{ta,te,hi,en}.jsonl` (12 synthetic cases each: `{"transcript": ..., "schema": {...}, "expected": {"loan_amount": ..., "asset_type": ..., "ltv": ...}, "mitc": {...}, "expected_explain_keywords": [...]}`)
- Test: `tests/test_benchmark.py`

**Interfaces:**
- Consumes: `brain.select.get_brain()`.
- Produces: `python scripts/brain_benchmark.py --mode fake|poc|ship --out docs/benchmarks/<date>-<mode>.md` printing a table `language | extract_field_accuracy | explain_keyword_recall | p50_latency_ms`; `def score(results: list[dict]) -> dict[str, dict[str, float]]` importable.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_benchmark.py
from scripts.brain_benchmark import score, load_cases

def test_fixtures_cover_four_languages():
    assert {c["language"] for c in load_cases()} == {"ta", "te", "hi", "en"}
    assert all(len([c for c in load_cases() if c["language"] == l]) >= 12 for l in ["ta", "te", "hi", "en"])

def test_score_perfect_is_one():
    cases = load_cases()[:2]
    results = [{"language": c["language"], "predicted": c["expected"], "expected": c["expected"], "explain": " ".join(c["expected_explain_keywords"]), "keywords": c["expected_explain_keywords"], "latency_ms": 10} for c in cases]
    s = score(results)
    assert all(v["extract_field_accuracy"] == 1.0 and v["explain_keyword_recall"] == 1.0 for v in s.values())
```

- [ ] **Step 2: Run to verify failure** → ModuleNotFoundError
- [ ] **Step 3: Write fixtures** (synthetic names/places only; amounts in Indian format; transcripts code-mixed where natural, e.g. Telugu with English "tipper", "EMI") **and the script**. Field accuracy = exact match after numeric normalisation; keyword recall = fraction of expected keywords present in the explanation.
- [ ] **Step 4: Run** `python -m pytest tests/test_benchmark.py -q` → PASS; `python scripts/brain_benchmark.py --mode fake --out docs/benchmarks/smoke-fake.md` → file written.
- [ ] **Step 5: Commit** — `git add scripts tests/fixtures tests/test_benchmark.py docs/benchmarks && git commit -m "brain benchmark: per-language extract/explain scoring"`

---

### Task 10: Design tokens (Apple-style minimal)

**Files:**
- Create: `frontend/tokens.json`
- Modify: `frontend/tailwind.config.js`, `frontend/src/index.css`
- Test: `tests/test_tokens.py`

**Interfaces:**
- Produces: `frontend/tokens.json` consumed by Tailwind now and by the PWA in Plan 2. Shape:

```json
{
  "color": {"accent": "#0B4F9C", "surface": "#FFFFFF", "surface2": "#F5F5F7", "text": "#1D1D1F", "text2": "#6E6E73", "hairline": "#D2D2D7",
            "status": {"ok": "#1E8E3E", "warn": "#B26A00", "block": "#C62828", "pending": "#8E8E93"}},
  "font": {"stack": "-apple-system, 'SF Pro Text', Inter, 'Noto Sans Tamil', 'Noto Sans Telugu', 'Noto Sans Devanagari', sans-serif",
           "size": {"body": "17px", "label": "15px", "title": "28px"}, "lineHeight": 1.45},
  "radius": {"sheet": "16px", "control": "10px"},
  "motion": {"fast": "150ms", "base": "220ms", "easing": "cubic-bezier(0.2, 0, 0, 1)"},
  "status_symbol": {"ok": "●", "warn": "▲", "block": "▲", "pending": "○"}
}
```

- [ ] **Step 1: Write the failing test**

```python
# tests/test_tokens.py
import json, re
from pathlib import Path
T = json.loads((Path(__file__).resolve().parents[1] / "frontend" / "tokens.json").read_text())

def test_single_accent_and_status_symbols():
    assert re.fullmatch(r"#[0-9A-F]{6}", T["color"]["accent"])
    assert set(T["status_symbol"]) == {"ok", "warn", "block", "pending"}

def test_indic_fonts_in_stack():
    for s in ["Noto Sans Tamil", "Noto Sans Telugu", "Noto Sans Devanagari"]:
        assert s in T["font"]["stack"]
```

- [ ] **Step 2: Run to verify failure** → FileNotFoundError
- [ ] **Step 3: Implement**: write `tokens.json`; in `tailwind.config.js` `const t = require('./tokens.json')` and map `theme.extend.colors`, `fontFamily.sans`, `borderRadius`, `transitionDuration`; in `index.css` set `body { font-family: theme(fontFamily.sans); color: ...; background: ... }`, remove any gradient or box-shadow utilities currently used by `App.jsx`/`Portal.jsx` beyond one `shadow-sm` on sheets. Self-host Noto fonts via `@fontsource/noto-sans-tamil`, `-telugu`, `-devanagari` (add to `package.json`).
- [ ] **Step 4: Run** `python -m pytest tests/test_tokens.py -q` → PASS; `cd frontend && npm ci && npm run build` → builds.
- [ ] **Step 5: Commit** — `git add frontend/tokens.json frontend/tailwind.config.js frontend/src/index.css frontend/package.json frontend/package-lock.json tests/test_tokens.py && git commit -m "design tokens: Apple-style minimal, Indic font stack"`

---

### Task 11: One-command deploy and readiness

**Files:**
- Create: `docker-compose.yml`, `Dockerfile`, `.env.example`
- Modify: `api/server.py` (`/api/v1/health/ready`)
- Test: `tests/test_compose_health.py`

**Interfaces:**
- Produces: services `api` (this repo, `uvicorn api.server:app --port 8500`), `worker` (`python -m policy_brain.ingestion.worker`), `postgres` (`pgvector/pgvector:pg16`), `qdrant`, `redis`, and under compose profile `ship`: `litellm` (mounting `policy_brain/litellm_config.yaml`). `GET /api/v1/health/ready` → `{"ready": bool, "stores": {"postgres": bool, "qdrant": bool, "redis": bool}, "brain": {"mode": str, "ok": bool}}`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_compose_health.py
import yaml
from pathlib import Path
from fastapi.testclient import TestClient

def test_compose_has_required_services():
    c = yaml.safe_load((Path(__file__).resolve().parents[1] / "docker-compose.yml").read_text())
    assert {"api", "worker", "postgres", "qdrant", "redis", "litellm"} <= set(c["services"])
    assert "ship" in c["services"]["litellm"].get("profiles", [])

def test_ready_false_when_qdrant_down(monkeypatch):
    monkeypatch.setenv("BRAIN_MODE", "fake"); monkeypatch.setenv("QDRANT_URL", "http://127.0.0.1:1")
    from api.server import app
    r = TestClient(app).get("/api/v1/health/ready").json()
    assert r["ready"] is False and r["stores"]["qdrant"] is False
```

- [ ] **Step 2: Run to verify failure** → FileNotFoundError / 404
- [ ] **Step 3: Implement** compose + Dockerfile (python:3.11-slim, installs `requirements.txt`, copies repo, builds frontend in a node stage and copies `frontend/dist`). `.env.example` lists `BRAIN_MODE`, `ANTHROPIC_API_KEY`, `ONPREM_BASE_URL`, `ONPREM_MODEL`, `POSTGRES_URL`, `REDIS_URL`, `QDRANT_URL`, `POLICY_INPROCESS`. Readiness probes each store with a 1 s timeout and calls `get_brain()` inside try/except.
- [ ] **Step 4: Run** tests → PASS; `docker compose up -d && curl -s localhost:8500/api/v1/health/ready` → `"ready": true`; `python -m pytest -q` (now with stores, including `needs_stores`) → all PASS.
- [ ] **Step 5: Commit** — `git add docker-compose.yml Dockerfile .env.example api/server.py tests/test_compose_health.py && git commit -m "deploy: compose stack with ship profile, readiness covers stores and brain"`

---

### Task 12: Repo guide and evidence review

**Files:**
- Create: `CLAUDE.md`
- Test: `python -m tools.company.review` on the branch (no new test file)

**Interfaces:**
- Produces: `CLAUDE.md` describing: run commands, `BRAIN_MODE`, where the spec and plans live, the state-machine invariant, the redaction rule, the attribution rule, and "no Venus-isms" list from Global Constraints.

- [ ] **Step 1: Write `CLAUDE.md`** (≤ 80 lines; each rule one line; link spec and plans).
- [ ] **Step 2: Run the evidence-based review**

Run: `python -m tools.company.review --scope "Tasks 1-11 of docs/superpowers/plans/2026-12-23-plan-1-foundation-merge.md" --out docs/reviews/2026-12-23-plan1.md`
Expected: a review whose every claim cites `file:line`, written by a reviewer agent different from the author agent; zero "blocking" findings. Fix any blocking finding, re-run.

- [ ] **Step 3: Full suite** `python -m pytest -q` → all PASS, both `BRAIN_MODE=fake` and `BRAIN_MODE=ship ONPREM_BASE_URL=http://litellm:4000/v1 ONPREM_MODEL=sf-standard` (with compose up).
- [ ] **Step 4: Commit** — `git add CLAUDE.md docs/reviews && git commit -m "repo guide and plan-1 evidence review"` and tag `git tag plan1-done`.

---

## Plans 2 and 3 (outline; written after Plan 1 ships)

**Plan 2: Field Copilot** — `copilot/session.py` (consent capture → ledger), `copilot/listen.py` (server STT stream → `Brain.extract` → field provenance), `copilot/gate.py` (conversation gate), `copilot/eligibility.py` (re-evaluate on change), `copilot/approvals.py` (role ladder), field PWA under `frontend/field/` using `tokens.json`, offline queue, `/api/v1/copilot/*` routes, consent-before-listen and transcript-deletion tests, DoD scenario once per language.

**Plan 3: Lifecycle coverage** — new catalog apps (CE, SME/WC, used-asset valuation, SHF EB ×2, `ASSET_FRAUD_GATE`), new `policy_brain` domains + synthetic circulars, `connectors/royal_sundaram.py` and `connectors/bureau.py` stubs, `Brain.explain(audience="customer")` MITC flow + TTS, snap-to-verify OCR intake, `DISBURSEMENT_RELEASE` gated on the fraud gate.
