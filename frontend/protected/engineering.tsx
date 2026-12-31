import { useState, useRef } from "react";
import { submit, val, type Controls } from "./workspace";
import type {
  Candidate,
  Component,
  Revision,
  Policy,
  NewRule,
  Decision,
} from "./wire";
import { heads, latestEvent, sameSelector } from "./core";

function Rule({ r }: { r: Policy }) {
  return (
    <article className="ruleInfo">
      Version {r.version} · {r.scope} · {r.active ? "Active" : "Inactive"} ·{" "}
      {r.selectors.join(" / ")}
      <p>
        {r.source_value} {r.unit} = {r.minimum_mm} mm · tolerance{" "}
        {r.tolerance_mm} mm · {r.severity} · contact{" "}
        {r.contact_allowed ? "allowed" : "not allowed"}
      </p>
      <span className="recordId">
        Source · {r.reference} · {r.id}
      </span>
      <span className="recordId">
        {r.created} · {r.author ?? "Author unavailable"}
      </span>
    </article>
  );
}
export function Measurements({
  result,
  finding,
}: {
  result: Revision;
  finding?: string;
}) {
  return (
    <section>
      <h2>Recorded evaluation</h2>
      <p>
        Run {result.run_id} · {result.engine} · A change in criterion does not
        imply geometric improvement. Review belongs to the selected bundle.
      </p>
      {result.pairs
        .filter((f) => !finding || f.id === finding)
        .map((f) => (
          <article key={f.id}>
            <strong>
              {f.status} · {f.severity}
            </strong>
            {f.left_id} / {f.right_id}
            <p>
              Gap {f.gap} mm · Deficit{" "}
              {f.deficit === null ? "Unavailable" : f.deficit + " mm"} · Common
              volume {f.overlap} mm³
            </p>
            <p>
              {f.evaluation?.basis ?? "Explanation unavailable"} ·{" "}
              {f.evaluation?.outcome ?? "Unknown"}
            </p>
            {f.evaluation?.rule ? (
              <Rule r={f.evaluation.rule} />
            ) : (
              <p>Criterion unavailable</p>
            )}
          </article>
        ))}
    </section>
  );
}
const reference = (
  <label>
    Reference or reason
    <input name="reference" maxLength={500} required pattern=".*\S.*" />
  </label>
);
function RuleForm({ c, rule }: { c: Controls; rule?: Policy }) {
  const [scope, change] = useState<NewRule["scope"]>(rule?.scope ?? "model");
  const [error, fail] = useState("");
  const options =
    scope === "class"
      ? c.classes
      : scope === "model"
      ? c.models
      : c.components.map((o) => ({ id: o.id, name: o.label }));
  function save(f: FormData) {
    const selectors = rule?.selectors ?? f.getAll("selector").map(String);
    const unit = val(f, "unit") as Policy["unit"];
    const value = Number(f.get("value")),
      tolerance = Number(f.get("tolerance"));
    if (
      !Number.isFinite(value) ||
      value < 0 ||
      value * { mm: 1, cm: 10, m: 1000, in: 25.4 }[unit] > 10000 ||
      !Number.isFinite(tolerance) ||
      tolerance < 0 ||
      tolerance > 0.001
    )
      return fail("Check value, normalized maximum 10000 mm and tolerance.");
    if (scope === "occurrence" && selectors[0] === selectors[1])
      return fail("Choose two different occurrences.");
    if (!rule && c.rules.some((r) => sameSelector(r, scope, selectors)))
      return fail("Selector already defined. Append a version.");
    const settings = {
      source_value: value,
      unit,
      tolerance_mm: tolerance,
      reference: val(f, "reference"),
      severity: val(f, "severity") as Policy["severity"],
      contact_allowed: f.has("contact"),
      active: f.has("active"),
    };
    c.act(async () => {
      if (rule)
        await c.send(
          "POST /api/projects/{project}/rules/{rule}/versions",
          { ...settings, previous: rule.id },
          { ...c.context, rule: rule.rule_id }
        );
      else
        await c.send(
          "POST /api/projects/{project}/rules",
          { ...settings, scope, selectors },
          c.context
        );
      return "Version saved. Refresh the applicable revision and reevaluate explicitly.";
    });
  }
  return (
    <form onSubmit={submit(save)}>
      {!rule && (
        <>
          <label>
            Scope
            <select
              value={scope}
              onChange={(e) => {
                change(e.target.value as Policy["scope"]);
                fail("");
              }}
            >
              <option value="model">Model</option>
              <option value="class">Class pair</option>
              {c.components.length > 0 && (
                <option value="occurrence">Occurrence pair</option>
              )}
              {!c.rules.some((r) => r.scope === "project") && (
                <option value="project">Project</option>
              )}
            </select>
          </label>
          {Array.from(
            { length: scope === "project" ? 0 : scope === "model" ? 1 : 2 },
            (_, i) => (
              <label key={scope + i}>
                Selector {i + 1}
                <select name="selector" required defaultValue="">
                  <option value="">Select {scope}</option>
                  {options.map((o) => (
                    <option key={o.id} value={o.id}>
                      {o.name} · {o.id}
                    </option>
                  ))}
                </select>
              </label>
            )
          )}
        </>
      )}
      <label>
        Source value
        <input
          required
          type="number"
          name="value"
          min="0"
          step="any"
          defaultValue={rule?.source_value}
        />
      </label>
      <label>
        Unit
        <select name="unit" required defaultValue={rule?.unit ?? ""}>
          <option value="">Choose unit</option>
          {["mm", "cm", "m", "in"].map((u) => (
            <option key={u}>{u}</option>
          ))}
        </select>
      </label>
      <label>
        Tolerance (mm)
        <input
          required
          type="number"
          step="any"
          min={0}
          max={0.001}
          name="tolerance"
          defaultValue={rule?.tolerance_mm}
        />
      </label>
      <label>
        Severity
        <select name="severity" required defaultValue={rule?.severity ?? ""}>
          <option value="">Choose severity</option>
          {["low", "medium", "high"].map((s) => (
            <option key={s}>{s}</option>
          ))}
        </select>
      </label>
      <label>
        <input
          type="checkbox"
          name="contact"
          defaultChecked={rule?.contact_allowed}
        />{" "}
        Allow contact
      </label>
      <label>
        <input
          type="checkbox"
          name="active"
          defaultChecked={rule?.active ?? true}
        />{" "}
        Active
      </label>
      {reference}
      {error && <p role="alert">{error}</p>}
      <button>{rule ? "Append version" : "Create rule"}</button>
    </form>
  );
}
export function Rules({ c }: { c: Controls }) {
  return (
    <section className="policies">
      <h2>Clearance policy</h2>
      <p>
        Project default clearance {c.p?.minimum ?? "Unavailable"} mm. An
        occurrence is one instance of a part. Occurrence selectors are available
        from a revision. Active occurrence rules take precedence over class
        pairs, then model and project rules. See each recorded evaluation for
        the applied version.
      </p>
      {c.owner && (
        <details>
          <summary>New rule</summary>
          <RuleForm c={c} />
        </details>
      )}
      {heads(c.rules).map((r) => (
        <details key={r.id}>
          <summary>
            {r.scope} · v{r.version} · {r.minimum_mm} mm · {r.reference}
          </summary>
          <Rule r={r} />
          {c.owner && <RuleForm c={c} rule={r} />}
          <h3>Earlier versions</h3>
          {c.rules
            .filter((old) => old.rule_id === r.rule_id && old.id !== r.id)
            .map((old) => (
              <Rule key={old.id} r={old} />
            ))}
        </details>
      ))}
    </section>
  );
}
function EventEditor({
  c,
  id,
  target = "",
  targets = [],
}: {
  c: Controls;
  id: string;
  target?: string;
  targets?: Component[];
}) {
  const latest = latestEvent(c.events, id, target);
  const mapping = !!target;
  const ref = latest?.id;
  const state = latest?.state;
  const reviewer = c.p?.role === "reviewer";
  return (
    <article>
      <h3>
        {mapping ? "Correspondence" : "Classification"} · latest event{" "}
        {state ?? "unknown"}
      </h3>
      {c.write && (
        <form
          onSubmit={submit((f) =>
            c.act(async () => {
              const selection = val(f, "selection");
              await c.send(
                "POST /api/projects/{project}/revisions/{key}/events",
                {
                  occurrence_id: id,
                  ...(mapping
                    ? { target_revision: target, target_id: selection }
                    : { class_id: selection }),
                  source: "Manual selection",
                  reason: val(f, "reference"),
                  supersedes: ref,
                },
                c.context
              );
              return "Proposal recorded. Reviewer confirmation required.";
            })
          )}
        >
          <label>
            {mapping ? "Target occurrence" : "Component class"}
            <select name="selection" required defaultValue="">
              <option value="">Select</option>
              {mapping
                ? targets.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.label} · {t.id}
                    </option>
                  ))
                : c.classes.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.name}
                    </option>
                  ))}
            </select>
          </label>
          {reference}
          <button>{mapping ? "Propose link" : "Propose class"}</button>
        </form>
      )}
      {reviewer && ref && (state === "confirmed" || state === "proposed") && (
        <form
          onSubmit={submit((f) =>
            c.act(async () => {
              const action = val(f, "action") as Decision["state"];
              await c.send(
                "POST /api/projects/{project}/revisions/{key}/events/{event}/decisions",
                { state: action, reason: val(f, "reference") },
                { ...c.context, event: ref }
              );
              return "Component event recorded. No engineering approval granted.";
            })
          )}
        >
          <label>
            Component action
            <select required name="action" defaultValue="">
              <option value="">Choose action</option>
              {(state === "confirmed"
                ? ["withdrawn"]
                : ["confirmed", "rejected"]
              ).map((k) => (
                <option key={k}>{k}</option>
              ))}
            </select>
          </label>
          {reference}
          <button>Record action</button>
        </form>
      )}
    </article>
  );
}
function path(o: Component) {
  return (
    o.trace?.path
      .map((n) => n.instance_name || n.product_name || n.instance)
      .join(" / ") || "Anonymous solid"
  );
}
import { inspect } from "./routes";
export function Components({ c }: { c: Controls }) {
  const [q, search] = useState(""),
    [id, choose] = useState("");
  const [pair, set] = useState<{
    target: string;
    items: Candidate[];
    targets: Component[];
  }>();
  const seq = useRef(0);
  const current = c.rows.find((r) => r.id === c.context.key)!;
  const later = c.rows.filter(
    (r) => r.model_id === c.model && r.number > current.number
  );
  const matches = c.components.filter((o) =>
    (
      path(o) +
      " " +
      o.label +
      " " +
      o.id +
      " " +
      o.trace?.path
        .map((n) => [n.product_name, n.instance_name, n.instance].join(" "))
        .join(" ")
    )
      .toLowerCase()
      .includes(q.trim().toLowerCase())
  );
  const selected = c.components.find((x) => x.id === id);
  function compare(target: string) {
    const ticket = ++seq.current;
    set(undefined);
    if (!target) return;
    c.act(async () => {
      const [items, targets] = await Promise.all([
        c.get("/api/projects/{project}/revisions/{key}/candidates/{target}", {
          ...c.context,
          target,
        }),
        c.get("/api/projects/{project}/revisions/{key}/occurrences", {
          ...c.context,
          key: target,
        }),
      ]);
      if (c.active() && ticket === seq.current) set({ target, items, targets });
    }, "Reading correspondence…");
  }
  return (
    <section className="parts">
      <h2>Components · {c.components.length}</h2>
      {c.owner && (
        <form
          onSubmit={submit((f) =>
            c.act(async () => {
              await c.send(
                "POST /api/projects/{project}/classes",
                { name: val(f, "name") },
                c.context
              );
              return "Class defined.";
            })
          )}
        >
          <label>
            Class name
            <input name="name" required maxLength={80} />
          </label>
          <button>Define class</button>
        </form>
      )}
      <p>
        {c.classes.map((x) => x.name + " · " + x.id).join(" / ") ||
          "No classes defined"}
      </p>
      <label>
        Find occurrence
        <input
          type="search"
          value={q}
          onChange={(e) => search(e.target.value)}
        />
      </label>
      <p role="status">
        {matches.length
          ? matches.length + " of " + c.components.length + " occurrences"
          : "No matching occurrences"}
      </p>
      {matches.map((o) => (
        <details className="partRow" key={o.id}>
          <summary>
            <span>
              {o.label} · {o.classification}
            </span>
            <span className="recordId">
              {o.trace?.path
                .map((n) => n.instance_name || n.product_name)
                .filter((n) => n && !/^[a-f0-9-]{36}$/i.test(n))
                .join(" / ") || "Anonymous solid"}{" "}
              · {o.id.slice(0, 8)}
            </span>
          </summary>
          <p className="recordId">Occurrence ID · {o.id}</p>
          <p>{path(o)}</p>
          <ol>
            {o.trace?.path.map((n, i) => (
              <li key={i} style={{ paddingLeft: i * 8 }}>
                Definition {n.definition} · Product{" "}
                {n.product_name ?? "Unnamed"} ({n.product_id ?? "unknown"}) ·
                Instance {n.instance} ({n.instance_id ?? "unknown"})<br />
                Local {JSON.stringify(n.local)} · World{" "}
                {JSON.stringify(n.world)}
              </li>
            ))}
          </ol>
          <button onClick={() => choose(o.id)}>Inspect occurrence</button>
        </details>
      ))}
      {selected && (
        <article key={id}>
          <h3>
            {c.status?.history.map((h) => (
              <a
                key={h.id}
                href={inspect(
                  [...c.ids.slice(0, 3), h.run_id],
                  h.id,
                  "",
                  selected.id
                )}
              >
                Inspect occurrence in {h.id}{" "}
              </a>
            ))}
            {selected.label} · {id}
          </h3>
          <p>
            {selected.trace?.basis ?? "Metadata unavailable"} ·{" "}
            {selected.trace?.identity ?? "unknown"} · Source unit{" "}
            {selected.source_unit} · Solid{" "}
            {selected.trace?.solid_index ?? "unknown"} of{" "}
            {selected.trace?.solid_count ?? "unknown"}
          </p>
          <p>
            Size {selected.size.join(" × ")} mm · Centre{" "}
            {selected.center.join(", ")} mm · Volume {selected.volume} mm³
          </p>
          <p>
            Classification {selected.classification} · Effective class{" "}
            {selected.class_id ?? "Unknown"}
          </p>
          <p>
            Confirming a classification or correspondence does not approve an
            engineering decision.
          </p>
          <EventEditor c={c} id={id} />
          {later.length > 0 && (
            <label>
              Compare R{current.number} with
              <select
                value={pair?.target ?? ""}
                onChange={(e) => compare(e.target.value)}
              >
                <option value="">Choose later revision</option>
                {later.map((r) => (
                  <option key={r.id} value={r.id}>
                    R{r.number} · {r.id}
                  </option>
                ))}
              </select>
            </label>
          )}
          {pair && (
            <>
              <p>
                Earlier occurrences without confirmed matches:{" "}
                {c.components
                  .filter(
                    (x) =>
                      !pair.items.some(
                        (i) => i.before === x.id && i.basis === "confirmed"
                      )
                  )
                  .map((x) => x.id)
                  .join(", ") || "none"}
              </p>
              <p>
                Later occurrences without confirmed matches:{" "}
                {pair.targets
                  .filter(
                    (x) =>
                      !pair.items.some(
                        (i) => i.after === x.id && i.basis === "confirmed"
                      )
                  )
                  .map((x) => x.id)
                  .join(", ") || "none"}
                . Unmatched does not establish addition or removal.
              </p>
              {pair.items
                .filter((i) => i.before === id)
                .map((i) => (
                  <p key={i.after}>
                    {i.after} · {i.basis}
                  </p>
                ))}
              <EventEditor
                c={c}
                id={id}
                key={pair.target}
                target={pair.target}
                targets={pair.targets}
              />
            </>
          )}
        </article>
      )}
      <h3>Component event history</h3>
      {c.events.map((e) => (
        <article key={e.id}>
          {e.seq} · {e.state} · {e.occurrence_id} → {e.class_id ?? e.target_id}{" "}
          {e.target_revision} · {e.reason} · {e.source} / {e.method} · By{" "}
          {e.author} · {e.created} · ID {e.id} · Supersedes{" "}
          {e.supersedes ?? "none"}
        </article>
      ))}
    </section>
  );
}
