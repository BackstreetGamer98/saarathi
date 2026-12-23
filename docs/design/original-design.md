# SF Decision Command + Copilot: Design

**Date:** 2026-12-23
**Owner:** Pranav (Sundaram Infotech, AI-Driven Development)
**Status:** Approved by Pranav 2026-12-23 (Approach A, with design language §7.8 and build method §7.9 added at his request)
**Source projects:** `~/Documents/SF_Decision_Command`, `~/Documents/Sf-Intelligence/sf-intelligence`, `~/Documents/Free Fall/venus` (Venus, forked from Freefall)

---

## 1. Intent and why

Sundaram Finance group runs the loan lifecycle (lead → KYC → appraisal → legal/technical → sanction → disbursement → servicing → collections) across many legacy applications. Three separate prototypes exist today:

| Project | What it is | Keep as |
|---|---|---|
| **SF Intelligence** | Policy brain: circulars indexed for hybrid retrieval, confidence gate, SME review queue, role tiers, read-only `/policy/evaluate` | A service inside the product, unchanged in role |
| **SF Decision Command** | Decision engine: 32-app catalog across 6 lifecycle clusters, case state machine with human-only commit, RL scorer with hard-cap masking, audit ledger, LOS write-back, portal drawer injected into legacy `*.sf.internal` portals, Oracle read-only connector | The product and the codebase everything merges into |
| **Venus** | Personal voice assistant for a Mac: plain-language policy engine, fail-closed redaction gateway, memory graph, conversation gate, approval ladder, listen-and-extract patterns | A source of components only; the app is not ported |

**Why one product:** one deploy, one audit ledger, one RBAC model, one brain interface. A bank's infra team will accept one server-side system; it will not accept three with three security models.

**Why now:** Sundaram's Credit Underwriting Modernization programme is the window to put an AI layer across the whole lifecycle; Pranav's aim is to be its key AI resource with a working PoC he can demo and a credible path to an on-prem ship.

**The two deployment modes are a first-class requirement:**
- **PoC mode:** Claude is the brain, reached only through the redaction gateway (no PII leaves).
- **Ship mode:** everything runs on the company's servers; the brain is an on-prem model served through the existing LiteLLM proxy. Same prompts, same tests, config switch only.

## 2. Goals

1. One codebase (`SF_Decision_Command`) that contains the policy brain, the decision engine and the new copilot.
2. **Field Copilot**: an officer talks to a customer in Telugu, Tamil, Hindi or English; the application form fills live with confidence colours; policy is evaluated live; the copilot suggests the next question.
3. Cover the group's real lending: CV, car, CE, tractor, SME/working capital, used-asset valuation, SHF prime housing and LAP, SHF Emerging Business (affordable housing + small business loans).
4. Asset-fraud hard gate before disbursement (invoice/chassis/engine/RC/insurance match, prior hypothecation closed).
5. Customer-facing explanation of sanction terms (MITC) in the customer's language, read aloud.
6. Everything auditable: transcript hashes, field provenance, policy citations, approvals, in the existing hash-chained ledger.
7. PoC demo-able on Pranav's Mac in weeks; ship-mode deploy documented and tested with the on-prem adapter.

## 3. Non-goals

- Porting Venus's Mac app, Swift host, orb overlay, wake word, Touch ID, guardian, wellbeing, creator studio, phone dial-in, GitHub learning or self-evolution.
- Replacing Sundaram's LOS/CRM/CPC systems. The product sits beside them (drawer, portal, field app) and writes back only via the existing staging/LOS hand-off paths.
- Training new ML models in this project. The RL core, Gemma extractor and reward model stay as they are; new catalog apps reuse them.
- A customer-facing self-service app. Users are Sundaram staff (RM, field officer, BM, RCM, ZCM, credit, CPC, legal, collections).
- Insurance underwriting. Royal Sundaram is a connector (policy issuance, claim status), not a decision domain.

## 4. Anti-goals (what would make this a failure even if it works)

