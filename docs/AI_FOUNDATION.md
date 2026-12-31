# MechDex G01–G02 — Startup Diagnostics & Explainable AI Validation

## Overview

G01 and G02 add read-only startup diagnostics and grounded, explainable AI advisory support inside the existing MechDex protected application without changing the deterministic CadQuery/Open CASCADE engineering engine, database migrations (`001–009`), reviewer workflow, or immutable report exports:

1. **Read-only startup diagnostics** (`backend/startup_check.py`) to distinguish configuration, PostgreSQL readiness, authentication, schema, account setup, and optional AI runtime states safely.
2. **Explainable AI validation** (`backend/ai_config.py`, `backend/ai_provider.py`, `backend/ai_service.py`, `frontend/protected/FindingAdvice.tsx`, `frontend/protected/findingAdviceLogic.ts`) providing authorized, semantically verified explanations for:
   - Selected **static pair clearance findings** (distinguishing clearance pass with spare margin, clearance deficit, positive-volume hard clash, disallowed-contact review, and incomplete/no-rule findings).
   - Selected **saved path results** (`installation`, `removal`, `maintenance`, `tool`) and individual selected obstacles or mounts, cleanly separating the obstacle verdict from the overall path outcome.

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
- **Optional AI runtime**: reports `ai_disabled`, `ai_invalid_config`, `ai_model_missing`, `ai_unreachable`, or `ai_ready`.

Exit codes: `0` ready, `2` configuration or mode mismatch, `3` database stopped/unreachable/auth/missing, `4` schema mismatch or unsupported migration.

## Runtime AI provider and configuration

- **Approved provider**: local **Ollama** over loopback HTTP (`http://127.0.0.1:11434`), using existing pinned `httpx==0.28.1` and `pydantic==2.13.4` (no new Python or Node dependencies added).
- **Default model**: `qwen3:8b` (Apache 2.0 licensed open weights, Q4_K_M quantization, ~4.9 GB, runs locally on an 8 GB VRAM GPU with zero external API calls, zero cost, and `think: false` so hidden reasoning tokens are disabled). Alternate installed Ollama models (for example `qwen2.5:7b`) can be selected via `MECHDEX_AI_MODEL`.
- **Feature flag**: **disabled by default** (`MECHDEX_AI_ENABLED=false`). When disabled or unavailable, deterministic validation, 3D inspection, comparison, review, and report exports continue working unchanged.

See [`.env.example`](../.env.example) for server-side environment variable names and safe placeholders:

| Variable | Default | Purpose / Bounds |
| --- | --- | --- |
| `MECHDEX_AI_ENABLED` | `false` | Enables or disables runtime advisory inference. |
| `MECHDEX_AI_PROVIDER` | `ollama` | Approved provider identifier (`ollama` only in G01). |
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

Authenticated G01–G02 endpoints (registered in [`docs/contracts/openapi.json`](contracts/openapi.json) and generated into `frontend/protected/wire.ts`):

- `GET /api/ai/status` — requires active session (`401` otherwise). Returns `AIStatus` (`enabled`, `status`, `provider`, `model`, `prompt_version`, `advisory_only: true`, `reason_code`) without exposing endpoints, keys, or upstream errors.
- `POST /api/projects/{project}/revisions/{key}/runs/{run}/findings/{finding}/explain` — requires active session, valid CSRF token, matching same-origin `Origin`, and project membership (`owner`, `engineer`, `reviewer`, or `viewer`; returns `404` for outsiders or mismatched project/model/revision/run/bundle/finding lineage; `409` on concurrent duplicate request by the same user). Accepts only `{ "bundle_id": "<uuid>" | null }`; no prompt text, model name, URL, or numeric evidence is accepted from the browser.
- `POST /api/projects/{project}/revisions/{key}/path-results/{result}/explain` — same session, CSRF, `Origin`, membership, lineage, and concurrency protections. Accepts only `{ "bundle_id": "<uuid>" | null, "obstacle_id": "<uuid>" | null }`, verifying any supplied `obstacle_id` belongs to the saved `path_results` row and returning `PathExplanation`. When evidence is retryable, unsupported, or lacks evaluable target/obstacle records, returns `status: "insufficient_evidence"` with zero provider inference calls.

Response statuses inside `FindingExplanation` and `PathExplanation` (`advisory_only: true`):

- `available` — passed strict schema, selection, safety, contradiction, tolerance/unit/role, and numeric verification (`provenance.verified: true`, `explanation.rendered_from_source: true`).
- `insufficient_evidence` — persisted evidence is retryable, unsupported, or missing required records; skips model inference completely while preserving deterministic metrics.
- `disabled` — feature flag off (zero network calls, deterministic facts preserved).
- `unavailable` — provider unreachable, model missing, invalid config, or concurrency busy (`ai_busy`).
- `invalid_output` — model response failed schema, identity, safety, approval-claim, outcome-contradiction, causal/tolerance, role-quantity, unit, or numeric verification and was discarded (raw output is never returned).
- `timeout` / `error` — bounded failure with deterministic facts preserved.

