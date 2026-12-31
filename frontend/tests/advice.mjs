import test from "node:test";
import assert from "node:assert/strict";
import {
  matchesScope,
  describeStatus,
  fallbackMessage,
} from "../protected/findingAdviceLogic.ts";

const scope = {
  projectId: "p1",
  modelId: "m1",
  revisionId: "r1",
  runId: "run1",
  findingId: "f1",
  bundleId: "b1",
};

const okResponse = {
  advisory_only: true,
  project_id: "p1",
  model_id: "m1",
  revision_id: "r1",
  run_id: "run1",
  finding_id: "f1",
  bundle_id: "b1",
  status: "available",
};

test("matchesScope accepts only exact identity and advisory_only responses", () => {
  assert.equal(matchesScope(okResponse, scope), true);
  assert.equal(
    matchesScope(
      { ...okResponse, bundle_id: null },
      { ...scope, bundleId: undefined }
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
    assert.equal(matchesScope({ ...okResponse, ...patch }, scope), false);
  }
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

test("fallbackMessage provides explicit deterministic-first copy", () => {
  assert.match(fallbackMessage({ status: "disabled" }), /disabled/i);
  assert.match(fallbackMessage({ status: "invalid_output" }), /discarded/i);
  assert.match(fallbackMessage({ status: "timeout" }), /timed out/i);
  assert.match(
    fallbackMessage({ status: "unavailable", reason_code: "ai_busy" }),
    /busy/i
  );
  assert.match(
    fallbackMessage({ status: "unavailable", reason_code: "model_missing" }),
    /missing/i
  );
  assert.match(fallbackMessage({ status: "error" }), /error/i);
});
