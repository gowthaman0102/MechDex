import test from "node:test";
import assert from "node:assert/strict";
import {
  actionCategoryLabel,
  actionDisplayLabel,
  assessmentBadgeLabel,
  criteriaChangeLabel,
  deltaCardMatchesFilter,
  focusBandLabel,
  formatIntelligenceDisplayText,
  g03StatusSummary,
  intelligenceQuery,
  intelligenceScopeKey,
  passiveLoadError,
  pathRouteChangeLabel,
  priorityMetricLabel,
  recommendationScopeKey,
  recommendationTargets,
  verificationBadgeLabel,
  worklistScopeKey,
} from "../protected/recommendLogic.ts";

test("recommendationTargets builds static and path recommendation endpoints cleanly", () => {
  const staticScope = {
    kind: "static",
    projectId: "p1",
    modelId: "m1",
    revisionId: "r1",
    runId: "run1",
    findingId: "f1",
    bundleId: "b1",
  };
  const st = recommendationTargets(staticScope);
  assert.equal(
    st.getPath,
    "/api/projects/p1/revisions/r1/runs/run1/findings/f1/recommendations"
  );
  assert.deepEqual(st.getQuery, { bundle_id: "b1" });
  assert.equal(
    st.getUrl,
    "/api/projects/p1/revisions/r1/runs/run1/findings/f1/recommendations?bundle_id=b1"
  );
  assert.equal(
    st.postOp,
    "POST /api/projects/{project}/revisions/{key}/runs/{run}/findings/{finding}/recommend"
  );
  assert.deepEqual(st.postBody, { bundle_id: "b1" });

  const pathScope = {
    kind: "path",
    projectId: "p1",
    modelId: "m1",
    revisionId: "r1",
    runId: "run1",
    specId: "s1",
    resultId: "res1",
    obstacleId: "obs1",
    bundleId: "b1",
  };
  const pt = recommendationTargets(pathScope);
  assert.equal(
    pt.getPath,
    "/api/projects/p1/revisions/r1/path-results/res1/recommendations"
  );
  assert.deepEqual(pt.getQuery, { bundle_id: "b1", obstacle_id: "obs1" });
  assert.equal(
    pt.getUrl,
    "/api/projects/p1/revisions/r1/path-results/res1/recommendations?bundle_id=b1&obstacle_id=obs1"
  );
  assert.deepEqual(pt.postBody, { bundle_id: "b1", obstacle_id: "obs1" });
});

test("scope keys isolate bundle, obstacle, worklist, and comparison switching", () => {
  const k1 = recommendationScopeKey({
    kind: "path",
    projectId: "p1",
    modelId: "m1",
    revisionId: "r1",
    runId: "run1",
    specId: "s1",
    resultId: "res1",
    obstacleId: "obs1",
    bundleId: "b1",
  });
  const k2 = recommendationScopeKey({
    kind: "path",
    projectId: "p1",
    modelId: "m1",
    revisionId: "r1",
    runId: "run1",
    specId: "s1",
    resultId: "res1",
    obstacleId: "obs2",
    bundleId: "b1",
  });
  assert.notEqual(k1, k2);
  assert.notEqual(
    worklistScopeKey("p1", "r1", "run1", "b1"),
    worklistScopeKey("p1", "r1", "run1", null)
  );
  assert.notEqual(
    intelligenceScopeKey("p1", "r2", "run2", "r1", "run1", "b2", "b1"),
    intelligenceScopeKey("p1", "r2", "run2", "r1", "run1", "b3", "b1")
  );
});

test("priorityMetricLabel separates clash mm3 volume from clearance mm deficit", () => {
  assert.equal(
    priorityMetricLabel({
      metric_family: "overlap_mm3",
      metric_value: 14.5,
    }),
    "14.5 mm³ clash overlap"
  );
  assert.equal(
    priorityMetricLabel({
      metric_family: "deficit_mm",
      metric_value: 3.25,
    }),
    "3.25 mm shortfall"
  );
  assert.equal(
    priorityMetricLabel({
      metric_family: "missing_evidence",
      metric_value: null,
    }),
    "Incomplete or uncomputed evidence"
  );
});

