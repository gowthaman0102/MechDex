# MechDex G01–G03 — Startup Diagnostics, Explainable Validation & Corrective Intelligence

## Overview

G01, G02, and G03 add read-only startup diagnostics, grounded AI validation explanations, and deterministic-first corrective recommendations and revision intelligence inside the existing MechDex protected application without changing the CadQuery/Open CASCADE engineering engine, database migrations (`001–009`), reviewer workflow, or immutable report exports:

1. **Read-only startup diagnostics** (`backend/startup_check.py`) to distinguish configuration, PostgreSQL readiness, authentication, schema, account setup, and optional AI runtime states safely.
2. **Explainable AI validation (`G02`)** (`backend/ai_config.py`, `backend/ai_provider.py`, `backend/ai_service.py`, `frontend/protected/FindingAdvice.tsx`, `frontend/protected/findingAdviceLogic.ts`) providing authorized, semantically verified explanations for:
   - Selected **static pair clearance findings** (distinguishing clearance pass with spare margin, clearance deficit, positive-volume hard clash, disallowed-contact review, and incomplete/no-rule findings).
   - Selected **saved path results** (`installation`, `removal`, `maintenance`, `tool`) and individual selected obstacles or mounts, cleanly separating the obstacle verdict from the overall path outcome.
3. **Corrective recommendations, worklist prioritization & revision intelligence (`G03`)** (`backend/recommendations.py`, `backend/ai_provider.py`, `backend/ai_service.py`, `frontend/protected/RecommendPanel.tsx`, `frontend/protected/WorklistPanel.tsx`, `frontend/protected/ReviewIntelligencePanel.tsx`, `frontend/protected/recommendLogic.ts`, `frontend/protected/useAiStatus.ts`):
   - **Deterministic-first GET routes** (`FocusedGuidance`, `EvaluationWorklist`, `RevisionIntelligence`) work offline with `MECHDEX_AI_ENABLED=false` and return actionable engineering options, blocked/review priorities with separated `deficit_mm` (`mm`) and `overlap_mm3` (`mm³`) metrics, and revision comparison deltas that distinguish verified improvement from provisional or criteria-relaxed changes.
   - **Opt-in AI synthesis POST routes** (`PROMPT_VERSION_G03 = "mechdex-recommend-v3"`) perform constrained selection over server-built action catalogs, priority items, and comparison deltas without inventing vectors, cut depths, or silent rule relaxation.

The deterministic engine remains authoritative for all geometry, units, policy precedence, pass/fail/review/incomplete/blocked outcomes, comparisons, and human review decisions. AI output is **advisory only**, transient (no database migration added), and never grants engineering approval or fabrication release.

## Read-only startup diagnostics

Run from the repository root with the virtual environment Python:

```powershell
.\.venv\Scripts\python.exe backend/startup_check.py
.\.venv\Scripts\python.exe backend/startup_check.py --json
```

Optional read-only cluster flags (paths with spaces are supported):

```powershell
.\.venv\Scripts\python.exe backend/startup_check.py --pg-ctl ".venv\pg16\bin\pg_ctl.exe" --pgdata "C:\path\to\data"
```

What `startup_check.py` checks without modifying databases, lock files, processes, or accounts:

- **Python runtime & mode precedence**: checks Python version, `MECHDEX_MODE` (`protected` or `demo`), conflicts (`DATABASE_URL` set in `demo` mode), missing/malformed libpq connection string, missing `dbname`, invalid port, and `PGPASSFILE` presence. Inline passwords are never echoed (redacted warning emitted instead).
- **PostgreSQL listener & readiness**: bounded TCP check and connection test distinguishing stopped listener (`db_stopped`), unrelated/non-PostgreSQL listener or startup timeout (`port_occupied_or_not_ready`), authentication failure (`auth_failed`, `auth_policy_denied`), missing database (`database_missing`), startup/recovery (`db_not_ready`), wrong connected database (`wrong_database`), mode mismatch (`mode_mismatch`), and PostgreSQL major version check (`16` documented).
- **Schema & migration checksums**: checks `md_migrations` against `backend/migrations/*.sql`, distinguishing `schema_uninitialized`, `schema_pending_migrations`, `schema_mismatch`, `schema_unsupported`, and `schema_ready`.
- **Account setup (protected mode only)**: checks only whether at least one row exists in `users` (no usernames or hashes returned), distinguishing `account_setup_required`, `accounts_configured`, and `account_status_unknown`.
- **Optional AI runtime (`checks.ai` in `--json`)**: reports `ai_disabled`, `ai_invalid_config`, `ai_model_missing`, `ai_unreachable`, or `ai_ready`.

