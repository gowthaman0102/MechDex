import { test } from "node:test";
import assert from "node:assert/strict";
import {
  exactEvaluation,
  findingTitle,
  cursor,
  countLabel,
  checkKindLabel,
  checkStateLabel,
  inspectorCheckSummary,
  reviewStatusLabel,
  reviewSummaryText,
  scopeNote,
  pairVerdict,
  resultAge,
  previewDistance,
} from "../protected/designScope.ts";
const row = { project_id: "a", model_id: "b", id: "r1" };
const header = { ...row, revision_id: "r1", id: "new" };
const status = { latest: "new", history: [header, { ...header, id: "old" }] };
test("Use the exact server evaluation independently of ordering", () => {
  assert.equal(exactEvaluation(status, row), header);
  assert.equal(
    exactEvaluation({ ...status, history: status.history.toReversed() }, row),
    header
  );
});
test("Do not infer identity from a filename, position or missing pointer", () => {
  for (const key of Object.keys(row))
    assert.equal(
      exactEvaluation(status, { ...row, [key]: "other" }),
      undefined
    );
  assert.equal(exactEvaluation({ ...status, latest: null }, row), undefined);
  assert.equal(
    exactEvaluation({ ...status, history: [header, header] }, row),
    undefined
  );
});
test("Incompleteness cannot become a clear result", () => {
  assert.equal(
    findingTitle({ status: "clear", evaluation: { outcome: "incomplete" } }),
    "Incomplete check"
  );
  assert.equal(
    new Set(
      ["clash", "clearance", "contact", "clear", "incomplete"].map((status) =>
        findingTitle({ status })
      )
    ).size,
    5
  );
});
test("Preview cursor resumes and stops at the real saved travel", () => {
  assert.equal(cursor(72.125, 200, 0), 72.125);
  assert.equal(cursor(72.125, 200, 31.25), 73.375);
  assert.equal(cursor(12, 90, 5000), 90);
  assert.equal(cursor(0, 200, 2500), 100);
});

test("Distinguish an empty selection, review, incomplete and limited scope", () => {
  const totals = { checks: 1, states: {}, complete: false };
  assert.equal(countLabel(1, "model"), "1 model");
  assert.equal(countLabel(0, "version"), "0 versions");
  assert.match(scopeNote({ ...totals, checks: 0 }), /No checks/);
  assert.match(scopeNote(totals), /limited/);
  assert.match(scopeNote({ ...totals, states: { review: 1 } }), /review/);
  for (const key of ["incomplete", "unsupported", "failed_to_compute"])
    assert.match(
      scopeNote({ ...totals, states: { [key]: 1 } }),
      /incomplete|unsupported|could not/
    );
});
test("Saved pair shortfall, spare and rule change stay distinct", () => {
  const pair = (gap, minimum_mm, status, deficit, outcome) => ({
    status,
    gap,
    deficit,
    evaluation: { rule: { minimum_mm }, outcome },
  });
  assert.match(
    pairVerdict(pair(65, 100, "clearance", 35, "fail")),
    /35 mm too small/
  );
  assert.match(
    pairVerdict(pair(110, 100, "clear", 0, "pass")),
    /10 mm to spare/
  );
  assert.match(pairVerdict(pair(65, 60, "clear", 0, "pass")), /5 mm to spare/);
  assert.doesNotMatch(
    pairVerdict(pair(65, 100, "clearance", null, "fail")),
    /35/
  );
});
test("No inferred approval, overlap distance or unsupported outcome", () => {
  for (const [status, rx] of [
    ["contact", /touch/],
    ["clash", /overlap/],
    ["incomplete", /Incomplete/],
    ["other", /unavailable/],
  ])
    assert.match(pairVerdict({ status, gap: 0 }), rx);
  for (const outcome of ["review", "incomplete", "unknown"])
    assert.doesNotMatch(
      pairVerdict({
        status: "clear",
        gap: 45,
        evaluation: { outcome, rule: { minimum_mm: 10 } },
      }),
      /spare|Clear|approved/
    );
});
test("Age and freshness apply to the selected version and exact record", () => {
  const older = { ...header, id: "old", configuration: "original" };
  const state = {
    ...status,
    head: true,
    stale: false,
    history: [header, older],
    configuration: "current",
  };
  assert.equal(resultAge(state, header), "Latest results");
  assert.match(
    resultAge({ ...state, head: false }, header),
    /Latest results · Older design/
  );
  assert.match(resultAge({ ...state, stale: true }, header), /need rechecking/);
  assert.match(
    resultAge(state, older),
    /Earlier results · Results need rechecking/
  );
  for (const patch of [
    { revision_id: "moved" },
    { model_id: "wrong" },
    { run_id: "other" },
    { id: "unknown" },
  ])
    assert.match(resultAge(state, { ...header, ...patch }), /unavailable/);
  assert.match(resultAge(null, header), /unavailable/);
  assert.match(resultAge({ ...state, latest: null }, header), /unavailable/);
});
test("Illustrative travel is labelled without quantizing seek values", () => {
  assert.equal(previewDistance(99.22799999999988), "≈ 99.228 mm");
  for (const v of [0, 72.125, 73.375, 80, 120, 200])
    assert.equal(previewDistance(v), v + " mm");
  assert.notEqual(previewDistance(0.000000001), "0 mm");
});
test("Review summary covers zero, one and many counts and separates unrequested checks and approval", () => {
  assert.deepEqual(reviewStatusLabel([], 0), {
    tone: "warn",
    label: "! No checks requested",
  });
  assert.equal(
    reviewSummaryText([], 0, 0, 0),
    "0 checks · 0 static pairs · 0 obstacle rows · No pass or fail results yet · incomplete or review required"
  );

  const onePass = [{ state: "passed" }];
  assert.deepEqual(reviewStatusLabel(onePass, 2), {
    tone: "clear",
    label: "✓ Requested checks passed · unrequested remain",
  });
  assert.equal(
    reviewSummaryText(onePass, 1, 1, 2),
    "1 check · 1 static pair · 1 obstacle row · 1 of 1 passed · all requested checks ran · unrequested checks remain"
  );
  assert.deepEqual(reviewStatusLabel(onePass, 0), {
    tone: "clear",
    label: "✓ Requested checks passed · review separate",
  });
  assert.equal(
    reviewSummaryText(onePass, 1, 0, 0),
    "1 check · 1 static pair · 0 obstacle rows · 1 of 1 passed · all requested checks ran · review separate"
  );

  const mixed = [{ state: "passed" }, { state: "incomplete" }];
  assert.deepEqual(reviewStatusLabel(mixed, 1), {
    tone: "warn",
    label: "! Review required",
  });
  assert.equal(
    reviewSummaryText(mixed, 2, 3, 1),
    "2 checks · 2 static pairs · 3 obstacle rows · 1 of 1 passed · incomplete or review required"
  );

  const failed = [{ state: "passed" }, { state: "failed" }];
  assert.deepEqual(reviewStatusLabel(failed, 0), {
    tone: "blocked",
    label: "× Failed checks",
  });
});

