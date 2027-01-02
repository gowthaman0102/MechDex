# MechDex setup and engineering scope

## Fresh Windows clone

Use Git for Windows, 64-bit Python 3.12, Node 24 with npm, PostgreSQL 16 binaries and Chrome. Use an empty path without spaces for the test harness. Run from the clone root in PowerShell and stop after any nonzero exit.

~~~powershell
git clone --branch main https://github.com/gowthaman0102/MechDex.git MechDex
Set-Location MechDex
git rev-parse HEAD
git status --short --branch
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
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
.\.venv\Scripts\ruff.exe check --no-cache tests/f04.py tests/f03.py tests/run_release.py
.\.venv\Scripts\ruff.exe format --check --no-cache tests/f04.py tests/f03.py tests/run_release.py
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

The harness creates and verifies temporary databases with random credentials. Preserve the output paths privately. For targeted diagnosis during development, `tests/run_release.py` also supports `--stage backend|restart|browser`, `--modes f1,f2,...`, and `--out-dir <path>` (writing `summary.json` with `partial: true`; targeted runs never substitute for the full zero-argument release sweep). The second command suite replays UI assertions with synthetic protected roles. Within that suite the five selection slots use the same compiled build on independent origins. They check interaction reliability, never historical speed. The visual helper modules share a fixture context and use the retained F04 setup fragments. If tests/f04.py changes, check the fragment boundaries before accepting results.

## Backup, restore, and recovery (PostgreSQL 16)

All MechDex CAD files, derived DXF sheets, BOM materials, structural evidence, validation bundles, and review histories live inside PostgreSQL (`bytea` + relational tables with append-only history triggers). No separate object-store directory is required for recovery.

- **Offline physical backup / restore (portable `.venv/pg16` runtime):** `.venv/pg16/bin` bundles `initdb.exe`, `pg_ctl.exe`, and `postgres.exe` without `pg_dump.exe`/`pg_restore.exe`. Stop the target cluster cleanly with `pg_ctl stop -w`, copy the entire `data/` directory to a private backup location (preserving permissions and never removing `postmaster.pid` or WAL files), and restore by starting a PostgreSQL 16 server against the copied directory on an unused loopback port.
- **Logical backup / restore:** Use **matching PostgreSQL 16** `pg_dump -Fc` and `pg_restore --no-owner --no-privileges` binaries against a fresh empty target database. Using newer major-version tools (for example host PostgreSQL 18 `pg_dump` restoring into PostgreSQL 16) emits `SET transaction_timeout = 0;`, which PostgreSQL 16 rejects as an unrecognized configuration parameter.
- **Never** restore over a live or personal database. Always verify restored artifacts (DXF, BOM CSV, HTML report, Evidence JSON), access denials, and session revocation records via a fresh API instance before accepting recovery.
- **Local Python tooling note:** Keep `pip>=26.2` in the project `.venv` to resolve upstream installer advisories; `cadquery-ocp==7.8.1.1.post1` pins `vtk==9.3.1` and transitively `matplotlib`/`pillow`, none of which are exposed to untrusted file loaders in the API or CAD subprocesses. See [G05 reliability & security guide](G05.md).

## Start a personal development instance (VS Code & PowerShell)

