import test from "node:test";
import assert from "node:assert/strict";
import { dragState, uploadError } from "../protected/core.ts";
const fit = { name: "Valve.STP", size: 5000000 };
test("Unavailable drag metadata stays neutral until drop", () => {
  assert.equal(dragState([], 1), "unknown");
  assert.equal(dragState([], 2), "invalid");
});
test("Drag and picker share exact STEP size and extension limits", () => {
  assert.equal(dragState([fit], 1), "valid");
  assert.equal(dragState([{ name: "a.step", size: 1 }], 1), "valid");
  for (const f of [
    { ...fit, size: 0 },
    { ...fit, size: 5000001 },
    { ...fit, name: "a.stp.exe" },
  ]) {
    assert.equal(dragState([f], 1), "invalid");
    assert.ok(uploadError(f));
  }
});
test("Reject mixed drops even if first file is valid", () => {
  assert.equal(dragState([fit, fit], 2), "invalid");
});
