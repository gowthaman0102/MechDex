import { test } from "node:test";
import assert from "node:assert/strict";
import { rate, utc } from "../protected/values.ts";
test("A4 absent scope versus binary outcome", () => {
  assert.equal(rate(null, 0), "Unavailable");
  assert.equal(rate(0, 1), "0%");
  assert.equal(rate(700 / 15, 15), "46.7%");
  assert.equal(rate(99.9999, 1000000), "99.9999%");
});
test("A5 audit time includes UTC across midnight", () => {
  assert.equal(
    utc("2026-12-20T02:00:01.000+05:30"),
    "2026-12-19 20:30:01.000 UTC"
  );
});
