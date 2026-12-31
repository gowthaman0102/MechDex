> **B01 update** - Use the [current API and setup guide](B01.md) and the latest handoff. The text below records the earlier baseline. Its anonymous endpoints and configuration apply only to the historical prototype.

# MechDex | Architecture and delivery plan

**Mechanical Design Excellence** · VEE Technologies AI Hackathon for Engineering Solutions · Sona College of Technology
Internal development record · 23 December 2026 · Phase 1

## 1. Scope and source decisions

PS 02, AI-Powered 3D Model Validation System, remains the sole selected challenge. The core question for a reviewer is which components fail, by how much, under which requirement, and what changed in the corrected revision. The approved abstract stays unchanged.

| Reference examined | Consequence for the build |
| --- | --- |
| MechDex_Prototype_Handoff.md, supplied copy | Preserve the geometry and acceptance fixtures. Make the first comparison survive a restart. Track human review separately. |
| MechDex_Architecture.md | Keep one modular Python application, small bounded synchronous reviews and PostgreSQL. Separate geometry from presentation and any later AI advice. |
| MechDex_Starter.zip | All four existing tests passed before edits. Snapshot history reopens, but source bytes were temporary, indices local to each import and history limited to ten. Canvas had approximate depth sorting. No true ancestry, approvals, paths or AI. |
| AI Problem Statement.docx | The official scope includes interference, access, maintenance, installation and recommendations on large assemblies. Its recommendation sentence ends mid-thought. No specific engineering standard or universal minimum is supplied. The other challenges can reuse the model record. |
| Project_Architecture_General.pdf | The single-page FoodRush diagram offers a sequence from client through computation and storage to feedback. Its payment, delivery, routing, microfrontend and messaging infrastructure have no demonstrated role here. |

The provided examples contain two simplified cylindrical solids. They do not constitute an industrial pump assembly. The 100 mm minimum is user-configurable demonstration data. A passing measurement is insufficient for release.

## 2. Runtime and technical decisions

| Layer | Choice | Reason and boundary |
| --- | --- | --- |
| Interface | React, strict TypeScript, Vite, Tailwind CSS and scoped component styles | Synchronize active model, selected pair, inspector and comparison. Type-check the build. Serve compiled assets and fonts locally. |
| 3D | Three.js with OrbitControls in one React component | Depth-tested orthographic inspection, projected witness markers and explicit WebGL cleanup. React Three Fiber becomes useful with numerous independent manipulators or scene layers. No second rendering abstraction is needed yet. |
| Application | FastAPI, Pydantic request validation, one Uvicorn process | Keep API, static UI and orchestration together. The CAD subprocess bounds a native failure and execution time. It is not a security sandbox. |
| Geometry | CadQuery 2.7 and Open CASCADE via OCP | Keep the starter distance, intersection and tessellation approach. Inspect STEP units and root transfer directly through the reader underlying CadQuery. Use meshes only for display. |
| Persistence | PostgreSQL 16, psycopg 3, parameterized SQL, sequential migrations | Strong links between runs, rules, pairs and revisions. A single commit retains source bytes and evidence together. The 5 MB cap makes bytea practical in place of an extra local file volume. Watch backup and table size. Introduce private object storage with a verified digest and staged writes if retention or sharing demands it. |
| Execution | One calculation at a time in a short-lived process | Preserves the starter's simple Windows path. Results remain readable while a calculation runs. No queue or extra server process to operate until simultaneous users or crash recovery require one. |
| AI | Provider undecided, no network inference in Phase 1 | First establish reviewed rules, access control and reliable data. An AI service failure must leave every numerical finding available. |

### Runtime sequence

```mermaid
flowchart TD
  UI["Review workspace"] --> API["FastAPI upload"]
  API --> Q{"Input accepted?"}
  Q -->|No| F["Explain failure and keep history"]
  Q -->|Yes| CAD["Read STEP and check units"]
  CAD --> C["Measure solid pairs"]
  C --> D{"Evidence complete?"}
  D -->|No| F
  D -->|Yes| V["Check parent and rule"]
  V -->|Stale| F
  V -->|Current| PG["Commit source, run and findings"]
  PG --> R["Review 3D evidence"]
  R --> M["Compare earlier revision"]
  M --> H["Pending engineering review"]
```