Exit codes: `0` ready, `2` configuration or mode mismatch, `3` database stopped/unreachable/auth/missing, `4` schema mismatch or unsupported migration.

## Runtime AI provider and configuration

- **Approved provider**: local **Ollama** over loopback HTTP (`http://127.0.0.1:11434`), using existing pinned `httpx==0.28.1` and `pydantic==2.13.4` (no new Python or Node dependencies added).
- **Default model**: `qwen3:8b` (Apache 2.0 licensed open weights, Q4_K_M quantization, ~4.9 GB, runs locally on an 8 GB VRAM GPU with zero external API calls, zero cost, and `think: false` so hidden reasoning tokens are disabled). Alternate installed Ollama models (for example `qwen2.5:7b`) can be selected via `MECHDEX_AI_MODEL`.
- **Feature flag**: **disabled by default** (`MECHDEX_AI_ENABLED=false`). When disabled or unavailable, deterministic validation, 3D inspection, comparison, review, and report exports continue working unchanged.

See [`.env.example`](../.env.example) for server-side environment variable names and safe placeholders:

| Variable | Default | Purpose / Bounds |
| --- | --- | --- |
| `MECHDEX_AI_ENABLED` | `false` | Enables or disables runtime advisory inference. |
| `MECHDEX_AI_PROVIDER` | `ollama` | Approved provider identifier (`ollama` only in G01–G03). |
| `MECHDEX_AI_MODEL` | `qwen3:8b` | Local model tag matching `^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$`. |
| `MECHDEX_AI_ENDPOINT` | `http://127.0.0.1:11434` | Loopback-only HTTP URL (`127.0.0.1`, `localhost`, or `[::1]`; no userinfo, path, query, or fragment). |
| `MECHDEX_AI_TIMEOUT_SECONDS` | `30` | Bounded call timeout (`1.0–120.0`). |
| `MECHDEX_AI_MAX_OUTPUT_TOKENS` | `320` | Bounded output length (`64–1024`). |
| `MECHDEX_AI_MAX_RETRIES` | `1` | Transient retries only (`0–2` on connection/timeout/502/503/504). |
| `MECHDEX_AI_MAX_CONCURRENT` | `2` | Global concurrent inference cap (`1–8`); duplicate same-user/same-finding requests return `409`. |
| `MECHDEX_AI_KEEP_ALIVE` | `5m` | Ollama model keep-alive duration (`0` or `<1-999><s|m|h>`). |

To enable locally in PowerShell after starting your local Ollama server (`ollama serve`):

```powershell
$env:MECHDEX_AI_ENABLED = "true"
$env:MECHDEX_AI_MODEL = "qwen3:8b"
```

## API endpoints

The existing B04 endpoint `GET /api/projects/{project}/bundles/{bundle}/advice` remains unchanged (`status: "disabled"`, zero network calls) for backward compatibility.

Authenticated G01–G03 endpoints (registered in [`docs/contracts/openapi.json`](contracts/openapi.json) and generated into `frontend/protected/wire.ts`):

