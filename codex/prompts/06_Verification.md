# Chat 6 | Integration, Windows verification and hackathon demonstration

Read all previous logs and verify the implementation directly. Carry forward unresolved gaps. Scope this phase to integration defects, reproducibility, testing and delivery. Do not replace working architecture or alter the approved abstract.

## Q01 · Repeatable installation and data integrity

- Use a clean copy and isolated database. Record versions and prerequisites, environment names and tested commands. Verify native Windows Python 3.12 and Docker Desktop where available. Check docker compose config without logging resolved secrets, then a clean build, startup, health, migration, second startup, persistence and safe shutdown. Record unavailable environments as unverified.
- Test populated upgrade, migration checksum protection, fresh database and backup restoration into another disposable database. Compare source digests, run IDs, rules, findings, decisions and exports. Confirm build outputs are current and no credentials, database volumes, private STEP files or dependency folders enter the distribution.
- Exercise timeout recovery, invalid geometry, oversized files, duplicate submissions, interrupted requests, lost sessions, unavailable database, provider failure, stale results and simultaneous edits. Check cleanup of temporary files and clarify any limits.

## Q02 · Full application acceptance

- Build a requirement-to-test matrix with implemented, verified, failed, blocked and deferred states. Re-run backend, database, frontend, browser, authorization, accessibility, motion and available AI/supporting-module suites. Include contact, rule changes, repeated parts, insufficient path inputs and blocked intermediate motion.
- Confirm the original clearance demonstration in the target browser. Check that old evidence survives, provisional matches are labelled, a resolved rule is separate from approval and changes mark dependent outputs stale. Confirm access restrictions apply to downloads and exports.
- Measure processing time, memory and interaction performance on identified fixtures. Report actual model counts, sample sizes, environment and error ranges. No extrapolation to industrial scale or untested hardware.

## Q03 · Delivery and presentation

- Prepare a clean reproducible ZIP, setup instructions, test results, evidence index, change manifest, known limitations and a short demonstration script. Extract the archive in a fresh directory and repeat smoke tests. Never publish or push externally without authorization.
- Demonstrate the 65 mm failure, 110 mm correction and +45 mm difference, then a distinct obstruction case with clear endpoints. Show reviewer traceability and only verified AI or supporting features. Clearly separate a hackathon demonstration from production readiness.
- Return the final execution log and handoff. Give an evidence-based readiness verdict with remaining issues by severity. This is the last planned phase. Do not ask for another development chat unless a specific unfinished issue requires it.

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