Upload time and CAD processing are synchronous. A concurrent CAD request receives HTTP 409. A timed-out job returns 408. Invalid geometry returns 422 and oversize files return 413. A database failure must be reconciled by reopening history. A cached preview reads the sample through the same geometry path and is never inserted automatically. Original files are served through the local revision endpoint, outside the static asset tree.

## 3. Source map

| Location within the package | Responsibility |
| --- | --- |
| README.md, Start-MechDex.cmd, Dockerfile, compose.yaml | Setup and loopback-only local launch. The image consumes the bundled web build. |
| backend/app.py | FastAPI routes, local origin checks, subprocess timeout, upload validation and compatibility endpoints. |
| backend/geometry.py, fixture.py, samples/ | Measurements, import checks, candidate signatures, mesh generation and reproducible STEP cases. |
| backend/store.py, migrations/001_workspace.sql | Atomic save, joins, downloads, migrations and ancestry validation. |
| backend/compare.py | Provisional matching and selected pair transitions. |
| backend/legacy.html, web/ | Original Canvas interface and generated React output. Edit frontend/src for the new interface. |
| frontend/src/main.tsx | Model navigation, upload dialog, history, selected-pair inspector and comparison. |
| frontend/src/Viewer.tsx, domain.ts, style.css | Three.js scene, API types and formatting, responsive design. |
| frontend/package.json, package-lock.json, tsconfig.json, vite.config.ts | Dependency lock, compiler, development proxy and bundle settings. |
| backend/test_core.py, test_api.py, test_matching.py | Original tests plus importer and matching tests. |
| tests/persistence.py, tests/browser.py | PostgreSQL restart verification and Playwright user workflow. |
| docs/ | Architecture, verification and bundled frontend license notices. |

As scope grows, split backend domains into projects, ingestion, validation, motion, rules, review, advice and deliverables packages. Keep one process and relational schema. Move frontend features into corresponding folders when their screens grow. Store shared TypeScript API contracts centrally. Never edit the generated bundle manually.

## 4. PostgreSQL design

The executable definition is in backend/migrations/001_workspace.sql. Startup takes a PostgreSQL advisory transaction lock, verifies recorded checksums and applies pending migrations. Append new numbered SQL files. Existing starter snapshots stay in reviews without invented parents or source files.

```mermaid
erDiagram
  PROJECTS ||--o{ MODELS : contains
  MODELS ||--o{ REVISIONS : tracks
  MODELS ||--o{ RULE_VERSIONS : scopes
  REVISIONS o|--o{ REVISIONS : precedes
  REVISIONS ||--o{ OCCURRENCES : places
  REVISIONS ||--o{ VALIDATION_RUNS : evaluated
  RULE_VERSIONS ||--o{ VALIDATION_RUNS : governs
  VALIDATION_RUNS ||--o{ FINDINGS : records
  OCCURRENCES ||--o{ FINDINGS : left
  OCCURRENCES ||--o{ FINDINGS : right
```

| Table | Evidence and invariants |
| --- | --- |
| projects, models | UUID keys. Names are trimmed and case-sensitive. Model names are unique per project. Names select a workspace and convey no access privilege. |
| revisions | Parent in the same model, sequence number, server timestamp, filename, SHA-256 and immutable-by-API STEP bytes. First parent is null. A lock on the model row protects numbering. |
| rule_versions | Per-model numeric threshold and sequential version. Reuse an identical threshold. A changed threshold receives its own identity. |
| validation_runs | UUID, revision, rule, engine identifier, elapsed CAD milliseconds and pending review state. One completed run per upload in this UI. Separate run identity allows a later rerun feature. |
| occurrences | Unique revision and zero-based ordinal, UUID, geometry signature, source unit, centre, bounding extents, volume and display mesh. UI labels are one-based. |
| findings | One row per evaluated pair, including passes. Two occurrence UUIDs and a run UUID share the same revision through composite keys. Includes status, triage severity, distance, shortfall, volume and two XYZ coordinates. |
| md_migrations, reviews | Migration history and the legacy snapshot table. The legacy viewer remains available at /legacy. |

