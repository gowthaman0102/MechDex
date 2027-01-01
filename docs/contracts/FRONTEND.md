# MechDex protected API integration guide

Start with [the generated schema](openapi.json), [setup](../SETUP.md), [engineering scope](../B03.md), [B04](../B04.md), [the AI advisory guide](../AI_FOUNDATION.md), and [G04 engineering deliverables](../G04.md). This guide covers all 79 protected operations on 64 paths. The schema defines wire types, UUIDs, enums, optional fields, defaults and response shapes. The examples below use disposable synthetic projects. Obtain fresh IDs in the current session.

## Start and isolate environments

Use Windows PowerShell at the checkout root with the existing Python 3.12 virtual environment, PostgreSQL 16 and provisioned local libpq passfile. Back up any valued database before application startup. Lifespan applies pending migrations through 010. Never point the demo at a protected database. No public account registration is available.

```powershell
. .\Local-MechDex.ps1
# Once, if the operator needs a new local account. Enter its password at the prompt.
.\.venv\Scripts\python.exe backend\bootstrap.py create-user frontend_operator
.\.venv\Scripts\python.exe -m uvicorn app:app --app-dir backend --host 127.0.0.1 --port 8001 --no-proxy-headers
```

Protected base is `http://127.0.0.1:8001`, interactive contract at `/docs`. The live smoke test used a disposable loopback port. For the isolated demo in another terminal use `. .\Local-MechDex.ps1 -Demo` then the same uvicorn command with port 8000. Demo serves the built UI, legacy resources and separate anonymous upload workflow. It lacks protected login, review, bundles and dashboard. The current Vite proxy points at 8000. Configure a single browser origin for protected development. For example, run protected uvicorn on 8001 behind a loopback development server forwarding /api to 8001 while preserving the browser Host and Origin and using 127.0.0.1 consistently. Never forward protected traffic to the demo. The API checks Host, peer, scheme and write Origin. Cross-origin CORS is disabled. Non-loopback requires HTTPS and an allowed host. Keep trusted proxy headers disabled. No external TLS deployment was verified.

## F01 session and navigation

POST /api/login with JSON username and password and X-CSRF-Token set to the literal login. Include browser credentials. Successful login sets mdx_session, HttpOnly, SameSite Strict, path /, Secure on HTTPS, absolute eight-hour lifetime. A login replaces the presented session. GET /api/me returns id, username and csrf. Restore csrf into memory from this route after reload. Include X-CSRF-Token with that value for all subsequent writes, including multipart and POST /api/logout (204). There is no silent lifetime extension. Clear model state, pending requests, CSRF and object URLs on expiry, logout or user change. Never persist session values or credentials in browser storage or logs.

```ts
const me = await fetch("/api/me", { credentials: "same-origin" })
if (!me.ok) throw new Error(String(me.status))
const { csrf } = await me.json()
const form = new FormData()
form.set("project_id", projectId)
form.set("model_id", modelId)
form.set("minimum", String(projectMinimumMm))
form.set("request_key", uploadRequestUuid)
if (parentId) form.set("parent", parentId)
form.set("file", selectedFile)
const result = await fetch("/api/revisions", {
  method: "POST", credentials: "same-origin", body: form,
  headers: { "X-CSRF-Token": csrf }, signal
})
if (!result.ok) throw new Error((await result.json()).detail)
const revision = await result.json()
```

Let the browser create the multipart boundary. Use transfer progress only for bytes actually sent. CAD completion is synchronous and indeterminate. A client abort cannot guarantee server rollback. Preserve request UUIDs with the form in memory until reconciled.

### Authority

