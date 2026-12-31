import { test } from "node:test";
import assert from "node:assert/strict";
import {
  latestEvent,
  heads,
  sameSelector,
  possibleReceipt,
  uploadError,
} from "../protected/core.ts";
test("separate correspondence targets from class chains", () => {
  const e = [
    { occurrence_id: "a", seq: 3 },
    { occurrence_id: "a", target_revision: "b", seq: 2 },
    { occurrence_id: "a", seq: 1 },
    { occurrence_id: "b", seq: 4 },
  ];
  assert.equal(latestEvent(e, "a").seq, 3);
  assert.equal(latestEvent(e, "a", "b").seq, 2);
  assert.equal(latestEvent(e, "a", "other"), undefined);
});
test("latest selector versions preserve inactive and pair order independence", () => {
  const v = {
    rule_id: "r",
    selectors: ["a", "b"],
    scope: "class",
    version: 2,
    active: false,
  };
  assert.deepEqual(heads([v, { ...v, version: 1 }]), [v]);
  assert.ok(sameSelector(v, "class", ["b", "a"]));
  assert.ok(!sameSelector(v, "occurrence", ["a", "b"]));
});
test("never reconcile matching bytes across different parents or models", () => {
  const r = { digest: "d", model_id: "m", parent_id: "a" };
  assert.equal(possibleReceipt([r], "m", "a", "d"), r);
  assert.equal(possibleReceipt([r], "m", "", "d"), undefined);
  assert.equal(possibleReceipt([r], "n", "a", "d"), undefined);
});
test("STEP input filename and byte limits", () => {
  assert.equal(uploadError({ name: "a.STP", size: 5000000 }), "");
  for (const [name, size] of [
    ["a.pdf", 4],
    ["a.step", 0],
    ["a.stp", 5000001],
    ["a".repeat(256) + ".step", 4],
  ])
    assert.ok(uploadError({ name, size }));
});
