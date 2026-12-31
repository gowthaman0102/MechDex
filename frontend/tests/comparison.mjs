import { test } from "node:test";
import assert from "node:assert/strict";
import { comparisonMargin, signed } from "../protected/reviewCore.ts";
test("comparison respects source deficit, precision and the active minimum", () => {
  assert.equal(comparisonMargin(65, 100, 35)?.text, "35 mm short");
  assert.equal(comparisonMargin(65, 60, 0)?.text, "5 mm spare");
  assert.equal(comparisonMargin(110, 100, 0)?.text, "10 mm spare");
  assert.equal(
    comparisonMargin(65, 100, 34.999999999)?.text,
    "34.999999999 mm short"
  );
  assert.equal(
    comparisonMargin(100.0000000123, 100, 0)?.text,
    String(100.0000000123 - 100) + " mm spare"
  );
});
test("missing comparison data cannot create a margin or delta", () => {
  for (const absent of [undefined, null, NaN, Infinity]) {
    assert.equal(comparisonMargin(absent, 2, null), null);
    assert.equal(comparisonMargin(14, absent, 0), null);
    assert.equal(signed(absent), "Unavailable");
  }
  assert.equal(comparisonMargin(20, 20, 0), null);
  assert.equal(signed(0), "0 mm");
});
