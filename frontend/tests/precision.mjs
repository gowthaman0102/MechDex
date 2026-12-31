import { test } from "node:test";
import assert from "node:assert/strict";
import { volume } from "../protected/values.ts";
test("swept volume estimate stays separate from source digits", () => {
  assert.equal(volume(1999.9999999999995), "≈ 2,000 mm³");
  assert.equal(volume(2000), "2000 mm³");
});
test("small, signed and zero volumes retain precision", () => {
  for (const v of [0, 1e-12, -0.000000000001, 0.9999999999999999])
    assert.equal(volume(v), String(v) + " mm³");
});
