# Chat 2 | MechDex frontend functionality

Read the backend completion log, docs/contracts/FRONTEND.md and docs/contracts/openapi.json first. Confirm B01–B04 are present in the active checkout. If a required API is missing, log the exact contract gap and proceed only with independent functional screens. Use the existing React application as the starting point. This phase owns behavior, navigation, usability and API integration. Reserve the final visual identity, transitions and decorative animation for Chat 3.

## F01 · API client, session and navigation

- Inspect frontend/src/main.tsx, domain.ts, Viewer.tsx, style.css and vite.config.ts. Preserve successful behavior. Introduce typed API bindings from the reviewed OpenAPI file, a shared request layer, query cancellation and explicit errors. Keep an API drift check in the build. Avoid internal database field assumptions.
- Implement sign-in, sign-out, loading and session-expiry handling against the actual protected API. Follow its cookie and CSRF policy. Never persist credentials or session tokens in browser storage. Treat permissions as server decisions. Clear cached project data on logout or account changes.
- Create an authenticated application shell with route-based navigation and deep links to authorized projects, models, revisions and findings. Support browser Back and refresh, unavailable routes, empty states, network loss and role-specific controls. Retain the explicit demo boundary.
- Test login, wrong credentials, expired sessions, logout, direct unauthorized links, navigation history, keyboard traversal and project changes during slow requests. Verify old responses cannot replace the selected project. Return the route map and execution log.

## F02 · Project workspace, uploads and rules

- Build project overview and model library with real summaries, latest run status, rule versions, timestamps, review status and outstanding issues. Show incomplete checks separately. Explain the denominator for any percentage. Support zero data without invented numbers.
- Implement project and model creation, memberships where permitted, drag-and-drop and keyboard file selection, input limits, unit display, parent confirmation, rule selection and correction upload. Provide actual transfer progress only if measurable. Show an indeterminate calculation state otherwise. Preserve inputs on failure, prevent double submission and reconcile after a lost response.
- Build a component tree or list using real occurrence paths, names, classes and confidence. Provide reviewer confirmation for ambiguous matches. Implement rule creation, version history, assignment, exclusions, mating rules and conflict validation against the backend. Surface both units and source references.
- Test real uploads, duplicate filenames, Unicode names, stale parents, 409/413/422 failures, missing data, repeat occurrences and changed rule versions. Verify recovery without losing the active review.

## F03 · Interactive inspection and motion evidence

- Preserve the working Three.js scene and OrbitControls. Link component selection, finding list and inspector in both directions. Include orbit, zoom, fit, isolate, reset, accessible list selection and visible units. Show closest witnesses and CAD measurements under camera changes. Use distinct readable labels beyond color.
- Provide filters for check type, severity and state. Display actual measured gap, deficit, common volume, effective rule and occurrence IDs. Add controls for supported service/tool envelopes and straight paths, including units, frame, travel and direction. Display the returned blocked segments or witnesses only where evidence exists. Label unsupported cases incomplete.
- Keep the viewport stable when selecting an inspector row. Clean up geometry, listeners and WebGL resources. Provide a usable evidence table when WebGL cannot initialize. No numerical decisions may be made in client-side rendering.
- Exercise the real baseline, correction, multiple solids, a blocked route and an incomplete case. Verify pointer and keyboard selection, resizing, cleanup and absence of stale overlays.

## F04 · Comparison, decisions, exports and frontend handoff

- Build the revision timeline, baseline selector and explicit provisional match warnings. Show previous and current values, signed changes and criteria differences. Expose new, persistent, resolved and unmatched issues. Clicking an issue must open its actual evidence.
- Implement reviewer decisions with clear confirmation and server authorization, immutable history, downloadable reports and original STEP downloads according to role. Refresh the dashboard after writes. Keep AI and future tools out of navigation until functional.
- Run npm ci, type-check/build, component tests and Playwright against a live isolated PostgreSQL-backed API. Cover desktop, 1366 × 768 laptop, narrow portrait, keyboard, reload, denied access, network failure, real CAD upload and revision comparison. Check the production build served by FastAPI. Do not manually modify backend/web output.
- Deliver the screen inventory, route/permission matrix, verified flows and pending usability issues. After F01–F04 pass, tell the user to open Chat 3 and use codex/prompts/03_Theme_and_Motion.md. Carry the current source, latest handoff and frontend test log forward.

## How to execute this prompt

You are the implementation agent inside the user's MechDex repository on Windows. Work on the current checkout. Implement, test, repair regressions and return evidence. A plan alone is insufficient. Treat this file as the master prompt for ONE chat. Run the first unfinished checkpoint of this phase per invocation unless explicitly asked for more. If asked to resume, inspect the repository and log before deciding where to continue. Never silently move to another phase.

### Project constraints

- MechDex means Mechanical Design Excellence. The sole selected challenge is PS 02, AI-Powered 3D Model Validation System, for VEE Technologies at Sona College of Technology. The approved abstract stays unchanged.
- The internal priorities are 70% 3D validation, 10% drawing checks, 7.5% drawing generation, 7.5% BOM/BOQ and 5% structural optimization. They express effort allocation. Never publish them in the abstract or treat them as completion metrics.
- Preserve the modular FastAPI application, PostgreSQL, CadQuery/Open CASCADE, React, TypeScript, Tailwind and Three.js. Keep one bounded CAD process at a time until evidence justifies a queue. Explain and record material architectural changes before making them. Use established libraries. Avoid speculative infrastructure.
- Geometry determines distances, intersections and paths. Viewer triangles are display data. Preserve UUIDs, source digest, revision and parent, rule version, units, witnesses, engine, run, finding, occurrence and review state. Keep evidence and advice separate. A calculated pass never approves an assembly. Safety-related changes require qualified engineering review.
- Use real inputs and actual measurements. No fabricated AI, dashboard numbers, progress percentages, standards, compliance claims, inactive controls or silent success fallbacks. Tests may use labelled fixtures and isolated doubles. Clearly mark unavailable, incomplete, failed and unverified states.
- Do not upload private models, source, prompts or credentials to outside services. Do not reset Git, discard existing edits, delete volumes, overwrite original archives or alter real project data for testing. Do not push or publish.