Follow [First installation](../README.md#first-installation) for a dedicated restricted role, owned database, and external libpq passfile outside the repository (`PGPASSFILE`). Never copy production databases, passwords, or `.env` files into Git. Verify the target before running any startup or account command. A new empty database applies migrations `001–010` automatically on API startup.

Use **two VS Code integrated PowerShell terminals** at the clone root:

**Terminal 1 — Protected FastAPI backend (`http://127.0.0.1:8001` — keep open):**

~~~powershell
$env:PGPASSFILE = "C:\path\to\private\pgpass.conf"
. .\Local-MechDex.example.ps1 -Port 5432
.\.venv\Scripts\python.exe backend/startup_check.py --json
.\.venv\Scripts\python.exe backend/bootstrap.py create-user operator01
.\.venv\Scripts\python.exe -m uvicorn app:app --app-dir backend --host 127.0.0.1 --port 8001 --no-proxy-headers
~~~

Manual PowerShell fallback (without `Local-MechDex.example.ps1`): set `$env:MECHDEX_MODE="protected"`, `$env:DATABASE_URL="host=127.0.0.1 port=5432 dbname=mechdex_dev user=mechdex_dev"`, `$env:MECHDEX_DEMO_URL=$null`, `$env:MECHDEX_TEST_URL=$null`, and `$env:MECHDEX_UPGRADE_URL=$null`.

**Terminal 2 — Protected Vite frontend (`http://127.0.0.1:5174/` — keep open):**

~~~powershell
Push-Location frontend
npm.cmd run protected
~~~

Open `http://127.0.0.1:5174/` in Chrome/Edge and sign in with the provisioned operator account. Vite proxies `/api` requests to `http://127.0.0.1:8001` (override only via `$env:MECHDEX_API_PORT` when needed; port `8000` is reserved for the isolated demo). Never set `MECHDEX_TEST_URL` or `MECHDEX_UPGRADE_URL` against a development database. See [`.env.example`](../.env.example), [startup diagnostics & AI guide](AI_FOUNDATION.md), and [G07 delivery & architecture guide](G07.md) for optional local Ollama AI (`MECHDEX_AI_ENABLED=false` by default).

### Deliberate shutdown, recovery & troubleshooting

- **Stop deliberately:** Press `Ctrl+C` in Terminal 2 (`vite`) and Terminal 1 (`uvicorn`). If running an isolated portable `.venv/pg16` cluster, stop it with `.\.venv\pg16\bin\pg_ctl.exe stop -w -D "<pgdata>"`. Never terminate unrelated system databases or processes.
- **Closed Vite terminal:** Existing API sessions and PostgreSQL data remain intact. Open a new terminal in `frontend/` and run `npm.cmd run protected`.
- **Occupied port (`5174`, `8001`, or PostgreSQL):** Inspect listeners first (`Get-NetTCPConnection -LocalPort 5174,8001,8000,5432 -State Listen`). Stop only your own orphaned Uvicorn/Vite/cluster process, or run Uvicorn on a free loopback port (e.g. `--port 8011` + `$env:MECHDEX_API_PORT="8011"` in Terminal 2).
- **Empty `users` table:** `startup_check.py --json` reports `account_setup_required`. Run `.\.venv\Scripts\python.exe backend/bootstrap.py create-user <username>` (interactive hidden password prompt, 15–256 chars) and assign model reviewer permissions in Project Settings or via `bootstrap.py assign-owner`.
- **Unavailable PostgreSQL:** Run `.\.venv\Scripts\python.exe backend/startup_check.py --json` to distinguish `db_stopped`, `auth_failed`, `database_missing`, or `port_occupied_or_not_ready` without printing secrets. Verify `$env:PGPASSFILE`, `$env:DATABASE_URL`, and cluster status before restarting PostgreSQL.
- **Isolated demo mode (`http://127.0.0.1:8000`):** `. .\Local-MechDex.example.ps1 -Demo -Port 5432` and run `uvicorn app:app --app-dir backend --host 127.0.0.1 --port 8000 --no-proxy-headers` against a separate `_demo` database.
- **Rollback & deployment boundary:** Migrations `001–010` are forward-only (`md_migrations` verifies SHA-256 checksums); roll back code via `git checkout` paired with a pre-upgrade physical/logical PG16 backup rather than editing applied SQL migrations. Container files (`compose.yaml`, `Dockerfile`) target local/trusted loopback evaluation only; HTTPS termination, `MECHDEX_HOST`, SSO, managed database hosting, and external deployments are explicitly deferred.

## Architecture and boundaries

- backend/app.py exposes FastAPI. backend/store.py and migrations 001–010 define workspace, access, named projects, components, engineering rules, runs, paths, validation, reviewer designation guards, derived DXF review drawings, bounded DXF inspection, model BOM quantities, and structural evidence history. Preserve the migration sequence. Extend with new migrations only.
- backend/cad.py, geometry.py and motion_kernel.py use CadQuery and Open CASCADE. Components, revision identity, path definitions, rule versions, saved runs, review history and reports stay bound to their authorized records. A mesh is a display aid. Never infer engineering results from it. Unknown correspondence, unsupported geometry and incomplete calculations must remain explicit.
- frontend/protected/main.tsx, workspace.tsx, upload.tsx and engineering.tsx cover the light protected journey. Inspector.tsx and scene.ts render the actual authorized model. AccessChecks.tsx and Review.tsx cover maintenance, tool, installation, removal and review. React, TypeScript, Vite and Three.js use the checked bindings. The independent demo uses frontend/src and backend/web. Keep the local font notices in THIRD_PARTY.txt.
- Use [the OpenAPI snapshot](contracts/openapi.json) for every method and parameter, [frontend integration](contracts/FRONTEND.md) for the workflow and [B01](B01.md) for account and project scope. Session authentication, CSRF and server-side authorization apply independently of controls shown. Scope every project, model, revision, bundle, report and audit request to a permitted identity. Owners manage membership, engineers work on designs, designated reviewers make decisions and viewers read authorized results. No automatic approvals.
- The supported workflow targets STEP assemblies within the implemented import limits. Check [B03](B03.md) for translational sweep constraints. Arbitrary rotations, multistage paths and unsupported CAD formats have no general guarantee. Playbacks reproduce stored motion. Preserve exact unrounded evidence even when the display rounds it.

## What to verify

`tests/run_release.py` verifies the isolated PG16 backend test suite (including `test_b04`, `test_startup`, `test_ai`, `test_g03`, `test_g04`, and `test_contracts` with explicit per-module minimums), 10 reference readbacks, protected PG16 restarts, and all 14 browser integration modes; `tests/ui_release.py` replays 22 visual modules and 13 assertion groups against the compiled `.venv/release-final` bundle. Check sign-in, a new project, STEP import, selection, corrected revision, comparison, review and immutable HTML and JSON after a restart, plus [G04 engineering deliverables](G04.md) (approved DXF drawing export, bounded DXF check, BOM CSV, and external structural alternatives). Synthetic gap 65 against 100 has a 35 mm shortage. A 110 mm correction has 10 mm spare. A rule-only change to 60 leaves the 65 mm geometry intact. Check the blocked 80–120 mm interval and narrow 72.125–73.375 mm contacts against stored records.

[V03 R2](V03_R2.md) describes the twelve accepted corrections. The 30 December performance supplement remained PARTIAL after two interrupted windows. In the older three-block comparison warm SwiftShader selection increased from 41.40 to 79.35 ms. In ten new blocks it changed from 41.70 to 37.00 ms. Warm entry was 79.95 ms slower, below the 158.50 ms duplicate-control p90. Intel and SwiftShader selection controls were unstable. No speed equivalence, renderer cause or production performance clearance is claimed. This historical issue requires follow-up and does not replace current interaction testing.