- `GET /api/ai/status` — requires active session (`401` otherwise). Returns `AIStatus` (`enabled`, `status`, `provider`, `model`, `prompt_version`, `recommendation_prompt_version`, `advisory_only: true`, `reason_code`) without exposing endpoints, keys, or upstream errors.
- `POST /api/projects/{project}/revisions/{key}/runs/{run}/findings/{finding}/explain` — G01/G02 static pair explanation (`FindingExplanation`). Requires active session, valid `X-CSRF-Token`, matching same-origin `Origin`, and project membership (`owner`, `engineer`, `reviewer`, or `viewer`; returns `404` for outsiders or mismatched lineage; `409` on duplicate in-flight request by the same user). Accepts `{ "bundle_id": "<uuid>" | null }`.
- `POST /api/projects/{project}/revisions/{key}/path-results/{result}/explain` — G02 saved path/obstacle explanation (`PathExplanation`). Accepts `{ "bundle_id": "<uuid>" | null, "obstacle_id": "<uuid>" | null }`; returns `status: "insufficient_evidence"` with zero provider inference calls when evidence is retryable, unsupported, or lacks evaluable target/obstacle records.
- `GET /api/projects/{project}/revisions/{key}/runs/{run}/findings/{finding}/recommendations` (`?bundle_id=`) — G03 deterministic corrective guidance (`FocusedGuidance`) ranking candidate `ActionOption` records, evidence links, trade-offs, and verification steps offline without calling any model.
- `POST /api/projects/{project}/revisions/{key}/runs/{run}/findings/{finding}/recommend` (`ExplainRequest`) — opt-in G03 AI synthesis (`FocusedRecommendationResponse`) constrained to server-built `ActionOption` and `EvidenceFact` catalogs under `PROMPT_VERSION_G03 = "mechdex-recommend-v3"`.
- `GET /api/projects/{project}/revisions/{key}/path-results/{result}/recommendations` (`?bundle_id=&obstacle_id=`) and `POST /api/projects/{project}/revisions/{key}/path-results/{result}/recommend` (`PathExplainRequest`) — deterministic guidance and opt-in AI corrective synthesis for saved paths or specific obstacles/mounts, skipping inference (`insufficient_evidence`) on retryable, unsupported, or missing target/obstacle records.
- `GET /api/projects/{project}/revisions/{key}/runs/{run}/priorities` (`?bundle_id=`) and `POST /api/projects/{project}/revisions/{key}/runs/{run}/priorities/summarize` (`ExplainRequest`) — deterministic `EvaluationWorklist` prioritization across blockers, review items, and incomplete checks (with `metric_family` separating `deficit_mm` in `mm` from `overlap_mm3` in `mm³`), plus opt-in `PrioritiesSummaryResponse` synthesis (`RenderedPrioritiesSummary`).
- `GET /api/projects/{project}/revisions/{key}/runs/{run}/intelligence/{base_key}` (`?base_run_id=&bundle_id=&base_bundle_id=&mapping_version=`) and `POST /api/projects/{project}/revisions/{key}/runs/{run}/intelligence/{base_key}/summarize` (`IntelligenceRequest`) — deterministic `RevisionIntelligence` delta aggregation (`ComparisonSummaryCounts`, `StaticVerificationDelta`, `PathVerificationDelta`) plus opt-in `ComparisonSummaryResponse` synthesis that never conflates `unverified_correspondence`, `resolved_provisional_or_context`, or rule-relaxed criteria changes with physically verified fixes (`resolved_verified`).

Response statuses inside G02 (`FindingExplanation`, `PathExplanation`) and G03 (`FocusedRecommendationResponse`, `PrioritiesSummaryResponse`, `ComparisonSummaryResponse`) (`advisory_only: true`):

- `available` — passed strict schema, selection, safety, contradiction, tolerance/unit/role, and G03 action/delta/blocker verification (`provenance.verified: true`, `rendered_from_source: true`).
- `insufficient_evidence` — persisted evidence is retryable, unsupported, or missing required records; skips model inference completely while preserving deterministic guidance, worklists, and deltas.
- `disabled` — feature flag off (zero network calls; deterministic guidance, worklists, and comparison intelligence remain active).
- `unavailable` — provider unreachable, model missing, invalid config, or concurrency busy (`ai_busy`).
- `invalid_output` — model response failed schema, identity, safety, approval-claim, outcome-contradiction, causal/tolerance, role-quantity, unit, or G03 corrective/comparison verification and was discarded (raw output is never returned).
- `timeout` / `error` — bounded failure with deterministic evidence and fallback preserved.