One connection transaction covers source, model, revision, rule, run, occurrences and pair findings. The service validates the latest parent just before insertion. A repeated request with the same parent, file digest, threshold and engine returns the current head if it matches. Otherwise a stale parent is rejected. This protects against duplicate commits and does not avoid the repeated CAD work. Source records have no edit or deletion endpoint. Database administrators can still alter them. Audit controls and tamper-resistant retention remain future work.

### API surface

| Method and path | Contract |
| --- | --- |
| GET /api/example | Read-only preview measured from the bundled baseline. |
| GET /api/revisions | Persistence flag and newest-first headers for this local workspace. |
| POST /api/revisions | Multipart project, model, file, minimum in mm and optional parent revision UUID. Use the latest UUID for a correction. |
| GET /api/revisions/{id} | One saved review with meshes, pair evidence, rule and run identifiers. |
| GET /api/revisions/{id}/compare/{base} | Earlier revision of the same model only. Returns both revision IDs, matching method, earlier unmatched finding IDs and selected changes. |
| GET /api/revisions/{id}/evidence | Download machine-readable JSON. Includes source digest, occurrence identifiers, evidence coordinates, engine and unchecked areas. Omits mesh arrays and original bytes. |
| GET /api/revisions/{id}/source | Download the original STEP bytes with a server-chosen name. |
| POST /review, GET /history, GET /history/{key} | Starter compatibility only. These snapshots stay outside the versioned workflow. |

## 5. Measurement and comparison policy

1. Accept a file up to 5,000,000 bytes, an extension of STEP or STP, and a finite minimum from 0 to 10,000 mm. Use a 90-second CAD subprocess deadline and a maximum of 60,000 display triangles.
2. Read one supported length unit, set the transfer target to millimetres, transfer roots and validate 2–25 solids. Reject missing, unsupported or mixed reader unit names and loose or shared face counts. Millimetre and metre inputs have regression checks. Other allowed reader names need independent fixtures. STEP metadata, invisible items and all vendor-specific transfer warnings are not fully audited.
3. Measure all n(n−1)/2 pairs using BRepExtrema. Near zero distance compute Boolean intersection volume. A significant overlap takes precedence over contact. A gap within 10⁻⁷ mm is contact if overlap is at most 10⁻⁶ mm³. Otherwise flag a clearance violation when gap + 10⁻⁷ mm is below the minimum. The deficit is max(0, minimum − gap). Volume is not a penetration depth.
4. Hard clashes receive high triage priority, separation violations medium, contact manual review, and clear pairs none. These are prototype sorting defaults, independent of formal safety risk. A contact may still have a positive deficit. Displayed measurements round for readability. JSON retains the raw results.
5. Across revisions, group by rounded volume, area, axis-aligned extents, face and edge descriptors and centred vertex coordinates. Sorting each pair's two signatures tolerates reversed import order. Require one occurrence of each signature on each side. Repeated parts, replacements and rotations can be unmatched. Similar shapes can collide. Treat every inferred match as provisional. Do not identify a part by a changing ordinal.
6. Show the signed delta for a matched pair. Changed rule or engine means Criteria changed. Contact requires review. An earlier issue that now passes identical criteria is Resolved for that pair only. Other states include Still clear, Still open, New issue, Issue changed and Unmatched. Old results remain available.

## 6. Navigation and interaction plan

**Available now** — New model and workspace selector → current revision → 3D inspection and clearance inspector → pair selection and evidence → history → upload correction → earlier-revision comparison. An unsaved example provides a starting point with no fabricated counts. Keep the pending state, units, source and unchecked scope visible. Use labels as well as color. The mobile layout stacks the viewer and inspector.

**Next screens** — Sign-in → project overview and team roles → model library → revision workspace. Under a revision place Components, Findings, Access and installation, Rule assignments, Changes, Reviewer decisions and Reports. Keep the 3D camera and selected occurrence shared across tabs. Support filtering by severity and status and navigating to a witness or obstructed segment. Show missing inputs separately. The project overview should count completed checks, failures, contacts and incomplete checks from runs. Show no pass rate if zero checks have completed.

