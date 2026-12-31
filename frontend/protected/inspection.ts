import type {
  Component,
  Finding,
  Revision,
  PathEvidence,
  Spec,
  Margin,
} from "./wire";
export type V = [number, number, number];
export type Primitive = {
  shape: "box" | "cylinder";
  dimensions: number[];
  origin: V;
  rotation: [V, V, V];
};
export type Overlay = {
  start: Primitive;
  occupied: Primitive;
  displacement: V;
  scope: "occurrence" | "envelope only";
  unit: "mm";
  frame: "world";
};
export type Frozen = {
  spec: Spec;
  digest: string;
  scope: string;
  binding: unknown;
  contact_mm: number;
  volume_mm3: number;
  resolution: Record<
    string,
    {
      basis: string;
      rule:
        | null
        | (Margin & { minimum_mm: number; id: string; version: number });
    }
  >;
};
export const vec = (v: unknown): v is V =>
  Array.isArray(v) && v.length === 3 && v.every(Number.isFinite);
export function rotation(m: number[][]) {
  if (!Array.isArray(m) || m.length !== 3 || !m.every(vec)) return false;
  const [a, b, c] = m;
  return (
    m.every((row) => Math.abs(Math.hypot(...row) - 1) < 1e-8) &&
    Math.hypot(
      ...c.map(
        (x, i) =>
          x - a[(i + 1) % 3] * b[(i + 2) % 3] + a[(i + 2) % 3] * b[(i + 1) % 3]
      )
    ) < 1e-8 &&
    Math.abs(a.reduce((n, x, i) => n + x * b[i], 0)) < 1e-8
  );
}
export function assets(r: Revision, components: Component[]) {
  const ids = new Set(components.map((x) => x.id));
  return (
    r.units === "mm" &&
    !!r.digest &&
    Array.isArray(r.parts) &&
    r.parts.length > 0 &&
    r.parts.length === ids.size &&
    ids.size === components.length &&
    r.parts.every((p) => {
      const c = components.find((x) => x.id === p?.id);
      return (
        c &&
        !!p.signature &&
        ids.delete(p.id) &&
        c.revision_id === r.id &&
        c.signature === p.signature &&
        (!c.trace ||
          (Array.isArray(c.trace.path) &&
            c.trace.path.every(
              (n) =>
                n &&
                [n.local, n.world].every(
                  (m) =>
                    Array.isArray(m) &&
                    m.length === 3 &&
                    m.every(
                      (row) =>
                        Array.isArray(row) &&
                        row.length === 4 &&
                        row.every(Number.isFinite)
                    ) &&
                    rotation(m.slice(0, 3).map((row) => row.slice(0, 3)))
                )
            ))) &&
        Array.isArray(p.v) &&
        p.v.length &&
        p.v.every(vec) &&
        Array.isArray(p.f) &&
        p.f.length &&
        p.f.every(
          (t) =>
            vec(t) &&
            t.every((i) => Number.isInteger(i) && i >= 0 && i < p.v.length)
        )
      );
    })
  );
}
function primitive(p: Primitive) {
  return (
    p &&
    vec(p.origin) &&
    rotation(p.rotation) &&
    Array.isArray(p.dimensions) &&
    p.dimensions.length ===
      (p.shape === "box" ? 3 : p.shape === "cylinder" ? 2 : -1) &&
    p.dimensions.every((x) => Number.isFinite(x) && x > 0)
  );
}
export function overlay(m?: PathEvidence) {
  const o = m?.overlay as Overlay | null,
    s = (m?.inputs as Frozen | undefined)?.spec.normalized;
  if (
    o &&
    s &&
    o.frame === "world" &&
    o.unit === "mm" &&
    s.unit === "mm" &&
    s.trajectory === "linear" &&
    !s.rotation_degrees &&
    primitive(o.start) &&
    primitive(o.occupied) &&
    vec(o.displacement) &&
    Math.abs(Math.hypot(...o.displacement) - (s.travel ?? 0)) < 1e-6 &&
    o.scope === (s.envelope ? "envelope only" : "occurrence")
  )
    return o;
}
export function offset(
  o: Overlay,
  t: number,
  length: number,
  install: boolean
): V {
  const k = length ? Math.min(1, Math.max(0, t / length)) : 0;
  return o.displacement.map((x) => x * (k - (install ? 1 : 0))) as V;
}
export function matches(pairs: Finding[], a: string, b: string) {
  return pairs.filter(
    (p) =>
      a !== b &&
      ((a === p.left_id && b === p.right_id) ||
        (a === p.right_id && b === p.left_id))
  );
}
export function witness(points?: V[]) {
  return Array.isArray(points) && points.length === 2 && points.every(vec)
    ? points
    : undefined;
}
export function bound(r: Revision, m: PathEvidence, id: string) {
  const i = m.inputs as Frozen;
  return (
    m.id === id &&
    m.project_id === r.project_id &&
    m.revision_id === r.id &&
    i.digest === r.digest &&
    i.spec?.id === m.spec_id &&
    i.spec.revision_id === r.id &&
    i.spec.normalized.kind === m.kind
  );
}
export type CameraMemory = { key?: string; position?: V; target?: V };
export const camera: CameraMemory = {};
export function forget() {
  camera.key = camera.position = camera.target = undefined;
}