## Semantic grounding, privacy and verification boundaries

- **Server-built evidence catalog & constrained selection**: The server constructs anonymized `EvidenceFact` and `LimitationFact` catalogs (`EvidenceContext` and `PathEvidenceContext` for G02; `RecommendEvidenceContext`, `PrioritiesEvidenceContext`, and `ComparisonEvidenceContext` plus catalog builders in `backend/recommendations.py` for G03) with explicit roles, quantities, units, and source IDs. STEP files, meshes, file paths, usernames, project/model names, filenames, part free-text labels, and policy reference strings are never sent to the model.
- **Constrained output rendered from source**: Using `PROMPT_VERSION = "mechdex-explain-v2"` (`ModelSelectionOutput`) for G02 and `PROMPT_VERSION_G03 = "mechdex-recommend-v3"` (`RecommendSelectionOutput`, `PrioritiesSelectionOutput`, `ComparisonSelectionOutput`) for G03, verified bullets, actions, trade-offs, verification steps, priority picks, and limitations are rendered exclusively from server-side catalog statements (`rendered_from_source: true`).
- **G02 & G03 semantic rules (`verify_output` & `verify_g03_output`)**:
  - **Comparison allowance vs spare clearance**: Policy `tolerance_mm` (e.g., `1e-7 mm`) cannot be cited as the reason a finding passed or was resolved when clearance or deficit governs (`misused_comparison_tolerance`).
  - **Geometric contact threshold vs required minimum**: `contact_tolerance_mm` (`1e-7 mm`) classifies touching geometry (`gap <= 1e-7 mm`), not a required clearance minimum (`misused_contact_threshold`).
  - **Unit, sign & role integrity**: Enforces strict separation between linear `mm` (`deficit_mm`) and clash volume `mm³` (`overlap_mm3`) (`unit_mismatch`), rejects negative magnitudes (`invalid_sign`) or ungrounded values/units, and verifies quantities match their stated role (`role_quantity_mismatch`).
  - **Path scope & interval rules**: Separates individual obstacle/mount verdicts from `whole_path_outcome` (`misused_obstacle_scope`), distinguishes stationary envelopes from moving sweeps, blocks instantaneous penetration claims on swept volumes (`misused_swept_volume`), and rejects fabricated contact intervals when `contact_interval_mm` is null/unknown (`fabricated_interval`).
  - **No fabricated actions, vectors, depths, or silent relaxation (`verify_g03_output`)**: Rejects invented translation vectors, directions, axes, or cut depths (`fabricated_direction_or_depth`), silent rule relaxation (`unsafe_rule_relaxation`), claims that rule edits change physical geometry (`misused_rule_effect`), defect fixes proposed on `pass`/`clear` findings (`invented_defect_action`), primary actions without an eligible cited fact (`unlinked_action_citation`), priority synthesis omitting top blockers when `blocking_count > 0` (`priority_missed_blocker`), physical fix claims without verified geometry improvement (`false_physical_resolution`), and reversed delta directions (`comparison_direction_swapped`).
  - **Safety & fallback separation**: Rejects duplicate JSON keys, non-finite numbers, HTML/URLs/control characters (`unsafe_text`), unnegated fabrication approval claims (`unsupported_approval_claim`), and outcome contradictions (`outcome_contradiction`). When inference is unavailable, disabled, skipped (`insufficient_evidence`), or rejected (`invalid_output`), protected panels render a labeled `Not AI inference` deterministic view while keeping deterministic Inspector and Review values authoritative.
- **No SSRF / no proxy / no redirects**: Loopback-only endpoint validation plus `httpx.Client(trust_env=False, follow_redirects=False)` and bounded response size (`65,536` bytes).
- **Post-inference reauthorization & staleness**: Database transactions are never held open during inference. After inference returns, session validity and project membership are re-verified before returning output (`404` if revoked). Newer runs, path specifications, or bundles set `stale: true`.
- **Audit & immutability**: Only safe status events (`ai.explain.<status>`, `ai.explain_path.<status>`, `ai.recommend.<status>`, `ai.recommend_path.<status>`, `ai.priorities.<status>`, `ai.compare_summary.<status>`) are appended to `audit_events` — no raw prompts, raw model outputs, or secrets are stored or logged. Historical validation runs, path results, bundles, and exported HTML/JSON reports remain byte-for-byte immutable.