- The AI commits a case. The state-machine invariant (`run_pipeline()` can never reach `COMMITTED`) must hold everywhere, including the field app.
- PII, documents or raw audio reach Claude or any outside service in either mode. The redaction gateway is fail-closed: if it cannot redact, it does not send.
- A field officer records a customer without spoken consent captured and logged.
- The on-prem adapter is a stub. Ship mode must pass the same test suite as PoC mode.
- A deviation is approved without the second role. Maker-checker is enforced in the engine, not the UI.
- Venus-isms leak in: a personal persona, Touch ID gates, Mac-only code paths, "Pranav" hard-coded anywhere.

## 5. Constraints

- **Languages:** Python 3.11+ backend (both source repos are Python), FastAPI (both use it). Frontend stays what Decision Command uses (`frontend/`, built to `frontend/dist`). Field app is a PWA served from the same FastAPI app so it works on branch phones without an app store.
- **Data stores:** Decision Command's existing stores plus SF Intelligence's Postgres + Qdrant + Redis. One `docker-compose.yml` brings up everything for PoC; ship mode uses the same images.
- **Brain:** one `Brain` interface, two adapters. PoC = Claude (Anthropic API key or Claude plan, in Keychain/env, never in repo). Ship = on-prem model through the LiteLLM proxy already configured in SF Intelligence (`litellm_config.yaml`, tiers `sf-fast / sf-standard / sf-complex`). Which open-weights model backs ship mode is the builder's call, benchmarked against the Gemma GGUF already in `models/`.
- **Speech-to-text:** on-device / on-server open-source STT with Telugu, Tamil, Hindi and English (builder picks; must run without internet in ship mode). Venus already uses sherpa-onnx for wake word; the same family is acceptable for STT.
- **Text-to-speech:** open-source, server-side, Indian-language capable. No paid TTS.
- **Licences:** Freefall is MIT; keep attribution in `docs/ATTRIBUTION.md` for any code taken from Venus/Freefall. Record every third-party model's licence there too.
- **Security posture inherited from Decision Command:** read-only Oracle connector with guardrails before the driver; writes only to `ai_draft_staging`; hash-chained ledger; role tokens for manager-tier circulars.
- **Regulatory:** RBI fair-practice (MITC explanation), KYC/AML, CERSAI for mortgages, repossession-process wording required in NBFC loan agreements from 1 Jan 2027 (good first SF Intelligence circular test).
- **Network in the field:** rural AP/TN branches lose connectivity. Field app must queue and sync.

## 6. Approaches considered

| | A. Decision Command absorbs (chosen) | B. Three services + gateway | C. Venus as shell |
|---|---|---|---|
| Shape | One codebase; SF Intelligence as internal service; Venus components in `copilot/` | Keep three repos; thin orchestrator calls each over HTTP | Venus voice OS is the UI; other two are tools |
| Pros | One deploy, ledger, RBAC, brain interface; fits "company server" | Least code movement; lowest short-term risk | Most "Jarvis-like" demo |
| Cons | Largest refactor | Venus is a Mac desktop app, useless as a service; three security models | Single-user, Touch-ID, Mac-only; would be rebuilt anyway |
| Verdict | **Pick** | Reject | Reject |

Pranav picked A on 2026-12-23.

## 7. Architecture (decided)

```
                 ┌────────────────────────── SF Decision Command ──────────────────────────┐
  Field app PWA ─┤  api/            REST + static (portal, drawer, field app)              │
  Drawer (LOS)  ─┤  copilot/        NEW: session, listen→extract, next-question, explain,  │
  Portal        ─┤                  redaction gateway, approval ladder, memory, conv. gate  │
                 │  brain/          Brain interface + ClaudeBrain (PoC) + OnPremBrain (ship)│
                 │  engine/         criteria, policy bridge, episodic memory, runtime       │
                 │  policy_brain/   SF Intelligence moved in as a package (RAG, SME queue,  │
                 │                  governance, scope filter, /policy/evaluate)            │
                 │  workflow/       state machine (unchanged invariant), ledger, LOS, downstream │
                 │  registry/       catalog (+ new apps), manifest engine                  │
                 │  connectors/     oracle (read-only), NEW royal_sundaram, NEW bureau stub │
                 │  ingestion/      OKF pipeline (+ camera/OCR intake)                     │
                 │  rl_core/        unchanged                                              │
                 └──────────────────────────────────────────────────────────────────────────┘
  Stores: Postgres (+pgvector), Qdrant, Redis, Decision Command's existing DB. LiteLLM proxy for ship-mode models.
```

