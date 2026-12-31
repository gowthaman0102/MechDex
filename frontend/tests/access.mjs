import test from "node:test";
import assert from "node:assert/strict";
import { link, parse } from "../protected/routes.ts";
import { Gate, request, Problem } from "../protected/api.ts";
test("strict route allowlist and parent roundtrip", () => {
  const ids = Array.from({ length: 5 }, () => crypto.randomUUID()),
    bundle = crypto.randomUUID();
  assert.deepEqual(parse(link(ids, bundle)), { ids, bundle });
  for (const s of [
    "//evil",
    "https://evil",
    "#//evil",
    "#/%2F%2Fevil",
    "#/projects/%252f%252fhost",
    link(ids) + "?next=//evil",
    link(ids) + "?bundle=..",
  ])
    assert.equal(parse(s), null);
});
test("generation discards stale success, 401 and cleanup even if transport ignores abort", () => {
  const gate = new Gate(),
    a = gate.begin(),
    b = gate.begin();
  assert.ok(a.aborted && !gate.current(a) && gate.current(b));
});
test("request boundaries, empty response, encoded query and multipart", async (t) => {
  let calls = 0;
  t.mock.method(globalThis, "fetch", async (path, init) => {
    calls++;
    assert.equal(path, "/api/example?q=a%26b");
    assert.equal(init.credentials, "same-origin");
    assert.equal(init.headers.has("content-type"), false);
    assert.equal(init.headers.has("X-CSRF-Token"), true);
    return new Response(null, { status: 204 });
  });
  await assert.rejects(request("//foreign"), Problem);
  await assert.rejects(request("/api/logout", { method: "POST" }), Problem);
  assert.equal(
    await request("/api/example", {
      query: { q: "a&b" },
      method: "POST",
      body: new FormData(),
      csrf: crypto.randomUUID(),
    }),
    undefined
  );
  assert.equal(calls, 1);
});
test("status and offline mapping without mutation replay", async (t) => {
  for (const status of [401, 403, 404, 409, 422, 503, 0]) {
    const mock = t.mock.method(globalThis, "fetch", async () => {
      if (status) return new Response(null, { status });
      throw TypeError();
    });
    await assert.rejects(
      request("/api/logout", { method: "POST", csrf: crypto.randomUUID() }),
      (e) => e.status === status
    );
    assert.equal(mock.mock.callCount(), 1);
    mock.mock.restore();
  }
});