## Semantic grounding, privacy and verification boundaries

- **Server-built evidence catalog & constrained selection**: The server constructs anonymized `EvidenceFact` and `LimitationFact` catalogs (`EvidenceContext` for static pairs, `PathEvidenceContext` for saved paths and obstacles) with explicit roles, quantities, units, and source IDs. STEP files, meshes, file paths, usernames, project/model names, filenames, part free-text labels, and policy reference strings are never sent to the model.
- **Constrained output rendered from source**: Using `PROMPT_VERSION = "mechdex-explain-v2"`, the model returns `ModelSelectionOutput` (`subject_id`, `controlling_factor`, short plain-text `headline`, `selected_fact_ids`, and `selected_limitation_ids`). Verified bullets and limitations in `AdvisoryContent` are rendered exclusively from server-side catalog statements (`rendered_from_source: true`).
- **Semantic & tolerance rules (`verify_output`)**:
  - **Comparison allowance vs spare clearance**: Policy `tolerance_mm` (e.g., `1e-7 mm`) cannot be cited as the reason a finding passed when spare clearance exceeds the minimum (`misused_comparison_tolerance`).
  - **Geometric contact threshold vs required minimum**: `contact_tolerance_mm` (`1e-7 mm`) classifies touching geometry (`gap <= 1e-7 mm`), not a required clearance minimum (`misused_contact_threshold`).
  - **Unit, sign & role integrity**: Enforces linear `mm` vs overlap `mm³` separation (`unit_mismatch`), rejects sign inversions or ungrounded numbers, and verifies quantities match their stated role (`role_quantity_mismatch`).
  - **Path scope & interval rules**: Separates individual obstacle/mount verdicts from `whole_path_outcome` (`misused_obstacle_scope`), distinguishes stationary envelopes from moving sweeps, blocks instantaneous penetration / contact-duration claims on swept volumes (`misused_swept_volume`), and rejects fabricated contact intervals when `contact_interval_mm` is null/unknown (`fabricated_interval`).
  - **Safety & fallback separation**: Rejects duplicate JSON keys, non-finite numbers, HTML/URLs/control characters, unnegated fabrication approval claims, and outcome contradictions. When inference is unavailable, disabled, skipped (`insufficient_evidence`), or rejected (`invalid_output`), the Inspector renders a clearly labeled `Deterministic fallback · Not AI inference` summary while keeping deterministic Inspector values authoritative.
- **No SSRF / no proxy / no redirects**: Loopback-only endpoint validation plus `httpx.Client(trust_env=False, follow_redirects=False)` and bounded response size (`65,536` bytes).
- **Post-inference reauthorization & staleness**: Database transactions are never held open during inference. After inference returns, session validity and project membership are re-verified before returning output (`404` if revoked). Newer runs, path specifications, or bundles set `stale: true`.
- **Audit & immutability**: Only safe status events (`ai.explain.<status>`, `ai.explain_path.<status>`) are appended to `audit_events` — no raw prompts, raw model outputs, or secrets are stored or logged. Historical validation runs, path results, bundles, and exported HTML/JSON reports remain byte-for-byte immutable.

## Protected Inspector UI controls

- Inside `Inspector.tsx`, both static pair findings and saved path/obstacle selections expose an opt-in advisory panel (`FindingAdvice.tsx`) with `Explain finding` / `Explain path`, `Cancel explanation`, `Retry explanation` / `Refresh explanation`, and keyboard support (`Enter`/`Space`).
- Explicit user-initiated viewport buttons (`Locate pair in 3D`, `Locate obstacle in 3D`, `Locate path in 3D`, and `Jump to contact pose (<value> mm)` when a proven first contact exists) help navigate directly without ever moving the camera or starting motion playback automatically on selection or explanation load.
- Pending and displayed advisory state clears immediately when switching findings, paths, obstacles, revisions, runs, users, or roles, using request cancellation and composite selection identity checks to discard late out-of-order responses.

## Scope limitations and future expansion

- G02 explains one selected **static pair clearance finding** or one **saved path / obstacle record** on demand. Multi-finding synthesis, design fix recommendations, revision-to-revision root-cause intelligence, and persisted advisory provenance belong to G03+.
- Small-sample local evaluation verifies integration, semantic grounding, and security boundaries on synthetic and B03 reference fixtures; it does not establish statistical accuracy guarantees or replace qualified human engineering review.
- Cloud AI providers remain disabled by default. Adding one later requires explicit owner authorization, privacy review, HTTPS/key handling, and a new provider class implementing the `Provider` protocol in `backend/ai_provider.py`.
- Optional future persistence of advisory records should use an additive SQL migration (`010+`) bound to `(project_id, revision_id, run_id, bundle_id, finding_id, provider, model, prompt_version)` without mutating `findings`, `path_results`, or `validation_bundles`.
