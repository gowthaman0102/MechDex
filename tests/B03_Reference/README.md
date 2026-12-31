# B03 reference cases

These ten small, synthetic STEP assemblies exercise four distinct checks. They are reference inputs for automated tests. They are separate from the application and contain no project data. Each file contains two solids. The input poses and service volumes are defined in cases.json. STEP geometry alone does not specify motion or prove accessibility.

## Use

Extract the archive into a scratch directory. From the extracted B03_Reference directory, use the project's Python environment with CadQuery 2.7 and OCP installed and run `python verify_fixtures.py`. The default command reads the STEP files and compares reference geometry against analytical expectations. The optional `--build` flag regenerates these samples and manifests in that directory. Regeneration can change STEP header timestamps and digests. Keep the original fixtures for repeatable comparisons.

Use cases.json for test setup and reference_measurements.json for diagnostic numbers. Resolve fixture solids using the declared geometry and centroid checks in test code only. In application calls, use the actual revision-local occurrence UUIDs returned by MechDex. The target and obstruction centroids only distinguish these deliberately simple fixtures. Do not promote centroids to persistent component identity.

## Conventions

- Lengths use mm and volumes use mm³. A direction is dimensionless. All fixture vectors are in world coordinates. The nonmoving solid is the only obstacle for each specified check.
- Installation STEP files contain the moving part at the final pose. Subtract 200 mm along X to obtain its start. Translate along +X for 200 mm. Removal STEP files contain the moving cover at its starting pose. Its travel is 90 mm along +X.
- Each static service or tool envelope attaches to the reference cube's +X face. The declared attachment is exempt for that envelope evaluation only. Do not exclude nearby obstacles or change ordinary static CAD clash checks.
- For these examples the geometric check uses zero required extra margin. Contact is a separate condition subject to the configured policy. For positive clearance tests apply a separate, explicit policy. Do not use an assumed 100 mm path margin.
- The field swept_overlap_mm3 means the common volume between the entire occupied envelope and the obstacle. For service and tool cases the envelope is stationary. This volume is neither maximum instantaneous penetration nor duration. The checker uses explicit analytical envelope shapes and exact-solid Boolean operations. It does not contain a general sweep solver.
- Analytical interval bounds describe first and last geometric contact before numerical tolerance. The open interval indicates positive volume. Test tolerances should be stated. Never infer first impact from a swept shape's arbitrary witness.

| File stem | Expected geometric condition | Analytical check |
| --- | --- | --- |
| install_blocked | Blocked | Both endpoints have 80 mm gap. Contact at 80 and 120 mm of travel. Overlap strictly between them. |
| install_corrected | Clear | Moving box reaches y = 20. Obstacle starts at y = 30. Minimum path gap is 10 mm. |
| install_tangent | Contact | Shared boundary at y = 20. Zero common volume. |
| install_narrow | Blocked | Positive overlap for 72.125 < travel < 73.375 mm. Testing only every 5 mm misses it. |
| remove_blocked | Blocked | 65 mm initial separation. First contact at 65 mm on a 90 mm axial stroke. |
| remove_clear | Clear | 110 mm initial separation. Minimum gap is 20 mm after the stroke. |
| service_blocked | Blocked | Service box intersects the obstruction by 120 mm³. |
| service_clear | Clear | Service box clears the obstacle by 6 mm. |
| tool_blocked | Blocked | Cylindrical tool volume intersects the obstacle. |
| tool_clear | Clear | Minimum tool gap is 11 mm. |

Do not read the expected outcomes into application logic. Generate additional rotated-frame, missing-input, oblique or unsupported-path, unit, tolerance, retry and authorization cases in the B03 suite. Test through the production calculation and persistence paths independently of this script.