test("G07-R1 inspectorCheckSummary separates bundle results from static-only scope without falsely marking installation unchecked", () => {
  assert.equal(checkStateLabel("passed"), "Evaluated and passed");
  assert.equal(checkStateLabel("failed"), "Evaluated and failed");
  assert.equal(checkStateLabel("not_requested"), "Not requested");
  assert.equal(checkStateLabel("incomplete"), "Incomplete");
  assert.equal(checkStateLabel("unsupported"), "Unsupported");
  assert.equal(checkStateLabel("failed_to_compute"), "Unable to calculate");
  assert.equal(checkStateLabel("review"), "Pending review");
  assert.equal(checkKindLabel("installation"), "Installation");

  const blockedBundle = {
    id: "b1",
    snapshot: {
      checks: [
        { kind: "static", required: true, state: "passed", reason: null },
        {
          kind: "installation",
          required: true,
          state: "failed",
          reason: "Target sweeps across an obstacle.",
        },
      ],
      not_requested: ["maintenance", "tool", "removal"],
    },
  };
  const blockedSummary = inspectorCheckSummary({
    bundle: blockedBundle,
    status: { not_requested: ["maintenance", "tool", "removal"] },
    staticPairCount: 1,
    staticUnchecked: [
      "Maintenance access",
      "Tool access",
      "Removal path",
      "Installation",
    ],
  });
  assert.equal(blockedSummary.scopeMode, "bundle");
  assert.doesNotMatch(blockedSummary.checksHeadingSummary, /Unchecked/i);
  assert.doesNotMatch(blockedSummary.dockSummary, /unchecked/i);
  assert.match(
    blockedSummary.checksHeadingSummary,
    /1 evaluated and failed, 1 evaluated and passed/
  );
  assert.deepEqual(blockedSummary.notRequestedLabels, [
    "Maintenance access",
    "Tool access",
    "Removal path",
  ]);
  assert.equal(
    blockedSummary.bundleChecks[1].stateLabel,
    "Evaluated and failed"
  );

  const clearedBundle = {
    id: "b2",
    snapshot: {
      checks: [
        { kind: "static", required: true, state: "passed", reason: null },
        { kind: "installation", required: true, state: "passed", reason: null },
        {
          kind: "maintenance",
          required: false,
          state: "unsupported",
          reason: "Curved trajectory unsupported",
        },
      ],
      not_requested: ["tool", "removal"],
    },
  };
  // Even if latest status changed later, historical bundle preserves its own snapshot
  const clearedSummary = inspectorCheckSummary({
    bundle: clearedBundle,
    status: {
      not_requested: ["maintenance", "tool", "removal", "installation"],
    },
    staticPairCount: 1,
    staticUnchecked: ["Installation"],
  });
  assert.equal(
    clearedSummary.bundleChecks[1].stateLabel,
    "Evaluated and passed"
  );
  assert.equal(clearedSummary.bundleChecks[2].stateLabel, "Unsupported");
  assert.deepEqual(clearedSummary.notRequestedLabels, [
    "Tool access",
    "Removal path",
  ]);

  const staticOnly = inspectorCheckSummary({
    bundle: undefined,
    status: {
      not_requested: ["maintenance", "tool", "removal", "installation"],
    },
    staticPairCount: 1,
    staticUnchecked: [
      "Maintenance access",
      "Tool access",
      "Removal path",
      "Installation",
    ],
  });
  assert.equal(staticOnly.scopeMode, "static_only");
  assert.match(staticOnly.checksHeadingSummary, /Static-only evidence scope/);
  assert.match(staticOnly.dockSummary, /Static-only scan/);
});
