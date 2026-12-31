import { useState } from "react";
import { submit, val, type Controls } from "./workspace";
import type {
  Margin,
  PathInput,
  Rule,
  Spec,
  PathConfiguration,
  Interface,
} from "./wire";
import { vec, type V } from "./inspection";
import { inspect } from "./routes";
const kinds = ["installation", "removal", "maintenance", "tool"];
function options(xs: string[]) {
  return xs.map((x) => <option key={x}>{x}</option>);
}
function common() {
  return (
    <>
      <label>
        Source units
        <select name="unit">{options(["mm", "cm", "m", "in"])}</select>
      </label>
      <label>
        Drawing or policy reference
        <input name="reference" required maxLength={500} />
      </label>
    </>
  );
}
function triple(f: FormData, key: string): V {
  const a = val(f, key).split(/[ ,]+/).map(Number);
  if (!vec(a)) throw Error();
  return a;
}
function xyz(key: string, label: string, initial?: string, required = true) {
  return (
    <label>
      {label} (x y z)
      <input name={key} required={required} defaultValue={initial} />
    </label>
  );
}
function number(key: string, label: string, required = true) {
  return (
    <label>
      {label}
      <input type="number" step="any" required={required} name={key} />
    </label>
  );
}
export default function AccessChecks({
  c,
  specs,
  rules,
}: {
  c: Controls;
  specs: Spec[];
  rules: Rule[];
}) {
  const [kind, choose] = useState<PathInput["kind"]>("installation"),
    [shape, setShape] = useState("box"),
    [scope, setScope] = useState("model");
  const [config, set] = useState<{
    version: string;
    data: PathConfiguration;
  }>();
  const [version, select] = useState("");
  const envelope = kind === "maintenance" || kind === "tool";
  const { context, send, get, act } = c;
  function save(f: FormData) {
    act(async () => {
      const text = (n: string) => val(f, n);
      const pose = () => ({
        origin: triple(f, "origin"),
        rotation: [triple(f, "x"), triple(f, "y"), triple(f, "z")] as [V, V, V],
      });
      const body: PathInput = {
        kind,
        unit: text("unit") as PathInput["unit"],
        reference: text("reference"),
        required: f.has("required"),
        previous: text("previous") || null,
        target_id: text("target") || null,
        frame: text("frame") as PathInput["frame"],
        trajectory: text("trajectory") as PathInput["trajectory"],
        rotation_degrees: Number(text("degrees")),
        from_destination: f.has("destination"),
        start_offset: text("offset") ? triple(f, "offset") : null,
        direction: text("direction") ? triple(f, "direction") : null,
        travel: text("travel") ? Number(text("travel")) : null,
        envelope: !envelope
          ? null
          : shape === "box"
          ? { ...pose(), shape, size: triple(f, "size") }
          : {
              ...pose(),
              shape: "cylinder",
              radius: Number(text("radius")),
              length: Number(text("length")),
            },
      };
      const s = await send(
        "POST /api/projects/{project}/revisions/{key}/paths",
        body,
        context
      );
      return "Saved specification v" + s.version + " " + s.id;
    });
  }
  function policy(f: FormData) {
    act(async () => {
      const text = (n: string) => val(f, n);
      const interfaces: Interface[] = text("interfaces")
        ? JSON.parse(text("interfaces"))
        : [];
      const body: Margin = {
        scope: scope as Margin["scope"],
        selectors:
          scope === "model"
            ? [c.model]
            : scope === "project"
            ? []
            : text("selectors").split(/[ ,]+/),
        unit: text("unit") as Margin["unit"],
        kind: text("kind") as Margin["kind"],
        reference: text("reference"),
        source_value: Number(text("minimum")),
        previous: text("previous") || null,
        active: !f.has("inactive"),
        severity: text("severity") as Margin["severity"],
        tolerance_mm: text("tolerance") ? Number(text("tolerance")) : undefined,
        interfaces,
        contact_allowed: interfaces.length > 0,
      };
      const rule = await send(
        "POST /api/projects/{project}/path-rules",
        body,
        context
      );
      return "Saved margin v" + rule.version + " " + rule.id;
    });
  }
  return (
    <section>
      <h2>Access specifications</h2>
      {specs.length === 0 && <p>No specification for this revision.</p>}
      {specs.map((s) => (
        <details key={s.id}>
          <summary>
            {s.nominal.kind} v{s.version} · {s.id} · {s.nominal.reference}
          </summary>
          {JSON.stringify(s.nominal)}
          <p>Normalized · {JSON.stringify(s.normalized)}</p>
        </details>
      ))}
      <details>
        <summary>Project margin versions</summary>
        {rules.map((r) => (
          <p key={r.id}>
            {r.id} v{r.version} · {JSON.stringify(r.policy)}
          </p>
        ))}
      </details>
      {c.write && (
        <>
          <label>
            Evaluation version
            <select
              value={version}
              onChange={(e) => {
                select(e.target.value);
                set(undefined);
              }}
            >
              <option value="">Select explicitly</option>
              {specs.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.nominal.kind} v{s.version} {s.id}
                </option>
              ))}
            </select>
          </label>
          <button
            disabled={!version}
            onClick={() =>
              act(async () => {
                const data = await get(
                  "/api/projects/{project}/revisions/{key}/paths/{version}",
                  { ...context, version }
                );
                if (c.active()) set({ version, data });
              })
            }
          >
            Check configuration
          </button>
          {config && version === config.version && (
            <>
              <p>
                Configuration {config.data.configuration} ·{" "}
                {String(config.data.inputs.scope)}
              </p>
              <details>
                <summary>Resolved margins</summary>
                {JSON.stringify(config.data.inputs.resolution)}
              </details>
              <button
                onClick={() =>
                  act(async () => {
                    const result = await send(
                      "POST /api/projects/{project}/revisions/{key}/paths/{version}/evaluations",
                      { configuration: config.data.configuration },
                      { ...context, version }
                    );
                    if (c.active()) {
                      const next = inspect(c.ids.slice(0, 4), "", result.id);
                      if (location.hash === next) return "Evaluation retained";
                      location.hash = next;
                    }
                  }, "Evaluating…")
                }
              >
                Evaluate specification
              </button>
            </>
          )}
          <details>
            <summary>Define access check</summary>
            <p>
              Supply engineering inputs from your drawing. Missing inputs can
              produce incomplete results. Only fixed orientation and linear
              motion are supported.
            </p>
            <form onSubmit={submit(save)}>
              <label>
                Check family
                <select
                  value={kind}
                  onChange={(e) => choose(e.target.value as typeof kind)}
                >
                  {options(kinds)}
                </select>
              </label>
              <label>
                Replaces specification
                <select name="previous">
                  <option value="">New series</option>
                  {specs
                    .filter((s) => s.nominal.kind === kind)
                    .map((s) => (
                      <option key={s.id}>{s.id}</option>
                    ))}
                </select>
              </label>
              <label>
                Target solid
                <select name="target">
                  <option value="">Unassigned</option>
                  {c.components.map((o) => (
                    <option key={o.id} value={o.id}>
                      {o.label} {o.id}
                    </option>
                  ))}
                </select>
              </label>
              {common()}
              <label>
                Frame<select name="frame">{options(["world", "local"])}</select>
              </label>
              {envelope && (
                <>
                  <label>
                    Envelope
                    <select
                      value={shape}
                      onChange={(e) => setShape(e.target.value)}
                    >
                      {options(["box", "cylinder"])}
                    </select>
                  </label>
                  {xyz("origin", "Corner or base")}
                  {xyz("x", "Rotation row 1", "1 0 0")}
                  {xyz("y", "Rotation row 2", "0 1 0")}
                  {xyz("z", "Rotation row 3", "0 0 1")}
                  {shape === "box" ? (
                    xyz("size", "Dimensions")
                  ) : (
                    <>
                      {number("radius", "Radius")}
                      {number("length", "Axial length")}
                    </>
                  )}
                </>
              )}
              {kind !== "maintenance" && (
                <>
                  {xyz("direction", "Direction", undefined, false)}
                  {number("travel", "Stroke", false)}
                </>
              )}
              {kind === "installation" && (
                <>
                  {xyz("offset", "Start offset", undefined, false)}
                  <label>
                    <input type="checkbox" name="destination" /> Infer start
                    from destination
                  </label>
                </>
              )}
              <label>
                Trajectory
                <select name="trajectory">
                  {options(["linear", "curved", "multi_segment"])}
                </select>
              </label>
              {number("degrees", "Rotation degrees", false)}
              <label>
                <input name="required" type="checkbox" defaultChecked />{" "}
                Required
              </label>
              <button>Save specification</button>
            </form>
          </details>
        </>
      )}
      {c.owner && (
        <details>
          <summary>Define margin</summary>
          <form onSubmit={submit(policy)}>
            <label>
              Policy kind<select name="kind">{options(kinds)}</select>
            </label>
            <label>
              Scope
              <select value={scope} onChange={(e) => setScope(e.target.value)}>
                {options(["model", "project", "class", "occurrence"])}
              </select>
            </label>
            {["class", "occurrence"].includes(scope) && (
              <label>
                Selector pair UUIDs separated by space
                <input name="selectors" required />
              </label>
            )}
            <label>
              Previous margin
              <select name="previous">
                <option value="">New selector</option>
                {rules.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.policy.kind} v{r.version} {r.id}
                  </option>
                ))}
              </select>
            </label>
            {common()}
            {number("minimum", "Required margin")}
            {number("tolerance", "Tolerance mm (optional)", false)}
            <label>
              Severity
              <select name="severity">
                {options(["medium", "low", "high"])}
              </select>
            </label>
            <label>
              Permitted contact interfaces (optional JSON array with target_id,
              obstacle_id, phase start/end/static, point_mm and normal)
              <input name="interfaces" />
            </label>
            <label>
              <input type="checkbox" name="inactive" /> Disable selector
            </label>
            <button>Save margin</button>
          </form>
        </details>
      )}
    </section>
  );
}