| Operation | Owner | Engineer | Reviewer | Viewer |
| --- | --- | --- | --- | --- |
| Project read, interactive geometry, measurements, dashboard, decision history | Yes | Yes | Yes | Yes |
| Membership changes, project minimum, class and rule creation, reviewer designation | Yes | No | No | No |
| Create models, upload, propose links/classes, define paths, evaluate | Yes | Yes | No | No |
| Confirm or withdraw occurrence mappings or classifications | No | No | Yes | No |
| Engineering decision | No | No | Active model designation required | No |
| Original STEP download | Yes | Yes | No | No |
| JSON evidence and HTML report | Yes | Yes | Yes | No |
| Project audit and designation history | Yes | No | Yes | No |

Any authenticated user may create their own project and becomes owner. GET /api/projects returns memberships and roles. Platform operators provision accounts. Membership changes use a user UUID. No searchable user directory exists. Authorization is server-side. A designation is application authority only. Membership removal or reassignment invalidates the old grant. Approval cannot be inferred from a role.

## Routing and selection

Let P = `/api/projects/{project}`, R = `P/revisions/{key}`, V = `/api/revisions/{key}` and B = `P/bundles/{bundle}`. Substitute the exact UUID for each placeholder. Never use a filename, label, array index or ordinal as a durable key. A model belongs to one project. The revision number is model-local. An occurrence belongs to one revision. A static finding belongs to a static run. A motion result belongs to a path version and revision. A bundle pins one run plus exact motion attempts. A decision version belongs to that bundle. Review history and decision UUIDs are independent of mapping event UUIDs. Timestamps are ISO 8601 with an offset. Normalize to UTC for comparisons.

### F02 library and configuration

| Route | Behavior |
| --- | --- |
| GET /api/projects, POST /api/projects | List or create with name and numeric minimum in mm. PATCH P changes minimum |
| GET P/members, PUT or DELETE P/members/{uid} | Owner only. PUT body contains role. Last owner is protected |
| GET or POST P/models | List and create with name. Use printable names up to 80 characters |
| GET /api/revisions?project_id={project} | Original static run catalogue, one row per revision. Filter by model_id. Confirm the latest parent before correction |
| POST /api/revisions | Form shown above. STEP or STP, maximum 5,000,000 bytes, 2–25 separate valid solids, 60,000 display triangles. No parent for R01. Later uploads require latest parent. Use current project minimum 0–10000, even with scoped overrides |
| GET or POST P/classes | List classes or create by name |
| GET R/occurrences, GET R/occurrences/{oid} | Metadata, mm geometry, source units, classification, trace and latest event |
| GET R/candidates/{target} | Earlier revision in R, later target UUID of same model. Named source candidates and provisional matches require careful review |
| GET or POST R/events | History or proposal with occurrence_id, source, reason, and either class_id or target_revision plus target_id. Corrections supply supersedes |
| POST R/events/{event}/decisions | Reviewer sends state confirmed, rejected or withdrawn, plus reason. Confirmed mappings are one-to-one |
| GET or POST P/rules | Static rule history or new selector. POST P/rules/{rule}/versions with previous version UUID and complete settings |
| GET or POST P/path-rules | Path rule history or full new version with kind and previous UUID on update |
| GET P/dashboard | Default latest revision and latest materialized bundle per model. Optional revision UUID selects one historical revision. Optional baseline is a bundle UUID for comparison against the selected model |

Policy selectors are project [], model [model UUID], class [two class UUIDs], occurrence [two distinct occurrence UUIDs]. Resolution order is occurrence, confirmed class, model, project. Supply source_value, unit (mm, cm, m, in), reference, optional tolerance_mm (0–0.001), contact_allowed, severity and active. A missing rule is distinct from zero margin. Owner contact dispositions on paths also require explicit interfaces. A blanket exclusion or free-form obstacle list is unavailable. After an edit, retrieve a fresh validation configuration and revalidate. Preserve prior evidence for comparison.

### F03 viewport and exact evidence