**Downstream screens** — Approved revision → drawing quality, drawing sheets, quantities and simulation alternatives. Attach source revision and approval to every output. Mark dependent outputs stale after changes. Re-enter validation for every proposed geometry change. The current build has no inactive navigation placeholders.

## 7. Delivery sequence and verification gates

Internal allocation only. These values express development priorities and do not measure progress.

| Focus | Share | Scope |
| --- | ---: | --- |
| PS 02 | 70% | Import, validation, access, rules, evidence, recommendations, revision comparison and reporting |
| PS 01 | 10% | Drawing quality verification |
| PS 03 | 7.5% | Automated drawing generation |
| PS 04 | 7.5% | BOM and BOQ extraction |
| PS 05 | 5% | Structural optimization with simulation |

| Stage | Implementation boundary | Exit test |
| --- | --- | --- |
| 1 · Current | Trusted local upload, normalization, hard clash, separation, numerical evidence, PostgreSQL, viewer, revision history and full recalculation | Reopen the 65 and 110 mm runs after restart. Show the 35 mm deficit, 10 mm spare and +45 mm change. Demonstrate overlap and preserve pending review. |
| 2 · Identity and rule control | Users, memberships and roles before sharing. Preserve STEP assembly hierarchy and source occurrence keys with XDE. Add manual matching for repeated parts and engineer-confirmed component classifications. Introduce rule scope, exclusions, mating permissions, units and standard references. | Exercise two projects, denied reads and writes including downloads, repeated fasteners, reordering and authorised contact. Retain the exact policy applied to every run. |
| 3 · Service and installation | Capture component coordinate frames, direction, travel, tool and maintenance envelopes. For a defined straight translation, compute a continuous swept volume and test obstacles. Show the obstructing part and location. Treat missing inputs as incomplete. | A cover starts clear but its removal sweep intersects a pipe. A separate installation example has free endpoints and a blocked midpoint. Moving the obstruction clears only that tested path. |
| 4 · Review and grounded assistance | Reviewer decisions, audit events, evidence reports and a revision dashboard. Add retrieval from approved versioned rule sources. AI proposes classifications, explanations and corrective options grounded in finding IDs and cited clauses. Record model version, inputs, provenance and reviewer feedback. | Reject unsupported citations and invented measurements. Verify no provider, no rule, stale advice and human rejection. Keep measurements accessible. Never send confidential models to external services without permission. |
| 5 · Scale and repeatability | Compare expanded bounding-box candidates with exhaustive results. Revalidate changed geometry, neighbours and swept regions. Introduce a PostgreSQL job table and worker when concurrent or resumable work becomes necessary. | Compare recall, precision, distance error, time and memory on engineer-labelled assemblies. Test duplicate retries, interrupted jobs, late results and incompatible versions. Retain all-pairs reference results for regression. |
| 6 · Drawing checks and quantities | Start with a vector drawing tied to one revision. Check a known dimension, tolerance and required annotation. Group occurrences by verified part specification. Export quantities and units to CSV. | Detect a seeded mismatch, route uncertain readings for review and reconcile repeated parts with an independent count. Require density and rates before computing mass or cost. |
| 7 · Sheets and simulation | Generate front, top, side and isometric views from approved geometry. Compare two bracket designs using identical documented material, loads, supports and a converged mesh. | Verify scales, hidden lines and dimensions in PDF or DXF. Require qualified review of stress, displacement and assumptions before accepting any alternative. Revalidate the revised geometry. |

### Future persistence and infrastructure

Add users, project_members, component_links, rule_clauses, path_specs, review_decisions, audit_events, recommendation_sources, recommendations, artifacts and simulation_cases as those modules enter development. Scope records by revision or run, attach author and time, and retain archived inputs. Introduce jobs with a unique run/configuration key, lease, retry limit, attempt history and failure reason. Poll job state before considering push notifications. Use PostgreSQL text search first. Add pgvector only after retrieval testing shows a need. Consider Redis and Celery for measured queue pressure, FreeCAD for drawing views, OpenCV and PaddleOCR for scanned inputs, and CalculiX for the bounded structural example. Every supporting failure must leave core validation usable.
