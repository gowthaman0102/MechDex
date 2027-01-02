import { test } from "node:test";
import assert from "node:assert/strict";
import {
  gapSummaryMm,
  intervalMm,
  lengthMm,
  rate,
  signedMm,
  utc,
} from "../protected/values.ts";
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
test("linear mm formatters trim float noise without zeroing small measurements or narrow intervals", () => {
  assert.equal(signedMm(0.6225774829854913), "+0.623 mm");
  assert.equal(signedMm(-0.6225774829854913), "-0.623 mm");
  assert.equal(signedMm(0), "0 mm");
  assert.equal(signedMm(0.0004), "+0.0004 mm");
  assert.equal(signedMm(-0.00001), "-0.00001 mm");
  assert.equal(lengthMm(80.62257748298549), "80.623 mm");
  assert.equal(lengthMm(1e-7), "1e-7 mm");
  assert.equal(intervalMm([72.125, 73.375]), "72.125 – 73.375 mm");
  assert.equal(intervalMm([72.1251, 72.1254]), "72.1251 – 72.1254 mm");
  assert.equal(gapSummaryMm(66.123456789), "66.123457 mm");
  assert.equal(gapSummaryMm(80.62257748298549), "80.622577 mm");
});