| Route | Behavior |
| --- | --- |
| GET /api/example | Protected example preview only |
| GET V?run_id={run} | Interactive revision. parts contain UUIDs, v vertices and f triangle indices. Pairs include left_id, right_id, points, gap, overlap, deficit, status, severity and evaluation. Omit run_id only for the original static run |
| GET V/runs, GET V/configuration?run_id={run} | Static history and frozen rule inputs. Without run_id configuration returns current static inputs |
| POST V/runs | Send configuration from GET V/configuration. Static reevaluation only |
| GET or POST R/paths | Immutable spec history or creation. Supply previous spec ID to revise a route. Missing previous creates a distinct series |
| GET R/paths/{version} | Latest version UUID within its series. Returns configuration and effective inputs including derived binding |
| POST R/paths/{version}/evaluations | Send configuration to compute this path alone |
| GET R/path-results?run_id={run}, GET R/path-results/{result} | Summary history and exact motion detail. B03 run_id identifies the original geometry run. B04 bundle identifies the selected policy rerun |
| GET R/validation | Current configuration, latest bundle ID, stale, head, paths by version, not_requested and descending history |
| POST R/validation | Send configuration and a fresh request_key UUID to evaluate the complete set. Same key and payload replay the original bundle. Use a new key to retry a retryable failure |
| GET B | Exact bundle with snapshot.static, motions, checks, lineages, mappings and static_inputs. Fetch V with the bundle run_id to attach matching display meshes |

An accepted upload returns the original revision-shaped response. Follow it with GET R/validation, then GET B. The old review_state and unchecked fields describe the original static contract. Only B04 bundle and decision history establish the review scope. A revision predating 008 may have no bundle. Show unavailable until explicitly revalidated. Do not merge independent latest path results into a previously frozen bundle.

A path has kind maintenance, tool, removal or installation, reference, frame world or local, nominal unit, target_id and required (default true). Service and tool envelopes use shape box with origin and size, or cylinder with origin, radius and length along +Z. Rotation is a proper 3×3 matrix, columns giving local axes. Tool strokes optionally specify direction and travel. Removal starts installed. Installation ends installed and needs from_destination true or a consistent start_offset. Derived specifications leave the nominal target unbound. Inspect inputs.spec.normalized.target_id and binding steps. To revise an inherited route keep target_id null and use the mapping workflow. Never transfer occurrence UUIDs by position. Read [the B03 algorithms](../B03.md) for supported geometry and interface semantics.

Distances and world points are mm, volume mm³, motion parameters are travel in mm. Direction is unitless. Render overlay.start and overlay.occupied with their rotations and dimensions, plus displacement. Do not apply the assembly transform again. points_world_mm are shortest-distance witnesses. contact_interval_mm is closed occupancy for supported boxes. A tangent interval can have zero volume. first_contact_mm can be null. Whole-sweep common volume differs from instantaneous penetration. No client-side mesh test may replace CAD evidence.

### F04 comparison, human review and download

