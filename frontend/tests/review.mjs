import { test } from "node:test";
import assert from "node:assert/strict";
import { review, parse } from "../protected/routes.ts";
import {
  earlier,
  designated,
  current,
  approvable,
  signed,
  headersOK,
  validReason,
  labels,
} from "../protected/reviewCore.ts";
import { request, Gate } from "../protected/api.ts";
const keys = Array.from(
  { length: 6 },
  (_, n) => "00000000-0000-0000-0000-00000000000" + n
);
test("comparison retains exact historical IDs and allows only canonical parameters", () => {
  const url = review(keys, keys[4], keys[5], "Review contact");
  assert.deepEqual(parse(url), {
    ids: keys.slice(0, 4),
    bundle: keys[4],
    review: { base: keys[5], filter: "Review contact" },
  });
  for (const value of [
    url + "&base=" + keys[3],
    url + "%2F",
    url.replace("review=1", "review=2"),
    review(keys.slice(0, 3)),
  ])
    assert.equal(parse(value), null);
});
test("distinct ordered evaluations and homogeneous scope", () => {
  const a = { key: "r", seq: 1, number: 1, bundle: "b" };
  assert.ok(earlier(a, { ...a, seq: 2 }));
  assert.ok(!earlier(a, a));
  assert.ok(!earlier(a, { ...a, seq: 3, bundle: "" }));
  assert.ok(earlier(a, { ...a, number: 2, key: "s" }));
});
test("latest designation must reference current reviewer membership", () => {
  const s = { model_id: "m", reviewer: "u", membership_event: 2, active: true };
  const e = { subject: "u", action: "member.set", role: "reviewer", id: 2 };
  assert.equal(designated("m", "u", [s], [e]), s);
  assert.equal(designated("m", "u", [s], [e, { ...e, id: 3 }]), undefined);
  assert.equal(designated("other", "u", [s], [e]), undefined);
  assert.equal(
    designated("m", "u", [{ ...s, active: false }, s], [e]),
    undefined
  );
});
test("approval needs current nonempty all-pass scope including optional checks", () => {
  const s = { head: true, latest: "b", stale: false };
  const b = { id: "b", snapshot: { checks: [{ state: "passed" }] } };
  assert.equal(approvable(b, s), true);
  for (const state of [
    "failed",
    "unsupported",
    "review",
    "failed_to_compute",
    "incomplete",
  ])
    assert.equal(
      approvable(
        {
          ...b,
          snapshot: {
            checks: [...b.snapshot.checks, { state, required: false }],
          },
        },
        s
      ),
      false
    );
  assert.ok(!approvable({ ...b, retryable: true }, s));
  assert.ok(!approvable({ ...b, snapshot: { checks: [] } }, s));
  for (const invalid of [{ head: false }, { stale: true }, { latest: "other" }])
    assert.ok(!current(b, { ...s, ...invalid }));
});
test("exact units, unavailable versus zero and review field bounds", () => {
  assert.deepEqual([null, 0, 45, -1].map(signed), [
    "Unavailable",
    "0 mm",
    "+45 mm",
    "-1 mm",
  ]);
  assert.equal(labels.request_changes, "Request changes");
  assert.ok(validReason("a".repeat(500)));
  assert.ok(!validReason("a".repeat(501)) && !validReason("   "));
});
test("download metadata requires private disposition and correct type", () => {
  const h = new Headers({
    "Content-Type": "text/html; charset=utf-8",
    "Cache-Control": "private, no-store",
    "Content-Disposition": 'attachment; filename="ok.html"',
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "sandbox",
  });
  assert.ok(headersOK(h, "text/html", "ok.html", false));
  assert.ok(!headersOK(h, "text/html", "different.html", false));
  for (const k of h.keys()) {
    const bad = new Headers(h);
    bad.delete(k);
    assert.ok(!headersOK(bad, "text/html", "ok.html", false));
  }
  const motion = new Headers({
    "Content-Type": "application/json",
    "Cache-Control": "no-store",
  });
  assert.ok(headersOK(motion, "application/json", "motion.json", true));
  assert.ok(!headersOK(motion, "application/json", "motion.json", false));
});
test("attachment client rejects errors and partial responses, expires obsolete signals", async (t) => {
  const g = new Gate(),
    signal = g.begin();
  const stub = t.mock.method(
    globalThis,
    "fetch",
    async () => new Response("{}", { status: 403 })
  );
  await assert.rejects(request("/api/report", { signal, attachment: true }), {
    status: 403,
  });
  stub.mock.mockImplementation(
    async () => new Response("partial", { status: 206 })
  );
  await assert.rejects(request("/api/report", { signal, attachment: true }), {
    status: 502,
  });
  g.begin();
  assert.ok(!g.current(signal));
});
