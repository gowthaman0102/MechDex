import test from "node:test";
import assert from "node:assert/strict";
import {
  bound,
  matches,
  overlay,
  offset,
  assets,
  rotation,
  witness,
  forget,
  camera,
} from "../protected/inspection.ts";
import { parse, inspect } from "../protected/routes.ts";
const ids = Array.from(
  { length: 7 },
  (_, i) => "00000000-0000-0000-0000-00000000000" + i
);
const matrix = [
  [0, -1, 0],
  [1, 0, 0],
  [0, 0, 1],
];
const p = {
  shape: "cylinder",
  dimensions: [3, 4],
  rotation: matrix,
  origin: [3, 4, 5],
};
const o = {
  start: p,
  occupied: p,
  frame: "world",
  unit: "mm",
  scope: "occurrence",
  displacement: [0, -50, 0],
};
const m = {
  overlay: o,
  inputs: {
    spec: {
      normalized: {
        unit: "mm",
        travel: 50,
        trajectory: "linear",
        kind: "installation",
      },
      id: "s",
      revision_id: "r",
    },
    digest: "d",
  },
  id: "x",
  spec_id: "s",
  kind: "installation",
  revision_id: "r",
  project_id: "p",
};
test("exact historical run and scoped motion", () => {
  const path = inspect(ids.slice(0, 4), ids[4], ids[5], "", ids[6]);
  assert.equal(parse(path).inspection.motion, ids[5]);
  assert.equal(parse(path).ids[3], ids[3]);
  assert.equal(parse(path + "&inspect=1"), null);
  assert.equal(parse(inspect(ids.slice(0, 3))), null);
  assert.equal(parse(inspect(ids.slice(0, 5), "", ids[5])), null);
});
test("reject stale assets and results", () => {
  const r = { digest: "d", project_id: "p", id: "r" };
  assert.ok(bound(r, m, "x"));
  assert.ok(!bound({ ...r, digest: "z" }, m, "x"));
  assert.ok(!bound(r, m, "y"));
});
test("proper rotation, signed travel from destination, mm only", () => {
  assert.ok(rotation(matrix));
  assert.ok(
    !rotation([
      [1, 0, 0],
      [0, 1, 0],
      [0, 0, -1],
    ])
  );
  assert.equal(overlay(m), o);
  assert.equal(overlay({ ...m, overlay: { ...o, unit: "in" } }), undefined);
  assert.equal(offset(o, -4, 50, true)[1], 50);
  assert.equal(offset(o, 20, 50, true)[1], 30);
  assert.equal(Math.abs(offset(o, 51, 50, true)[1]), 0);
  assert.equal(offset(o, 50, 50, false)[1], -50);
});
test("occurrence signature, unit and triangle validation", () => {
  const part = { id: "a", signature: "s", v: matrix, f: [[0, 1, 2]] };
  const r = { id: "r", units: "mm", parts: [part], digest: "d" };
  const c = [{ ...part, revision_id: "r" }];
  assert.ok(assets(r, c));
  assert.ok(!assets({ ...r, units: "cm" }, c));
  assert.ok(!assets({ ...r, parts: [{ ...part, f: [[0, 1, 3]] }] }, c));
  assert.ok(!assets({ ...r, parts: [{ ...part, signature: "wrong" }] }, c));
});
test("all unordered matches, unevaluated distinct solids and absent markers", () => {
  const a = { left_id: "1", right_id: "2" };
  assert.equal(matches([a, a], "2", "1").length, 2);
  assert.deepEqual(matches([a], "1", "3"), []);
  assert.equal(witness(), undefined);
  assert.equal(
    witness([
      [0, 0, 0],
      [Infinity, 0, 0],
    ]),
    undefined
  );
});
test("private camera cleanup", () => {
  camera.key = "scope";
  camera.position = [0, 1, 2];
  forget();
  assert.equal(camera.key, undefined);
  assert.equal(camera.position, undefined);
});
