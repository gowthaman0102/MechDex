# MechDex backend completion and Chat 2 entry point

**B00 through B04 passed within native scope. 1026.284 seconds for 66 passing tests, zero skipped.** This document covers the bounded PS 02 prototype in the current <checkout> checkout. Keep the accepted abstract, existing frontend and migrations intact. The original ZIP predates the current checkout.

| Checkpoint | Capability | Verification |
| --- | --- | --- |
| B00 | Original demo and API baseline | Initialization (owner-held record), preserved smoke test, isolated Chromium workflow and build |
| B01 | Protected sessions, CSRF, project roles, source restrictions, append-only audit | 26-test milestone (owner-held record), revocation, scoped role matrix and direct download tests |
| B02 | STEP occurrence identity, classifications, versioned rules, mappings, exact static runs | 38-test milestone (owner-held record), T02 and T03 distinguish geometry and policy |
| B03 | Service and tool envelopes, linear removal and installation, frame and obstacle evidence | 49-test milestone (owner-held record), reproduced 49 tests in 170.368 s with all ten reference fixtures through protected API and PostgreSQL |
| B04 | Automatic correction, immutable bundles, decisions, dashboard, pinned HTML and disabled advice | Execution (owner-held record), acceptance matrix (owner-held record), review summary (owner-held record) |

## Reproduce on this machine

Windows PowerShell, Python 3.12.10, FastAPI 0.141.1, psycopg 3.3.11, PostgreSQL 16.16, CadQuery 2.7.0, cadquery-ocp 7.8.1.1.post1 and Ruff 0.17.8. Existing demo exercised with Chromium 159.0.8154.113. Existing UI built with Node 24.13.1, npm 11.8.0 and Vite 7.3.8. No installation required for this run. Use [B01 provisioning](../B01.md) if the local private configuration is unavailable.

Only run discovery with the provisioned disposable test and upgrade targets. Verify their identities before writing. Leave optional evidence variables unset for ordinary regression. To retain new captures, create fresh empty directories before setting B03_EVIDENCE and B04_EVIDENCE. Preserve this execution's artifacts.

~~~powershell
Set-Location <checkout>
. .\Local-MechDex.ps1 -Tests
$env:OPENBLAS_NUM_THREADS = '1'
Set-Location backend
..\.venv\Scripts\python.exe -c "import os,store; dbs=[store.connect(os.environ[k]) for k in ('MECHDEX_TEST_URL','MECHDEX_UPGRADE_URL')]; assert [(d.info.dbname,d.info.port,d.info.server_version//10000) for d in dbs]==[('mdx_test',55489,16),('mdx_upgrade',55489,16)]; print('Disposable targets confirmed')"
if ($LASTEXITCODE) { throw 'Unexpected targets' }
..\.venv\Scripts\python.exe export_contract.py --check
if ($LASTEXITCODE) { throw 'Schema drift' }
..\.venv\Scripts\python.exe -m unittest -v
if ($LASTEXITCODE) { throw 'Regression failure' }
Set-Location ..
~~~

For protected local development open a fresh PowerShell at the checkout root. Check the target and back up valued data before starting. Startup verifies old digests and applies forward migrations 008 and 009. The development database was outside the rehearsal. See [migration and recovery](../B04.md) before upgrade. The native test cluster uses port 55489. No Docker daemon is needed.

~~~powershell
Set-Location <checkout>
. .\Local-MechDex.ps1
.\.venv\Scripts\python.exe -m uvicorn app:app --app-dir backend --host 127.0.0.1 --port 8001 --no-proxy-headers
~~~

## First frontend integration

Read [FRONTEND](../contracts/FRONTEND.md) and [OpenAPI](../contracts/openapi.json) together. Follow [F01 through F04](../../codex/prompts/02_Frontend.md) in a new chat. Start with same-origin protected login, session restoration, logout and project scope. Port 8000 is the isolated demo target of the existing proxy. Forward protected /api to port 8001 with the original browser Host and Origin. Never mix demo data with authenticated records.

Use the accepted upload revision ID to fetch validation status. Retain project, model, revision, bundle, static run, motion and decision version. Display missing bindings, stale snapshots and partial calculations explicitly. Use the bundle endpoints for review and export. Legacy revision responses retain original run defaults. Handle 409 by reloading and reconciling the intended operation. A binary pass percentage excludes review and incomplete checks. Only designated project and model reviewers may decide. Approval applies to the recorded scope and never authorizes fabrication.

## Limits

Synchronous, bounded CAD workers, full snapshots and unpaginated engineering collections limit scale. Persistent STEP identity is exporter dependent. Generic targets may need mapping confirmation. Arbitrary rotations and multistage motion remain unsupported. No automated approval, external credential verification or inference provider. Real AI is outside this checkpoint. Compose syntax passed. Docker runtime unavailable. External TLS, arbitrary vendors, production loads and certification remain unverified. No protected frontend has been built.