## Protected Inspector & Review UI controls

- **Inspector (`Inspector.tsx`, `FindingAdvice.tsx`, `RecommendPanel.tsx`, `WorklistPanel.tsx`)**: Exposes opt-in `Explain finding` / `Explain path` controls alongside deterministic action options (`FocusedGuidance`) and an opt-in `Synthesize correction (AI)` control for static pairs and saved path/obstacle selections, plus `Correction priorities` (`EvaluationWorklist`) with `Open check`, opt-in `Synthesize priorities (AI)`, `Cancel`, retry/refresh controls, and `Not AI inference` labels on fallback.
- **Review (`Review.tsx`, `ReviewIntelligencePanel.tsx`)**: Displays deterministic `RevisionIntelligence` delta counts and per-check breakdown (keeping unverified correspondence, provisional context shifts, and criteria relaxations explicit) with opt-in `Synthesize comparison (AI)`, keeping reviewer decision submission independent of any AI output.
- **Explicit viewport navigation & state isolation**: Explicit `Locate pair in 3D`, `Locate obstacle in 3D`, `Locate path in 3D`, and `Jump to contact pose (<value> mm)` controls require explicit clicks (never auto-moving camera or playing motion on load). Pending requests cancel immediately via `AbortController` and composite selection identity guards discard stale responses on check, revision, bundle, role, or user change.

## Synthetic end-to-end G03 walkthrough

1. Run read-only diagnostics (`.\.venv\Scripts\python.exe backend/startup_check.py --json`) to confirm database schema readiness (`001–009`) and `checks.ai.code` (`ai_disabled` by default, or `ai_ready` when `MECHDEX_AI_ENABLED=true` and `qwen3:8b` is served on `127.0.0.1:11434`).
2. Open a failing revision (`gap_65.step` against a `100 mm` rule) in **Inspector**: `WorklistPanel` (`GET .../priorities`) highlights the blocking `35 mm` static deficit (distinct from any clash volume in `mm³`), and `RecommendPanel` (`GET .../recommendations`) displays deterministic layout/clearance actions offline with zero automatic POST calls. Clicking **Synthesize correction (AI)** calls `POST .../recommend` only on user click.
3. For a saved blocked path (`80–120 mm`) or multi-part curved check marked `unsupported`, `POST .../path-results/{result}/recommend` evaluates deterministically (and returns `insufficient_evidence` with zero Ollama calls when unsupported/retryable).
4. Compare revisions in **Review** (`GET .../intelligence/{base_key}` and opt-in `POST .../intelligence/{base_key}/summarize`): unmapped occurrences stay under `unverified_correspondence` (`overall_assessment: "unverified_correspondence"`) and rule-relaxed runs stay explicitly distinguished from verified physical fixes (`gap_110.step`).

## Scope limitations and future expansion

- G01–G03 operate on one protected evaluation run or two compared revisions/bundles inside an authorized project without mutating CAD geometry, rule precedence, reviewer workflow, or immutable JSON/HTML exports. Multi-part automated CAD modification, FEA/CFD physics solvers, and supplier costing are out of scope.
- Small-sample local evaluation verifies integration, semantic grounding, and security boundaries on synthetic and B03 reference fixtures; it does not establish statistical accuracy guarantees or replace qualified human engineering review.
- Cloud AI providers remain disabled by default. Adding one later requires explicit owner authorization, privacy review, HTTPS/key handling, and a new provider class implementing the `Provider` protocol in `backend/ai_provider.py`.
- Optional future persistence of advisory records should use an additive SQL migration (`010+`) bound to `(project_id, revision_id, run_id, bundle_id, finding_id, provider, model, prompt_version)` without mutating `findings`, `path_results`, or `validation_bundles`.