### 7.1 What moves from each project

**From SF Intelligence (whole thing, as a package `policy_brain/`):** `core/` (rag_engine, policy_bridge, governance, scope_filter, security_firewall, embeddings_and_cache), `ingestion/worker.py`, `schema.sql`, `config/rag_production.yaml`, `litellm_config.yaml`, seed scripts, red-team tests. Its FastAPI routes mount under `/policy/*` in the single API. Decision Command's `engine/policy_bridge.py` switches from HTTP to in-process calls (keep the HTTP client as a fallback for a split deployment).

**From Venus (components only, into `copilot/`):**
- `core/control` policy engine (plain-language rules; tightening applies at once, loosening needs the higher role) → `copilot/rules.py`
- redaction gateway (secrets/PII/known-names masking before anything leaves; fail-closed) → `copilot/redaction.py`, used by `ClaudeBrain`
- memory graph (people/projects/preferences; encrypted per fact; redacted before the brain) → `copilot/memory.py`, re-scoped to *case and branch* memory, never personal
- conversation gate (ignore speech not meant for the copilot) → `copilot/gate.py`
- meeting-copilot pattern (announce, extract decisions, forget transcript unless kept) → `copilot/listen.py`
- approval ladder → `copilot/approvals.py`, Touch ID replaced by role + second-person sign-off
- injection shield (untrusted tagging of fetched pages/docs) → applied to OKF ingestion and any web fetch

Nothing else from Venus. `docs/ATTRIBUTION.md` records the origin.

**From Decision Command:** everything stays; extended as in 7.3 and 7.4.

### 7.2 Brain interface

```python
class Brain(Protocol):
    def extract(self, transcript_chunk: str, schema: AppManifest, language: str) -> ExtractResult: ...
    def next_question(self, case_state: CaseState, missing: list[Field], language: str) -> str: ...
    def explain(self, committed_case: dict, audience: Literal["customer","officer"], language: str) -> str: ...
    def answer_policy(self, question: str, hits: list[PolicyHit], language: str) -> GroundedAnswer: ...
```

- `ClaudeBrain`: wraps the Anthropic API behind `copilot/redaction.py`. Model tiering reuses Venus's fast/standard/deep idea mapped to Claude models; budgets and caps enforced.
- `OnPremBrain`: calls the LiteLLM proxy aliases `sf-fast / sf-standard / sf-complex`. For `extract`, it first tries the existing Gemma GGUF (`brain/field_note.py` + `verdict_policy.py`) and falls back to the LiteLLM model.
- Selection by env `BRAIN_MODE=poc|ship`. Tests run against both using a recorded-response fake for Claude and a tiny local model for ship.
- Deterministic parts are never delegated to the brain: `verdict_policy.py` still decides; `policy_mask.py` still masks; the brain extracts, phrases and explains.