| Route | Behavior |
| --- | --- |
| GET V/compare/{base}?run_id={run}&base_run_id={earlier}&mapping_version={seq} | Static comparison with explicit scope and optional frozen mapping history |
| GET B/compare/{baseline} | Baseline is an earlier bundle in the same model. Includes static rows, path lineage, signed deltas and context changes. Preserve unmatched_before and unmatched_paths |
| GET or POST P/designations | Owner posts model_id, reviewer, active and reason. Latest designation must match the reviewer’s current membership event |
| GET or POST B/decisions | Ascending history. Empty means pending. POST decision approve, reject or request_changes with reason, request_key and previous decision UUID after the first. Actor is session-derived |
| GET P/audit?after={id} | Owner or reviewer, ascending pages of 100. Use last id as cursor. Other collections are unpaginated |
| GET V/source | Original application/octet-stream STEP attachment |
| GET V/evidence?run_id={run} | Static application/json attachment without display mesh |
| GET R/path-results/{result}/evidence | Motion JSON export |
| GET B/report?decision_version={integer} | Download escaped, self-contained text/html with attachment filename. 0 pins pending, 1 through N pin decision prefixes. Label historical snapshots explicitly |
| GET B/advice | Disabled version 1 evidence boundary. No advice UI or provider |
| GET /api/ai/status | Session-authenticated G01–G03 AI runtime readiness, model, `prompt_version` (`mechdex-explain-v2`), and `recommendation_prompt_version` (`mechdex-recommend-v3`), with `advisory_only: true` and no secrets or endpoints exposed |
| POST R/runs/{run}/findings/{finding}/explain | Opt-in G01/G02 static pair explanation with `{ "bundle_id": UUID \| null }`, CSRF/Origin checks, pre/post membership reauth, `mechdex-explain-v2` verification, and deterministic fallback |
| POST R/path-results/{result}/explain | Opt-in G02 saved path/obstacle explanation with `{ "bundle_id": UUID \| null, "obstacle_id": UUID \| null }`, skipping inference (`insufficient_evidence`) when retryable or unsupported |
| GET R/runs/{run}/findings/{finding}/recommendations | G03 deterministic focused corrective guidance (`FocusedGuidance`) for a static pair (`bundle_id` query optional) |
| POST R/runs/{run}/findings/{finding}/recommend | Opt-in G03 static pair corrective synthesis (`FocusedRecommendationResponse`, `{ "bundle_id": UUID \| null }`) verified by `verify_g03_output` (`mechdex-recommend-v3`) |
| GET R/path-results/{result}/recommendations | G03 deterministic focused corrective guidance (`FocusedGuidance`) for a saved path or selected obstacle (`bundle_id`, `obstacle_id` query optional) |
| POST R/path-results/{result}/recommend | Opt-in G03 saved path/obstacle corrective synthesis (`FocusedRecommendationResponse`, `PathExplainRequest`), skipping inference (`insufficient_evidence`) when retryable or unsupported |
| GET R/runs/{run}/priorities | G03 deterministic evaluation worklist (`EvaluationWorklist`, `bundle_id` query optional) separating linear deficit (`deficit_mm`) from clash volume (`overlap_mm3`) |
| POST R/runs/{run}/priorities/summarize | Opt-in G03 prioritized blocker synthesis (`PrioritiesSummaryResponse`, `ExplainRequest`) grounded in deterministic worklist groups and facts |
| GET R/runs/{run}/intelligence/{base_key} | G03 deterministic revision comparison intelligence (`RevisionIntelligence`, optional `base_run_id`, `bundle_id`, `base_bundle_id`, `mapping_version`) keeping unverified correspondence, provisional context changes, and unchanged-geometry rule relaxations explicit |
| POST R/runs/{run}/intelligence/{base_key}/summarize | Opt-in G03 comparison synthesis (`ComparisonSummaryResponse`, `IntelligenceRequest`) rejecting swapped delta directions or false physical resolution claims |

Download with authenticated fetch. Check status and Content-Type before creating a Blob URL. Use an attachment download, revoke object URLs and never inject HTML into the application. The report describes one bundle. Use comparison routes separately. Decisions cannot release a design. Show prior decisions as historical when head is false, stale is true or the selected bundle has been superseded.

### State and recovery

