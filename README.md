# MechDex | Mechanical Design Excellence

[Windows setup and engineering scope](docs/SETUP.md)


**PS 02 · AI-Powered 3D Model Validation System**
VEE Technologies AI Hackathon for Engineering Solutions · Sona College of Technology

## Milestone 1 · STEP clearance and revision review

The build measures every pair of imported solids with Open CASCADE. It retains original STEP files, rule versions, viewer meshes and findings in PostgreSQL. A corrected upload triggers a complete recalculation. The viewer can compare the selected pair against an earlier revision.

## B01 - Accounts and project access

Protected API mode is the default. Follow the [Windows setup, role matrix, migration and login-to-upload walkthrough](docs/B01.md). The web interface is still the Phase 1 demo. Use trusted sample files only. No measurement grants engineering approval.

### Run the local demonstration

Use `Local-MechDex.example.ps1 -Demo` (adapted to your isolated demo database ending in `_demo` with `PGPASSFILE` set) or Docker Compose to run the isolated demo on [the loopback demo](http://127.0.0.1:8000). Workstation-specific `Local-MechDex.ps1` and personal passfiles are intentionally excluded from the repository (the tracked `Start-MechDex.cmd` delegates to local `Local-MechDex.ps1` if present or falls back to Docker Compose). Keep the original reviews volume separate.

## Five-minute demonstration

| Step | What to do | What to verify |
| --- | --- | --- |
| 1 | Choose **Save as baseline**, leave 100 mm and click **Validate and save R01**. Alternatively choose **New model**, enter your project and assembly names and upload backend/samples/gap_65.step. | A 65 mm gap fails the rule by 35 mm. |
| 2 | Orbit by dragging, scroll to zoom, use Fit model and expand Measurement evidence. | Blue and orange identify the pair. The dashed line joins closest points. The displayed distance comes from the solids. |
| 3 | Choose **Upload revision**. Under STEP source choose Correction or upload backend/samples/gap_110.step. Keep 100 mm. Save R02. | The gap is 110 mm with 10 mm spare. The comparison shows +45 mm and Resolved. Pending review remains. |
| 4 | Open R01 and R02 from Revision history, download the source with the row icon and export Evidence JSON for the selected revision. Restart the application and reopen both. | Original measurements and evidence are unchanged. |
| 5 | Create a separate model and select Overlap. | Positive overlap volume means a hard clash. Contact without significant volume requires inspection. |

With three or more solids, choose a pair in the inspector and use **Isolate pair**. New uploads always append to the latest revision of the active model. To compare with a different older revision, use the comparison selector. A changed minimum creates or reuses another rule version. Unmatched shapes and changed criteria never count as resolved. If repeating the demonstration, use another model name.

## Development

- **Backend** uses one Uvicorn process. API documentation is at [/docs](http://127.0.0.1:8000/docs). Startup applies numbered SQL migrations. Add a new migration for schema changes.
- **Frontend** uses Node 24 and npm. In frontend run `npm ci` followed by `npm run build`. This replaces backend/web. Restart the backend or rebuild the Docker image. For live editing, leave the backend on port 8000 and run `npm run dev` in frontend. Vite proxies the API and samples.
- **Existing data** from the starter stays unassigned in protected mode. Only demo snapshots appear under /legacy in the isolated demo. The old snapshots cannot recover discarded STEP files or identify revision parents. Re-upload source files for a new comparison.
- **Troubleshooting** Use `docker compose ps` and `docker compose logs web db` to inspect startup. If port 8000 is busy, stop the earlier server. A 409 may mean an active calculation or an outdated parent. Wait for processing to finish and reopen the latest revision. A 422 means the file or input could not be validated. No revision is saved on calculation failure. If a request is interrupted, reopen history before retrying.

Read [architecture and roadmap](docs/ARCHITECTURE.md) and [test instructions and results](docs/VERIFICATION.md) before extending the application.

## B02 backend

See the [B02 guide](docs/B02.md) for component identity, review permissions, versioned policy, run selection and safe upgrades. The existing frontend stays in the isolated demo.


## G01–G03 · Startup diagnostics, explainable AI & corrective intelligence

See [startup diagnostics, explainable AI & G03 corrective intelligence guide](docs/AI_FOUNDATION.md) and [`.env.example`](.env.example). Read-only checks run via `.\.venv\Scripts\python.exe backend/startup_check.py`. Deterministic G03 focused guidance, evaluation worklist prioritization, and revision intelligence routes remain always available offline; runtime AI explanations (`mechdex-explain-v2`) and corrective synthesis (`mechdex-recommend-v3`) are disabled by default (`MECHDEX_AI_ENABLED=false`) and use a configurable loopback-only Ollama adapter (`qwen3:8b`) with server-built evidence catalogs, strict semantic verification, and deterministic fallback across static pair findings, saved path/obstacle checks (`installation`, `removal`, `maintenance`, `tool`), Inspector worklists, and Review revision comparisons.

## Protected application through V03 R2

Use Python 3.12 x64, PostgreSQL 16, Node 24 with npm, Windows PowerShell and current Chrome. Run from the repository root on trusted loopback hosts. Use synthetic STEP inputs for verification.

### First installation

Use a fresh local account and an unused database for each mode. In a dedicated PostgreSQL instance, run these commands as an administrator in psql. Supply a unique secret interactively. Keep the corresponding libpq passfile outside the repository with access restricted to your Windows account.

~~~sql
CREATE ROLE mechdex_dev LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE;
\password mechdex_dev
CREATE DATABASE mechdex_dev OWNER mechdex_dev;
REVOKE CONNECT ON DATABASE mechdex_dev FROM PUBLIC;
GRANT CONNECT ON DATABASE mechdex_dev TO mechdex_dev;
~~~

Set PGPASSFILE to the private passfile and confirm the intended server and port before startup. Change port 5432 below to match the isolated server. Never use a populated installation for tests. In PowerShell, check every native exit code and stop on failure.

~~~powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt -r tests/requirements-release.txt
Push-Location frontend
npm.cmd ci
npm.cmd run check
npm.cmd test
Pop-Location
$env:MECHDEX_MODE = "protected"
$env:DATABASE_URL = "host=127.0.0.1 port=5432 dbname=mechdex_dev user=mechdex_dev"
.\.venv\Scripts\python.exe backend/bootstrap.py create-user operator01
.\.venv\Scripts\python.exe -m uvicorn app:app --app-dir backend --host 127.0.0.1 --port 8001 --no-proxy-headers
~~~

Use a new terminal in frontend and run `npm.cmd run protected`. Open http://127.0.0.1:5174 with the operator account. Keep the protected backend on 8001 and demo on 8000. See [protected setup](docs/B01.md) and [API guide](docs/contracts/FRONTEND.md). Startup applies migrations automatically. Use the environment in this guide in place of any machine-specific helper in earlier guides.

### Verification and demo

From backend run the virtual environment's Python with `export_contract.py --check`. From frontend run `npm.cmd run build:protected -- --outDir ../../.venv/release-final` and `npm.cmd run build -- --outDir ../.venv/release-demo`. These private output paths keep backend/web intact. For a separate demo set MECHDEX_MODE to demo, unset DATABASE_URL, provision a separate owner and database ending in _demo, and set MECHDEX_DEMO_URL to its password-free libpq connection. Start the same loopback command on 8000. The prebuilt demo is included. Docker Compose is an alternative for supported host networking with an external MECHDEX_DEMO_PASSWORD_FILE.

The Windows test harness expects the PG16 distribution with bin, lib and share in .venv/pg16. It verifies the temporary data directory and server version. Use Python from .venv and set MECHDEX_CHROMIUM if Chrome is installed outside the default location. Run `python tests/run_release.py` from the root for a fresh disposable backend and integration sweep (`>= 96` backend tests including `test_g04` and `test_g05` across DXF review drawing generation, bounded ASCII DXF checking, BOM CSV quantities, structural alternatives comparison, security headers, worker error classification, and request-key idempotency, plus `54` frontend Node unit tests and all 14 browser integration modes). Targeted diagnostics accept `--stage`, `--modes`, `--fixtures-dir`, and `--out-dir` (never replacing a full release run). See [setup, VS Code startup, recovery, and backup guide](docs/SETUP.md), [G04 engineering guide](docs/G04.md), [G05 reliability & security guide](docs/G05.md), [G06 UI/UX & 3D workspace guide](docs/G06.md), and [G07 delivery, architecture, AI, and boundaries guide](docs/G07.md). Run `python verify_fixtures.py` from tests/B03_Reference for the independent reference check. Do not regenerate committed STEP files.

The original milestone notes below are historical. Local-only logs, review archives, machine launchers and workstation provisioning instructions in earlier guides stay on the review machine. The setup above supersedes them. Older phase references describe the stage at which they were written.
