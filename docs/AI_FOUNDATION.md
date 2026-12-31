# MechDex G01 — Local Startup Diagnostics & AI Advisory Foundation

## Overview

G01 establishes two foundational capabilities inside the existing MechDex protected application without changing the deterministic CadQuery/Open CASCADE engineering engine, database migrations (`001–009`), reviewer workflow, or immutable report exports:

1. **Read-only startup diagnostics** (`backend/startup_check.py`) to distinguish configuration, PostgreSQL readiness, authentication, schema, account setup, and optional AI runtime states safely.
2. **Configurable local AI advisory foundation** (`backend/ai_config.py`, `backend/ai_provider.py`, `backend/ai_service.py`, `frontend/protected/FindingAdvice.tsx`, `frontend/protected/findingAdviceLogic.ts`) providing an authorized, evidence-grounded explanation of a selected deterministic static pair clearance finding.

The deterministic engine remains authoritative for all geometry, units, policy precedence, pass/fail/review/incomplete outcomes, comparisons, and human review decisions. AI output is **advisory only**, transient in G01 (no database migration was added), and never grants engineering approval or fabrication release.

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

- **Approved G01 provider**: local **Ollama** over loopback HTTP (`http://127.0.0.1:11434`), using existing pinned `httpx==0.28.1` and `pydantic==2.13.4` (no new Python or Node dependencies added).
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

New authenticated G01 endpoints (registered in [`docs/contracts/openapi.json`](contracts/openapi.json) and generated into `frontend/protected/wire.ts`):

- `GET /api/ai/status` — requires active session (`401` otherwise). Returns `AIStatus` (`enabled`, `status`, `provider`, `model`, `prompt_version`, `advisory_only: true`, `reason_code`) without exposing endpoints, keys, or upstream errors.
- `POST /api/projects/{project}/revisions/{key}/runs/{run}/findings/{finding}/explain` — requires active session, valid CSRF token, matching same-origin `Origin`, and project membership (`404` for outsiders or mismatched project/model/revision/run/bundle/finding lineage). Accepts only `{ "bundle_id": "<uuid>" | null }`; no prompt text, model name, URL, or numeric evidence is accepted from the browser.

Response statuses inside `FindingExplanation` (`advisory_only: true`):

- `available` — passed strict JSON schema, identity, safety, contradiction, and numeric/unit verification (`provenance.verified: true`).
- `disabled` — feature flag off (zero network calls, deterministic facts preserved).
- `unavailable` — provider unreachable, model missing, invalid config, or concurrency busy (`ai_busy`).
- `invalid_output` — model response failed schema, identity, safety, approval-claim, outcome-contradiction, or numeric/unit grounding checks and was discarded (raw output is never returned).
- `timeout` / `error` — bounded failure with deterministic facts preserved.

## Privacy, security and grounding boundaries

- **Minimized anonymized context**: Only structured finding facts (`finding_id`, `check_type`, `status`, `outcome`, `severity`, `geometric`, `gap_mm`, `required_minimum_mm`, `deficit_mm`, `spare_mm`, `overlap_mm3`, `contact_allowed`, tolerances, `rule_scope`, allowlisted `basis`, and anonymized `["Part A", "Part B"]`) are sent to the loopback provider. STEP files, meshes, file paths, usernames, project names, model names, filenames, component free-text labels, and rule reference notes are never transmitted.
- **No SSRF / no proxy / no redirects**: Loopback-only endpoint validation plus `httpx.Client(trust_env=False, follow_redirects=False)` and bounded response size (`65,536` bytes).
- **Versioned prompt template**: Defined as application source (`PROMPT_VERSION = "mechdex-finding-explain-v1"`) in `backend/ai_provider.py`, instructing the model to treat the JSON payload strictly as untrusted data and forbidding CAD math, verdict changes, approvals, HTML, URLs, code, or hidden reasoning.
- **Independent output verification**: Rejects malformed JSON, duplicate keys, non-finite numbers, unexpected fields, mismatched `finding_id`, HTML/URLs/control characters, unnegated approval/certification claims, outcome contradictions, unverified converted units (`cm`/`m`/`in`), and any `mm` or `mm³` number not present in the authoritative deterministic evidence.
- **Post-inference reauthorization & staleness**: Database transactions are never held open during inference. After inference returns, session validity and project membership are re-verified before returning output (`404` if revoked). Newer runs/bundles set `stale: true`.
- **Audit & immutability**: Only safe status events (`ai.explain.<status>`) are appended to `audit_events` — no raw prompts, raw model outputs, or secrets are stored or logged. Historical validation runs, bundles, and exported HTML reports remain byte-for-byte immutable.

## Scope limitations and future expansion

- G01 covers **static pair clearance findings** only (single-finding on-demand explanation). Motion-path explanations, multi-finding reasoning, recommendations, revision intelligence, and optional persisted advisory provenance belong to later phases (G02–G03).
- Small-sample local evaluation verifies integration, grounding, and security boundaries on synthetic fixtures; it does not establish statistical accuracy guarantees or replace qualified human engineering review.
- Cloud AI providers are not enabled in G01. Adding one later requires explicit owner authorization, privacy review, HTTPS/key handling, and a new provider class implementing the `Provider` protocol in `backend/ai_provider.py`.
- Optional future persistence of advisory records should use an additive SQL migration (`010+`) bound to `(project_id, revision_id, run_id, bundle_id, finding_id, provider, model, prompt_version)` without mutating `findings` or `validation_bundles`.