**How PII stays out of Claude in PoC mode (designer's call):**
- The redaction gateway **tokenises** identifying values before the call and **re-hydrates** locally after: names → `<PERSON_1>`, phone/Aadhaar/PAN/account numbers → `<ID_1>`, addresses → `<ADDR_1>`, document images never sent. Amounts, ratios, asset types, dates and tenures are not PII and pass through, since extraction and explanation need them.
- Labelled figures in the transcript (regex, as `field_note.py` already does) are captured locally before anything is sent; the brain fills gaps and phrases.
- Fail-closed: if the tokeniser's confidence is low or it detects an unmasked identifier pattern, the request is not sent and the field stays grey with "needs network/ship mode".
- **The PoC runs on synthetic customers and synthetic circulars only.** No real customer or Sundaram policy data touches the Mac PoC. Ship mode is where real data appears, and it never leaves the company network.
- **Brain access for PoC:** an Anthropic API key with a hard monthly cap, held by Pranav (§10). A consumer Claude plan is not a programmatic path for a multi-user server and is not used by the product.

### 7.3 Field Copilot (the new user-facing piece)

**Users:** RM / field officer (SFL), EB branch officer (SHF). **Device:** Android phone or tablet, PWA, works offline.

**Flow:**
1. Officer opens a case (or starts a new one from a catalog app), taps **Listen**.
2. Copilot asks for consent in the chosen language; the customer's spoken yes is captured, hashed, logged to the ledger. No consent, no listening.
3. Speech-to-text streams locally; `copilot/gate.py` drops side-talk; `Brain.extract` fills fields of the app's manifest.
4. Each field shows provenance and confidence: **green** said and confirmed, **amber** inferred (tap to confirm), **grey** not yet asked, **red** conflicts with a document or policy cap.
5. On every change, `engine.policy_bridge.evaluate` reruns and the **eligibility strip** updates: passes / needs deviation (which circular, which role) / blocked.
6. **Next question** chip from `Brain.next_question`, driven by the manifest's required fields and the policy gaps.
7. **Snap** documents: camera → OCR → OKF ingestion; extracted values reconcile against spoken values; mismatches go red.
8. **Send to credit** creates the case in `WAITING_FOR_HUMAN`. The officer can never approve.
9. Transcript handling as in "Transcript retention" below.

**Speech handling (designer's calls):**
- STT runs **server-side** (on the company server in ship mode, on the Mac in PoC). Live field-fill therefore needs a network connection. On-device STT in the PWA is a stretch goal, not a milestone-1 requirement.
- **Offline means capture, not live fill:** with no network the app records consent + audio locally (encrypted, IndexedDB), shows the manifest as a manual form, and on reconnect transcribes, extracts and reconciles. Coarse eligibility offline uses the last synced hard-cap table.
- **Officer selects the language** per session. The STT choice must handle **code-mixed** speech (Telugu-English, Tamil-English, Hindi-English); this is a hard requirement on the builder's STT pick.
- **No speaker diarization.** The copilot does not try to tell officer from customer. Green means the officer tapped confirm; amber is the extractor's guess. Confirmation is a human tap, always.

**Consent evidence (designer's call):** the consent clip (the question and the customer's answer, ≤15 s of audio) is the one piece of raw audio retained. It is stored encrypted per case; its hash and timestamp go in the ledger. Consent is per case per session (a new session on the same case asks again). Retention follows the company's record-retention policy; placeholder 8 years, to be confirmed by Compliance before ship.

**Transcript retention:** only field-level provenance snippets are kept by default; the full transcript is deleted after the session unless the officer keeps it with a logged reason.

**Text sketch of the screen:**
```
┌──────────────────────────────────────────┐
│ ● Listening · Telugu      Case CV-2041   │
├──────────────────────────────────────────┤
│ Applicant      Ramesh Naidu        ●green│
│ Vehicle        Used Tipper 2019    ●green│
│ Asset value    ₹18,50,000          ●amber│
│ Loan asked     ₹14,00,000          ●green│
│ LTV            75.7%  (cap 75%)    ▲ red │
│ Existing EMIs  —                   ○ grey│
├──────────────────────────────────────────┤
│ Policy: 1 flag · Precedent: 3 similar OK │
│ Next: "Ask about existing EMIs"          │
│ [Snap docs] [Pause] [Send to credit]     │
└──────────────────────────────────────────┘
```

### 7.4 Catalog and domain extensions

New `registry/catalog.py` apps (manifest-only, no Python changes, per the manifest engine's contract):
- `CE_UNDERWRITING` (Origination, domain `construction_equipment`)
- `SME_WC_UNDERWRITING` (Origination, domain `sme`)
- `USED_ASSET_VALUATION` (Origination, domain `vehicle`; feeds CV/car/CE/tractor used cases)
- `SHF_EB_AFFORDABLE_HOUSING` and `SHF_EB_SMALL_BUSINESS` (Origination, domain `emerging_business`; cash-flow-based fields, PMAY 2.0 eligibility flag)
- `ASSET_FRAUD_GATE` (CPC & Ops, domain `credit`, `credit=False`): invoice/chassis/engine/RC/insurance match + prior-hypothecation closure; `DISBURSEMENT_RELEASE` gains a criteria rule that requires it to be `COMMITTED` first.

New SF Intelligence domains in `policy_brain/core/policy_bridge.py` `DOMAINS`: `construction_equipment`, `sme`, `vehicle`, `emerging_business`, with aliases; seed corpus gets labelled sample circulars for each (clearly marked synthetic, as the existing fallback rules are).

New connectors: `connectors/royal_sundaram.py` (policy issuance request at disbursal, claim status read; stub + interface, real endpoints are Sundaram-internal), `connectors/bureau.py` (interface + fake; CIBIL integration is out of scope for the PoC).

### 7.5 Roles and approvals

Reuse Decision Command's roles (RM, BM, RCM, ZCM, CCM, HO, CPC Head, Legal Head, Collections Head, Compliance Officer). `copilot/approvals.py` encodes:
- **Propose:** RM / field officer (field app, drawer)
- **Approve / override within policy:** the app's `esc` role from the catalog
- **Deviation:** `DEVIATION_APPROVAL` app, Zonal Credit Head, second signature
- **Disbursement:** CPC Head after `ASSET_FRAUD_GATE` committed
- **Policy rule changes (plain-language rules):** tightening by RCM+, loosening by HO + Compliance, both logged

Optimistic locking and the `version` the human saw stay exactly as in `workflow/state_machine.py`.

### 7.6 Explain to the customer

After commit, `workflow/downstream.py` builds the sanction artifacts as today; `Brain.explain(audience="customer")` turns the MITC fields into a plain-language summary in the customer's language; TTS reads it; the officer confirms the customer heard it; the confirmation is logged. The generated text is grounded only in committed fields and the MITC template; it is never free-form advice.

### 7.7 Deployment

- `docker-compose.yml`: api, worker (ingestion), postgres+pgvector, qdrant, redis, litellm (ship), plus the on-prem model server (ship). PoC mode runs the same compose without the model server and with `BRAIN_MODE=poc`.
- Secrets via env/Keychain; `.env` never committed (SF Intelligence currently has one in the folder: it is removed from the merged repo and listed in `.gitignore`).
- `package_release.sh` extended to build the field PWA.
- Health: `/health/live`, `/health/ready` cover all stores and the brain adapter.

### 7.8 Design language: Apple-style minimalism (decided)

Applies to the portal, the drawer and the field app alike. One design system, documented as tokens in `frontend/tokens.json` and reused by the PWA.

- **One accent colour** (Sundaram blue), otherwise near-monochrome: white/off-white surfaces, two greys for text, hairline dividers. No gradients, no shadows beyond a single soft elevation for sheets.
- **System type stack** (`-apple-system, SF Pro, Inter, Noto Sans Tamil/Telugu/Devanagari`), large sizes, generous line height. Indian-language scripts render first-class, not as fallback.
- **Whitespace does the grouping.** Cards only where a thing is tappable; otherwise flat lists with hairlines.
- **Status is colour plus symbol** (●, ▲, ○) so green/amber/red/grey works for colour-blind officers and in sunlight.
- **One primary action per screen**, bottom-anchored on the phone. Secondary actions are text buttons.
- **Motion is quiet:** 150–250 ms ease-out, used only for state change (a field turning green, the eligibility strip updating). Honour reduced-motion.
- **Numbers in Indian format** (₹14,00,000), dates as dd MMM yyyy, as the existing `_inr()` helper already does.
- **No decoration, no mascots, no persona avatar.** The copilot is a chip and a voice, not a character.

### 7.9 How it gets built: Claude Code driving Venus's engineering company (decided)

Claude Code is the builder. It uses Venus's `company/` tooling as its build-time kit, copied into the merged repo under `tools/company/` (attribution recorded), with Touch ID gates replaced by Pranav's approval in the Claude Code session:

1. **X-ray and spec recovery first** (`company/xray.py`, `specs.recover_spec`, `specs.extract_rules`) on both source repos, so the merge starts from an evidence-backed map of modules, entry points, business rules and tests, not from memory.
2. **Parallel dev teams** (`company/parallel.py`): one git worktree and branch per workstream (policy_brain move, brain interface, copilot package, field PWA, catalog extensions, design system). Overlap detection before merge; merge only from the merge-ready list.
3. **Test factory** (`company/testfactory.py`) on every workstream: untested functions get failing stubs first, then implementations; mutation testing on `copilot/redaction.py`, `copilot/approvals.py` and the state machine, since those carry the anti-goals.
4. **Evidence-based review** (`company/review.py`): no workstream merges without a review whose claims cite file:line evidence, by a reviewer agent different from the author agent.
5. **Manager ledger** (`company/org.Manager`): owners, due dates, event trail for every workstream; "done" only after evidence plus independent review.
6. **Sandbox** (`company/sandbox.py`) for any generated code that runs during the build.

Venus's department *charters* (`org.toml`) are kept as the role prompts for these agents (Product, Architecture, Dev, QA, Security, DevOps, UX, Docs, Compliance). The departments that need a signed-in Claude run inside Claude Code; the ones marked local in Venus's progress log run as-is.

## 8. What's left to the builder

- Which open-source STT and TTS (must be free, run offline, cover te/ta/hi/en; sherpa-onnx family acceptable).
- The stand-in model used for ship-mode development before Sundaram's own LLM endpoint is available (see §10), and the shape of the benchmark script.
- Exact PWA stack (keep consistent with `frontend/`).
- Repo layout details for `policy_brain/` imports and the single FastAPI mount.
- Seed data shape for the new catalog apps and synthetic circulars.
- Test strategy details beyond: both brain modes pass the same suite; red-team tests from SF Intelligence keep passing; state-machine invariant test extended to the field path; redaction gateway fail-closed test; consent-before-listen test.
- The copilot persona name (placeholder "the copilot"; "Venus" is not used in the product).

## 9. Definition of done for the PoC demo

1. On Pranav's Mac, `docker compose up` + `BRAIN_MODE=poc` brings up portal, drawer demo and field PWA.
2. A used-CV case is created by **speaking** (synthetic customer), run once each in **Tamil, Telugu and Hindi**; fields fill with confidence colours; the LTV flag appears with the circular cited; next-question chip works.
3. The officer **lowers the loan amount live** until the strip turns green, showing the live eligibility meter. (The two-signature `DEVIATION_APPROVAL` path is milestone 2, not part of the first demo. Designer's call.)
4. Snap a sample invoice and RC; chassis mismatch turns red; `ASSET_FRAUD_GATE` blocks disbursement until fixed.
5. Credit manager (RCM role) approves in the portal; the sanction MITC summary is spoken in the customer's language.
6. Flip to `BRAIN_MODE=ship` pointing at an OpenAI-compatible local endpoint and the same scenario passes the automated test in all four languages; the benchmark script prints per-language accuracy for that endpoint.
7. Ledger shows consent, every extraction, every evaluation, every approval, hash-chained.

## 10. Answers from Pranav (2026-12-23)

**Ship-mode hardware and model.** Sundaram is expected to provide a **GPU server**, and **Sundaram already runs its own local LLM**. So `OnPremBrain` does not pick a model: it targets *their* model through the LiteLLM proxy (OpenAI-compatible endpoint, URL and model name by config). The builder's "model shortlist" task is replaced by: (a) make the adapter endpoint-agnostic, (b) ship a **benchmark script** that runs the extraction and MITC-explanation test set against any endpoint and reports accuracy per language, so Sundaram can see what their model scores and decide. Until their endpoint is available, development uses a stand-in open-weights model on the GPU box or the Gemma GGUF on the Mac. Quality floor: the automated suite must pass; phrasing quality is reported by the benchmark, not gated.

**Languages.** The demo and the test set cover **Tamil, Telugu and Hindi** (plus English), not Telugu alone. Every language-dependent feature (STT, extraction, next-question, MITC explanation, TTS) is tested in all four. The DoD scenario runs once per language.

**Brain access for PoC.** An **Anthropic API key** with a monthly cap, held by Pranav, used only in PoC mode on synthetic data. It is never handed to Sundaram; ship mode has no Anthropic dependency. Claude Code is the *build tool* for this project, not a runtime dependency of the product.