- Each static pair or path series counts once. Dashboard states and nested by_kind and by_severity maps omit zero keys. Treat missing counts as zero. Compute no inferred passes. Server pass_rate is 100 × passed / binary_denominator, null for zero denominator. A complete calculation may contain failures. Conditional 100% can coexist with incomplete checks. Show checks, static_findings, nonpassing_checks, obstacle_rows, unrequested and complete distinctly.
- Check states are passed, failed, review, incomplete, unsupported and failed_to_compute. Show reason and underlying obstacle evidence. Missing correspondence needs a proposal and reviewer confirmation on the parent revision, then a fresh validation POST. Optional checks are labelled. A requested check must pass before this implementation allows approval.
- Failures return JSON detail. Use HTTP status, stale, head, retryable and check state for control flow. There is no universal error-code enum. 401 requires login, 403 means CSRF, origin or permission, 404 means unavailable or out of scope, 408 indicates upload CAD timeout, 409 means busy or conflicting state, 413 oversize, 422 bad fields or STEP, 503 storage failure. Motion worker failure can return 200 with retryable incomplete evidence.
- On 409 reload membership, model head, validation and latest decision. Retry identical intent with the same key after a lost response. Never reuse that key with changed payload. Upload commits the static revision before motion analysis. Inspect the catalogue and status before retrying. A missing bundle after interruption needs explicit revalidation. Show immutable old results while pending. Keep a generation counter keyed by account, project, model, revision, bundle and run. Cancel prior loads and discard responses whose generation changed.
- No background progress API, cross-origin client access, general rotation or multi-stage motion, arbitrary part proxies, automatic approval, public signup, external qualification verification or active AI. The existing frontend has no protected workflow yet. Do not implement those server features.

### G04 engineering deliverables, BOM, and structural comparisons

All G04 routes sit under `/api/projects/{project}` (`P` below), enforce same-project scoping (`404` across projects), and preserve append-only PostgreSQL records.

| Route | Behavior & role gate |
| --- | --- |
| `POST / GET P/bundles/{bundle}/drawings`, `GET P/drawings/{drawing}/download` | Generate approved-head A3 ASCII DXF review sheet (`export` role; server-enforced approved/non-stale head gate, `409` otherwise); list bundle sheets; stream immutable SHA-256-verified `application/dxf` with `nosniff`. |
| `POST P/revisions/{key}/drawings/check`, `GET P/revisions/{key}/drawings/checks` | Bounded ASCII DXF entity inspection (`<= 2 MB`, `<= 20,000` entities; rejects XREF/raster/OLE/proxy; short-circuits binary/non-DXF formats as `unsupported`; unconfigured tolerances and welds stay `unknown`). |
| `GET P/revisions/{key}/bom`, `GET P/revisions/{key}/bom.csv` | Leaf-solid grouped BOM by verified XDE `source` identity and confirmed class, with reconciliation count and CSV formula neutralization (`'`), leaving missing density/rate `"unknown"`. |
| `GET / POST P/materials`, `POST P/classes/{cls}/material` | Manage sourced engineering materials (`density_g_cm3`, `yield_strength_mpa`, `elastic_modulus_gpa`, `source_reference`) and bind them to classes for CAD mass computation. |
| `POST P/revisions/{key}/structural-evidence`, `GET P/alternatives`, `GET P/alternatives/compare` | Record `geometry_only` or `imported_external` FEA inputs and perform conservative comparisons (`simulation_evidence_required`, `incompatible_evidence`, or `comparable_review_required`, always `review_required=true`). |
| `POST P/revisions/{key}/drawings/checks/{check_id}/explain`, `POST P/alternatives/compare/explain` | Optional `mechdex-g04-v1` AI explanation gated by `MECHDEX_AI_ENABLED`, structured ID verification, and deterministic skips on unsupported formats or missing simulation evidence. |

## Executed examples

The following captures are from real tests. Replace UUIDs and placeholders with fresh session values. Array entries in the integration traces record route, submitted body when applicable, status when explicitly checked and returned object. Geometry bytes, usernames, cookies and CSRF values are excluded.

- Live HTTP requests and responses (owner-held record) include sign-in, /me, project and model creation, rule creation, multipart fields, status, exact bundle, download headers, logout and expiry behavior. The file field is omitted and mesh arrays are removed.
- All four motion requests and protected readbacks (owner-held record), automatic correction and margin change (owner-held record), incomplete binding and reviewer mapping (owner-held record).
- Static comparison (owner-held record), unchanged geometry (owner-held record), designation and decision lifecycle (owner-held record), summary examples (owner-held record), report authorization (owner-held record) and sample HTML (owner-held record).