test("g03StatusSummary preserves clear deterministic fallback messages", () => {
  assert.match(g03StatusSummary("disabled"), /deterministic fallback/i);
  assert.match(
    g03StatusSummary("invalid_output", "fabricated_direction_or_depth"),
    /rejected.*fabricated_direction_or_depth/i
  );
  assert.match(
    g03StatusSummary("insufficient_evidence", "unsupported_path_spec"),
    /skipped.*unsupported_path_spec/i
  );
});

test("verification badges and delta filters separate policy/provisional/dropped from verified fix", () => {
  assert.equal(
    verificationBadgeLabel("criteria_changed_pass"),
    "Criteria changed — not physical fix"
  );
  assert.equal(
    verificationBadgeLabel("dropped_or_unmatched_before"),
    "Dropped — never verified fixed"
  );
  assert.equal(
    assessmentBadgeLabel({
      subject_id: "s1",
      overall_assessment: "criteria_or_context_only",
      headline: "h",
    }),
    "Criteria / context changed only"
  );
  assert.equal(
    deltaCardMatchesFilter(
      { verification_status: "criteria_changed_pass" },
      "policy_or_provisional"
    ),
    true
  );
  assert.equal(
    deltaCardMatchesFilter(
      { verification_status: "criteria_changed_pass" },
      "resolved"
    ),
    false
  );
  assert.deepEqual(
    intelligenceQuery({
      baseRunId: "run0",
      bundleId: "b2",
      baseBundleId: "b1",
      mappingVersion: 3,
    }),
    {
      base_run_id: "run0",
      bundle_id: "b2",
      base_bundle_id: "b1",
      mapping_version: "3",
    }
  );
});

test("passiveLoadError isolates background 401/403 without losing fallback", () => {
  const err401 = Object.assign(new Error("Session expired"), { status: 401 });
  const err404 = Object.assign(
    new Error("Unavailable or outside your access"),
    {
      status: 404,
    }
  );
  assert.match(
    passiveLoadError(err401, "Fallback"),
    /Access check unavailable/i
  );
  assert.equal(
    passiveLoadError(err404, "Fallback"),
    "Unavailable or outside your access"
  );
  assert.equal(passiveLoadError(new Error("Plain"), "Fallback"), "Fallback");
});

test("G07-R1 replaces internal AI action, focus band, and comparison identifiers with readable labels", () => {
  assert.equal(
    actionDisplayLabel("act_inspect_stroke_interval"),
    "Inspect the installation path"
  );
  assert.equal(
    actionDisplayLabel("act_investigate_clearance_layout"),
    "Investigate clearance and layout"
  );
  assert.equal(actionCategoryLabel("geometry_layout"), "Geometry & layout");
  assert.equal(
    focusBandLabel("urgent_blockers"),
    "Critical issues requiring attention"
  );
  assert.equal(
    pathRouteChangeLabel("installation", false),
    "Installation path unchanged"
  );
  assert.equal(criteriaChangeLabel(false), "Validation criteria unchanged");
  assert.equal(
    formatIntelligenceDisplayText(
      "installation path (verified_resolution): Min gap delta 10 mm; swept volume delta -2000 mm³; route changed=False; criteria changed=False.",
      "installation"
    ),
    "Installation path (Verified resolution): Min gap delta 10 mm; swept volume delta -2000 mm³; Installation path unchanged; Validation criteria unchanged."
  );
  assert.equal(
    formatIntelligenceDisplayText(
      "Solid 01 / Solid 02 (still_clear): Physical gap delta: 0.622577 mm (80 → 80.6226); overlap delta: 0 mm³; required minimum delta: 0 mm (50 → 50 mm)."
    ),
    "Solid 01 / Solid 02 (Still clear): Physical gap delta: 0.623 mm (80 → 80.623); overlap delta: 0 mm³; required minimum delta: 0 mm (50 → 50 mm)."
  );
});
