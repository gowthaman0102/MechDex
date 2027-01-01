import test from "node:test";
import assert from "node:assert/strict";
import {
  bomCostDisplay,
  bomMassDisplay,
  bomReconciles,
  comparisonStatusLabel,
  distinctAlternativePairs,
  drawingOverallLabel,
  MAX_DRAWING_UPLOAD_BYTES,
  validateDrawingFileMeta,
} from "../protected/g04Logic.ts";

test("validateDrawingFileMeta enforces non-empty and 2 MB bounds without silently rejecting unsupported extensions early", () => {
  assert.equal(
    validateDrawingFileMeta({ name: "", size: 10 }),
    "Select a drawing file to check."
  );
  assert.equal(
    validateDrawingFileMeta({ name: "empty.dxf", size: 0 }),
    "Drawing file is empty."
  );
  assert.equal(
    validateDrawingFileMeta({
      name: "huge.dxf",
      size: MAX_DRAWING_UPLOAD_BYTES + 1,
    }),
    "Drawing file exceeds the 2 MB bounded checker limit."
  );
  assert.equal(validateDrawingFileMeta({ name: "sheet.pdf", size: 512 }), null);
  assert.equal(
    validateDrawingFileMeta({ name: "review.dxf", size: 1024 }),
    null
  );
});

test("bomMassDisplay and bomCostDisplay keep missing density or rate explicitly unknown", () => {
  assert.equal(
    bomMassDisplay(0, "unknown_missing_density"),
    "Unknown (density missing)"
  );
  assert.equal(bomMassDisplay(null, "computed"), "Unknown (density missing)");
  assert.equal(bomMassDisplay(0.0216, "computed"), "0.0216 kg");
  assert.equal(
    bomCostDisplay(null, null, "unknown_missing_rate"),
    "Unknown (rate missing)"
  );
  assert.equal(bomCostDisplay(12.5, "USD", "computed"), "USD 12.50");
});

test("bomReconciles verifies sum of eligible groups and unresolved items against included occurrences", () => {
  const sample = {
    project_id: "p1",
    model_id: "m1",
    revision_id: "r1",
    revision_number: 1,
    filename: "asm.step",
    source_digest: "a".repeat(64),
    eligible_groups_count: 2,
    unresolved_items_count: 1,
    total_included_occurrences: 5,
    reconciled_quantity_sum: 5,
    total_volume_mm3: 1000,
    missing_density_groups_count: 3,
    missing_cost_groups_count: 3,
    groups: [{ quantity: 3 }, { quantity: 1 }],
    unresolved_items: [{ quantity: 1 }],
  };
  assert.equal(bomReconciles(sample), true);
  assert.equal(bomReconciles({ ...sample, reconciled_quantity_sum: 4 }), false);
});

test("drawing and structural comparison labels preserve conservative human-review rules", () => {
  assert.equal(drawingOverallLabel("mismatch"), "Discrepancy detected");
  assert.equal(
    comparisonStatusLabel("simulation_evidence_required"),
    "Simulation evidence required · Not safety verified"
  );
  assert.equal(
    comparisonStatusLabel("comparable_review_required"),
    "Comparable evidence · Engineering review required"
  );
  const recs = [{ id: "a" }, { id: "b" }];
  assert.equal(distinctAlternativePairs(recs, "a", "a"), false);
  assert.equal(distinctAlternativePairs(recs, "a", "b"), true);
});