### Preflight in every session

1. Locate the project root by README.md, backend/app.py, frontend/package.json and compose.yaml. Do not assume a drive letter or create a nested duplicate project. Read applicable AGENTS.md files. Inspect the working tree, branch and HEAD if Git exists. Record pre-existing edits and preserve them. In an extracted folder record the source archive identity and a file manifest instead.
2. Read docs/HANDOFF.md, the most recent matching execution log, docs/ARCHITECTURE.md, docs/VERIFICATION.md, backend/migrations, backend/contracts.py, docs/contracts/openapi.json and the source relevant to this checkpoint. Inspect the currently installed tools, previous acceptance evidence and pending risks. If a handoff disagrees with the checkout, investigate and document the difference. The latest user instructions take priority.
3. Reproduce affected tests before editing. Use Windows PowerShell native commands when on Windows. In backend use the existing environment or a dedicated 64-bit Python 3.12 virtual environment with requirements.txt. Run python -m unittest -v and python export_contract.py --check. In frontend use npm ci when needed and npm run build. Report the actual working directories. Never echo environment secrets.
4. For PostgreSQL integration use an isolated test database in MECHDEX_TEST_URL. Run tests/persistence.py write with a fresh temporary state path, restart only that disposable database if controlled by the test, then run tests/persistence.py read using the same state file in another process. Do not restart a shared server. Record an untested restart separately. Use tests/browser.py against a test instance as relevant. Do not run either script on production data. If login changes, update test setup to obtain legitimate test sessions.
5. Record the exact checkpoint and acceptance criteria in a new log before edits. Reuse working code and tests. Work in small reviewable changes. After each meaningful change run focused checks, then the required regression suite. Fix errors at their source. If one dependency is unavailable, complete independent work, provide concrete evidence of the blocker and report PARTIAL or BLOCKED.

### Regression scenarios shared by all phases

Use backend/samples/gap_65.step and gap_110.step for the same project and model under an illustrative configurable 100 mm minimum. Assert R01 measures 65 mm and lacks 35 mm. R02 measures 110 mm with 10 mm spare. The increase is 45 mm. Only the matched separation issue resolves, with engineering review still pending. Reopen both after restart. Verify gap_-5.step produces positive intersection volume. Cover contact, exact equality, malformed inputs, changed criteria, ambiguous or reordered occurrences, retries and stale parents. Always keep incomplete checks distinct from passes. Do not hardcode these results in application code.

## Mandatory execution log and handoff

This is an output requirement on success, partial completion, failure and interruption. Create docs/execution/<checkpoint>_<UTC timestamp>.md with a unique name, update it as work progresses and preserve all previous logs. Use the structure below even if a terminal command fails. Store sanitized output excerpts and test summaries under docs/execution/evidence/<run-id>/. Keep source CAD, raw state payloads, tokens, session cookies, database URLs, keys and personal information out of logs. Provide a factual action history, not private reasoning.

1. **Run identity** — phase, checkpoint, UTC start and end, status PASS / PARTIAL / BLOCKED / FAIL, OS, tool versions, repository identity, initial and final Git state or manifest, prior log and original constraints.
2. **Scope and acceptance** — requested work, baseline observations, exact acceptance criteria, outcomes and supporting file paths. State which criteria remain open.
3. **Chronological action log** — timestamp, action or sanitized command, working directory, result, exit code when available and relevant output excerpt. Include failed attempts, diagnosis, fixes and reruns. Avoid inventing timestamps or exit codes.
4. **Files and decisions** — every added, modified, renamed or deleted path and its purpose. Separate user edits from agent edits. Include changed dependencies and versions, configuration variable NAMES, migrations, compatibility consequences and safe rollback instructions.
5. **Interfaces and evidence** — endpoints, methods, request and response changes, role requirements, errors, units, database effects, OpenAPI differences and small sanitized examples. Include measured scenarios, expected and observed values. State explicitly when no interface changed.
6. **Verification** — tests and builds with pass, fail, skipped and unrun counts, database and browser environment, exact failures, evidence paths and remaining risks. A displayed UI or an HTTP 200 alone is insufficient. Never turn an unexecuted test into a pass.
7. **Continuation** — last verified checkpoint, unfinished work, known problems, pending decisions, next file and command, next checkpoint and an exact paste-ready continuation prompt.

Update docs/HANDOFF.md after every run. Include the current phase, latest log path, verified checkpoints, current checkout, API snapshot, environment prerequisites, remaining work, next command and the exact prompt for the next invocation. Maintain a chronological index in docs/execution/INDEX.md. A later agent must be able to resume from these files without this conversation. If disk writes fail, return the entire log in chat and explain the failure.

In the final Codex reply, give the status and scope, a compact execution log with actual changes, commands, test counts and unresolved issues, clickable paths to the complete log, handoff and evidence, and the exact next prompt. Attach the log when supported. Never respond only with “done” or only with a local path. If a checkpoint is partial or failed, remain in this chat. If the checkpoint passed but more remain in this phase, name the next checkpoint in this same chat. Only when all required checkpoints of this phase pass, clearly tell the user to open the next named chat, provide its prompt path and list what files to carry forward. Do not execute the next phase automatically.
