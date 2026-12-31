> **B01 update** - Use the [current API and setup guide](B01.md) and the latest handoff. The text below records the earlier baseline. Its anonymous endpoints and configuration apply only to the historical prototype.

# Verification record · 23 December 2026

Linux x86-64 · Python 3.12.16 · CadQuery 2.7.0 · cadquery-ocp 7.8.1.1.post1 · FastAPI 0.141.1 · psycopg 3.3.11 · PostgreSQL 16.2 · Node 24.24.0 · Playwright 1.62 · Chromium 158.0.8127.0

## Results

| Check | Result |
| --- | --- |
| Original archive, extracted separately | Original four tests passed before edits. The starter's 65 mm legacy review was separately saved to PostgreSQL and reopened from a fresh Python process after a database restart. |
| Final backend | All 11 unittest methods passed. The original fixture generator, tests and example files are unchanged. Includes overlap, exact contact, below minimum, equality at 100 mm, above minimum, bad threshold, HTTP file checks, metre normalization, loose face rejection, reordered and ambiguous matches, criteria changes and scope checks. |
| Clean frontend | npm ci followed by npm run build passed, including strict TypeScript compilation. Generated files are bundled under backend/web. |
| Database workflow | A fresh PostgreSQL server accepted two linked revisions. A duplicate retry returned the current revision. A stale parent, wrong-model comparison, backwards comparison, blank project, negative minimum and oversize file were rejected. |
| Restart | The write process exited. PostgreSQL was stopped and restarted with the same data directory. A new application process ran migrations again, loaded both full results and verified exact equality including viewer meshes and IDs. It compared the original file bytes and digest, checked the evidence export and confirmed both were pending review. |
| Real browser | Playwright opened the built app via Uvicorn, recovered from an invalid upload, uploaded both local STEP files, checked dimensions and the comparison, exercised drag, wheel, fit, history, refresh and evidence download. A third STEP with three solids exercised a 90 mm changed rule, unmatched evidence, pair selection, isolation and restore. No uncaught page errors. |
| Small viewport | 390 × 844 Chromium layout checked without horizontal page overflow. Mobile device performance has not been tested. |

### Measured outcomes

| Input | Selected rule | Result |
| --- | ---: | --- |
| gap_65.step | 100 mm | 65 mm gap, 35 mm deficit, clearance violation |
| gap_110.step | 100 mm | 110 mm gap, 10 mm spare, gap increased 45 mm, matching issue resolved |
| gap_-5.step | 100 mm | 0 mm separation, 10,228.053568721196 mm³ intersection, hard clash |
| Generated contact and equality cases | 100 mm | Contact routed to review. Exact equality passed. |
| Metre-labelled variant of the baseline coordinates | 100 mm | 65 metre input separation imported as 65,000 mm |

The baseline points were approximately (18, 60, 0) and (83, 60, 0) mm. The second witness moved to (128, 60, 0) mm in the correction. Closest points on parallel or symmetric surfaces may be non-unique.

### Reproduce

Run these commands from the extracted root with the Python environment in README.md activated. The database suite writes a uniquely named project to the database selected by MECHDEX_TEST_URL. Use a disposable test database and an unused state filename. The state file contains only these test models and their measured records.

```powershell
cd backend
python -m unittest -v
cd ../frontend
npm ci
npm run build
cd ..
$env:MECHDEX_TEST_URL = Read-Host "Isolated PostgreSQL test URL"
python tests/persistence.py write test-state.json
```

Restart that test server while preserving its data directory. In verification the PostgreSQL operation was `pg_ctl restart -m fast` with PGDATA pointing to the dedicated test cluster. Then run the read phase in the same shell.

```powershell
python tests/persistence.py read test-state.json
```

For browser testing, run a separate local MechDex instance on port 8000 with a disposable database. The browser test creates three revisions under a new project. Install the optional test dependencies in the activated environment.

```powershell
python -m pip install playwright
python -m playwright install chromium
python tests/browser.py
```

MECHDEX_TEST_BASE can specify a different local port. MECHDEX_CHROMIUM can point to a compatible Chromium executable. The default browser download was unavailable in the verification environment, so the run used a packaged Chromium executable with software WebGL. Initial screenshot and interaction attempts stalled under GPU compositing. Disabling GPU compositing in the test launcher fixed this while preserving WebGL. The invalid file intentionally yields one HTTP 422. The test client issued a Starlette deprecation warning for httpx. npm reported an esbuild install-script warning. Both builds and tests succeeded with these warnings.

### Boundaries

Windows, Edge, native GPU drivers, Docker Desktop, the container image build and the Compose startup path have not been executed here. The packaged launch files are provided for local verification. The PostgreSQL test used an actual server started from locally installed PostgreSQL binaries. The integration suite did not simulate service crashes mid-commit. Legacy data migration from a populated production instance, larger assemblies, vendor-specific CAD semantics, mixed-unit imports, automated approval, authentication, motion checks, AI quality and the supporting applications are outside the verified scope.
