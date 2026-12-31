import test from "node:test";
import assert from "node:assert/strict";
import {
  buildExplainRequest,
  describeStatus,
  deterministicSummaryLines,
  fallbackMessage,
  matchesScope,
  scopeIdentity,
} from "../protected/findingAdviceLogic.ts";

const staticScope = {
  kind: "static",
  projectId: "p1",
  modelId: "m1",
  revisionId: "r1",
  runId: "run1",
  findingId: "f1",
  bundleId: "b1",
};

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

const okStaticResponse = {
  advisory_only: true,
  project_id: "p1",
  model_id: "m1",
  revision_id: "r1",
  run_id: "run1",
  finding_id: "f1",
  bundle_id: "b1",
  status: "available",
  deterministic: {
    check_type: "static_pair_clearance",
    status: "clear",
    outcome: "pass",
    severity: "none",
    geometric: "separated",
    gap_mm: 65,
    required_minimum_mm: 60,
    deficit_mm: 0,
    spare_mm: 5,
    overlap_mm3: 0,
    basis: "project precedence",
  },
  provenance: { verified: true },
};

const okPathResponse = {
  advisory_only: true,
  project_id: "p1",
  model_id: "m1",
  revision_id: "r1",
  run_id: "run1",
  spec_id: "s1",
  result_id: "res1",
  obstacle_id: "obs1",
  bundle_id: "b1",
  status: "available",
  deterministic: {
    check_type: "saved_path_check",
    kind: "installation",
    subject_scope: "obstacle",
    envelope_mode: "moving_occurrence",
    frame: "world",
    trajectory: "linear",
    travel_mm: 200,
    whole_path_outcome: "blocked",
    retryable: false,
    selected_role: "obstacle",
    selected_geometric: "separated",
    selected_outcome: "clear",
    minimum_gap_mm: 25,
    required_minimum_mm: 10,
    deficit_mm: 0,
    spare_mm: 15,
    swept_overlap_mm3: 0,
    contact_tolerance_mm: 1e-7,
    volume_tolerance_mm3: 1e-6,
    obstacle_count: 2,
    blocked_count: 1,
    review_count: 0,
    incomplete_count: 0,
    clear_count: 1,
  },
  provenance: { verified: true },
};

test("matchesScope accepts only exact static and path identities and advisory_only responses", () => {
  assert.equal(matchesScope(okStaticResponse, staticScope), true);
  assert.equal(
    matchesScope(
      { ...okStaticResponse, bundle_id: null },
      { ...staticScope, bundleId: undefined }
    ),
    true
  );
  assert.equal(matchesScope(okPathResponse, pathScope), true);
  assert.equal(
    matchesScope(
      { ...okPathResponse, obstacle_id: null, bundle_id: null },
      { ...pathScope, obstacleId: undefined, bundleId: undefined }
    ),
    true
  );
  for (const patch of [
    { project_id: "p2" },
    { model_id: "m2" },
    { revision_id: "r2" },
    { run_id: "run2" },
    { finding_id: "f2" },
    { bundle_id: "b2" },
    { bundle_id: null },
    { advisory_only: false },
  ]) {
    assert.equal(
      matchesScope({ ...okStaticResponse, ...patch }, staticScope),
      false
    );
  }
  for (const patch of [
    { spec_id: "s2" },
    { result_id: "res2" },
    { obstacle_id: "obs2" },
    { obstacle_id: null },
    { bundle_id: "b2" },
  ]) {
    assert.equal(
      matchesScope({ ...okPathResponse, ...patch }, pathScope),
      false
    );
  }
  assert.equal(matchesScope(okStaticResponse, pathScope), false);
  assert.equal(matchesScope(okPathResponse, staticScope), false);
  assert.notEqual(
    scopeIdentity(pathScope),
    scopeIdentity({ ...pathScope, obstacleId: "obs2" })
  );
});

test("buildExplainRequest encodes static and path explain endpoints accurately", () => {
  const sReq = buildExplainRequest(staticScope);
  assert.equal(
    sReq.path,
    "/api/projects/p1/revisions/r1/runs/run1/findings/f1/explain"
  );
  assert.deepEqual(sReq.body, { bundle_id: "b1" });

  const pReq = buildExplainRequest(pathScope);
  assert.equal(
    pReq.path,
    "/api/projects/p1/revisions/r1/path-results/res1/explain"
  );
  assert.deepEqual(pReq.body, { bundle_id: "b1", obstacle_id: "obs1" });
});

test("describeStatus maps server AI states safely", () => {
  assert.equal(describeStatus(null).canRequest, false);
  assert.equal(describeStatus(null).state, "checking");
  assert.equal(
    describeStatus({ enabled: true, status: "ready", model: "qwen3:8b" })
      .canRequest,
    true
  );
  assert.equal(
    describeStatus({ enabled: false, status: "disabled" }).state,
    "disabled"
  );
  assert.equal(
    describeStatus({ enabled: false, status: "invalid_config" }).canRequest,
    false
  );
  assert.match(
    describeStatus({
      enabled: true,
      status: "unavailable",
      reason_code: "model_missing",
    }).note,
    /not installed/
  );
});

test("fallbackMessage and deterministicSummaryLines keep deterministic evidence distinct", () => {
  assert.match(
    fallbackMessage({ ...okStaticResponse, status: "disabled" }),
    /disabled/i
  );
  assert.match(
    fallbackMessage({ ...okStaticResponse, status: "invalid_output" }),
    /discarded/i
  );
  assert.match(
    fallbackMessage({ ...okStaticResponse, status: "timeout" }),
    /timed out/i
  );
  assert.match(
    fallbackMessage({
      ...okPathResponse,
      status: "insufficient_evidence",
      reason_code: "unsupported_path_spec",
    }),
    /unsupported trajectory/i
  );
  assert.match(
    fallbackMessage({
      ...okPathResponse,
      status: "insufficient_evidence",
      reason_code: "failed_to_compute_retryable",
    }),
    /retried/i
  );
  const pathLines = deterministicSummaryLines(okPathResponse);
  assert.ok(pathLines.some((l) => /Whole path.*blocked/.test(l)));
  assert.ok(pathLines.some((l) => /Selected obstacle: clear/.test(l)));
  assert.ok(pathLines.some((l) => /Spare: 15 mm/.test(l)));
});
