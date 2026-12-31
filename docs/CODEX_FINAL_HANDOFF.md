# MechDex · Antigravity development handoff

**Target** [gowthaman0102/MechDex](https://github.com/gowthaman0102/MechDex), verified default branch main. The original tip was 686192910431d4fe842118a50bf2db2a85632491. Check the external publication receipt and the branch tip before resuming. The receipt identifies the exact final commit and tree without embedding a self-reference. A development snapshot is not a production certification.

## Fresh Windows clone

Use Git for Windows, 64-bit Python 3.12, Node 24 with npm, PostgreSQL 16 binaries and Chrome. Use an empty path without spaces for the test harness. Run from the clone root in PowerShell and stop after any nonzero exit. Compare the commit with the external receipt before creating new work.

~~~powershell
git clone --branch main https://github.com/gowthaman0102/MechDex.git MechDex
Set-Location MechDex
git rev-parse HEAD
git status --short --branch
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt -r tests/requirements-release.txt
.\.venv\Scripts\python.exe -m pip check
Push-Location frontend
npm.cmd ci
npm.cmd test
npm.cmd run check
npm.cmd exec --yes --package=prettier@2.8.8 -- prettier --check protected "!protected/wire.ts" tests bindings.mjs vite.protected.ts
npm.cmd run build:protected -- --outDir ../../.venv/release-final
npm.cmd run build -- --outDir ../.venv/release-demo
Pop-Location
.\.venv\Scripts\ruff.exe check --no-cache tests/f04.py tests/f03.py
.\.venv\Scripts\ruff.exe format --check --no-cache tests/f04.py tests/f03.py
Push-Location backend
..\.venv\Scripts\python.exe export_contract.py --check
Pop-Location
Push-Location tests/B03_Reference
..\..\.venv\Scripts\python.exe verify_fixtures.py
Pop-Location
~~~

Obtain a trusted PostgreSQL 16 Windows distribution. Copy its matching bin, lib and share directories only into .venv/pg16. Never copy data directories. Verify .venv/pg16/bin/postgres.exe reports version 16. Set MECHDEX_CHROMIUM to the absolute Chrome executable path. Use a clean shell without inherited application database URLs or private service settings.

~~~powershell
.\.venv\pg16\bin\postgres.exe --version
.\.venv\Scripts\python.exe tests/run_release.py
.\.venv\Scripts\python.exe tests/ui_release.py
~~~

The harness creates and verifies temporary databases with random credentials. Preserve the output paths privately. The second command suite replays UI assertions with synthetic protected roles. Within that suite the five selection slots use the same compiled build on independent origins. They check interaction reliability, never historical speed. The visual helper modules share a fixture context and use the retained F04 setup fragments. If tests/f04.py changes, check the fragment boundaries before accepting results.

## Start a personal development instance

Follow [First installation](../README.md#first-installation) for a dedicated restricted role, owned database and external libpq passfile. Set PGPASSFILE privately. Adapt the nonsecret host, database and port in the example to your own isolated instance. Verify the target before running any startup or account command. A new instance applies the numbered migrations on startup. Create a local operator only when authorized, with an interactive password prompt. Existing users continue using their own accounts.

~~~powershell
. ./Local-MechDex.example.ps1
.\.venv\Scripts\python.exe backend/bootstrap.py create-user operator01
.\.venv\Scripts\python.exe -m uvicorn app:app --app-dir backend --host 127.0.0.1 --port 8001 --no-proxy-headers
~~~

In a second terminal run npm.cmd run protected from frontend. Use loopback port 5174 and API 8001 only when free. Keep demo mode on a separate database and port. The example uses MECHDEX_MODE and DATABASE_URL. The demo uses MECHDEX_DEMO_URL. Never set MECHDEX_TEST_URL or MECHDEX_UPGRADE_URL to a development database. Container inputs are in compose.yaml and Dockerfile. No deployment is authorized.

## Architecture and boundaries

- backend/app.py exposes FastAPI. backend/store.py and migrations 001–009 define workspace, access, named projects, components, engineering rules, runs, paths, validation and reviewer designation guards. Preserve the migration sequence. Extend with new migrations only.
- backend/cad.py, geometry.py and motion_kernel.py use CadQuery and Open CASCADE. Components, revision identity, path definitions, rule versions, saved runs, review history and reports stay bound to their authorized records. A mesh is a display aid. Never infer engineering results from it. Unknown correspondence, unsupported geometry and incomplete calculations must remain explicit.
- frontend/protected/main.tsx, workspace.tsx, upload.tsx and engineering.tsx cover the light protected journey. Inspector.tsx and scene.ts render the actual authorized model. AccessChecks.tsx and Review.tsx cover maintenance, tool, installation, removal and review. React, TypeScript, Vite and Three.js use the checked bindings. The independent demo uses frontend/src and backend/web. Keep the local font notices in THIRD_PARTY.txt.
- Use [the OpenAPI snapshot](contracts/openapi.json) for every method and parameter, [frontend integration](contracts/FRONTEND.md) for the workflow and [B01](B01.md) for account and project scope. Session authentication, CSRF and server-side authorization apply independently of controls shown. Scope every project, model, revision, bundle, report and audit request to a permitted identity. Owners manage membership, engineers work on designs, designated reviewers make decisions and viewers read authorized results. No automatic approvals.
- The supported workflow targets STEP assemblies within the implemented import limits. Check [B03](B03.md) for translational sweep constraints. Arbitrary rotations, multistage paths and unsupported CAD formats have no general guarantee. Playbacks reproduce stored motion. Preserve exact unrounded evidence even when the display rounds it.

## What to verify

The retained baseline covers 66 backend tests including 15 B04, 39 Node tests, ten independent fixtures plus ten application readbacks and 72 overlapping F01–F04 criteria across fourteen browser modes. Reconcile actual counts against the external receipt. Check sign-in, a new project, STEP import, selection, corrected revision, comparison, review and immutable HTML and JSON after a restart. Synthetic gap 65 against 100 has a 35 mm shortage. A 110 mm correction has 10 mm spare. A rule-only change to 60 leaves the 65 mm geometry intact. Check the blocked 80–120 mm interval and narrow 72.125–73.375 mm contacts against stored records.

[V03 R2](V03_R2.md) describes the twelve accepted corrections. The 30 December performance supplement remained PARTIAL after two interrupted windows. In the older three-block comparison warm SwiftShader selection increased from 41.40 to 79.35 ms. In ten new blocks it changed from 41.70 to 37.00 ms. Warm entry was 79.95 ms slower, below the 158.50 ms duplicate-control p90. Intel and SwiftShader selection controls were unstable. No speed equivalence, renderer cause or production performance clearance is claimed. This historical issue requires follow-up and does not replace current interaction testing.

## Next owner

Antigravity with Gemini continues one approved phase at a time. No Codex development worker remains assigned after the transfer. Start with [the roadmap](ANTIGRAVITY_ROADMAP.md). Preserve the original historical reports locally. Links in historical documents to execution evidence, raw screenshots, machine launchers or review ZIPs refer to owner-held material intentionally absent from Git. Use the current guide above instead of historical startup instructions.
