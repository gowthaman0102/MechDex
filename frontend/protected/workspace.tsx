import {
  scopeNote,
  countLabel,
  exactEvaluation,
  checkKindLabel,
} from "./designScope";
import { useState, useRef, type FormEvent } from "react";
import { reader, writer, Problem } from "./api";
import type {
  Project,
  Identity,
  Revision,
  Dashboard,
  Grant,
  Totals,
} from "./wire";
import { lazy, Suspense } from "react";
const Inspection = lazy(() => import("./Inspector"));
import Review from "./Review";
import { link, inspect, review } from "./routes";
import {
  CircleX,
  RefreshCw,
  GitBranch,
  Eye,
  SquareCheck,
  Hourglass,
  Plus,
  Box,
  Settings,
  FolderPlus,
  ArrowRight,
} from "lucide-react";
import { rate, utc } from "./values";
import { Upload } from "./upload";
import { Components, Rules, Measurements } from "./engineering";

export async function loadWorkspace(
  signal: AbortSignal,
  ids: string[],
  projects: Project[],
  identity: Identity,
  loadedModels?: import("./wire").Model[],
  loadedCatalog?: import("./wire").Catalog
) {
  const [project, model, key] = ids;
  const p = projects.find((x) => x.id === project);
  const owner = p?.role === "owner",
    write = owner || p?.role === "engineer";
  const get = reader(signal);
  const context = { project, key };
  const [
    dashboard,
    members,
    models,
    catalog,
    classes,
    rules,
    components,
    events,
    status,
  ] = await Promise.all([
    project ? get("/api/projects/{project}/dashboard", context) : null,
    owner && !model ? get("/api/projects/{project}/members", context) : [],
    project
      ? loadedModels ?? get("/api/projects/{project}/models", context)
      : [],
    project
      ? loadedCatalog ?? get("/api/revisions", {}, { project_id: project })
      : null,
    project ? get("/api/projects/{project}/classes", context) : [],
    project ? get("/api/projects/{project}/rules", context) : [],
    key
      ? get("/api/projects/{project}/revisions/{key}/occurrences", context)
      : [],
    key ? get("/api/projects/{project}/revisions/{key}/events", context) : [],
    key
      ? get("/api/projects/{project}/revisions/{key}/validation", context)
      : null,
  ]);
  if (
    project &&
    (!p ||
      models.some((x) => x.project_id !== project) ||
      catalog?.items.some((x) => x.project_id !== project) ||
      status?.history.some(
        (x) =>
          x.revision_id !== key ||
          x.model_id !== model ||
          x.project_id !== project
      ))
  )
    throw new Problem(404);
  return {
    ids,
    p,
    owner,
    write,
    context,
    model,
    get,
    signal,
    send: writer(signal, identity.csrf),
    identity,
    dashboard,
    members,
    models,
    classes,
    rules,
    components,
    events,
    status,
    rows: catalog?.items ?? [],
  };
}
export type Data = Awaited<ReturnType<typeof loadWorkspace>>;
type Props = {
  library: React.ReactNode;
  reviewData?: import("./reviewData").ReviewData;
  inspection?: import("./Inspector").Initial;
  data: Data;
  result?: Revision;
  pinned?: import("./wire").Bundle;
  notice: string;
  active: () => boolean;
  refresh: (msg: string) => void;
};
export type Controls = Data &
  Pick<Props, "active" | "refresh"> & {
    act: (job: () => Promise<string | void>, processing?: string) => void;
  };
export const val = (f: FormData, name: string) =>
  String(f.get(name) ?? "").trim();
export function submit(action: (form: FormData) => void) {
  return (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    action(new FormData(e.currentTarget));
  };
}
function Name({
  project = false,
  focus = false,
}: {
  project?: boolean;
  focus?: boolean;
}) {
  return (
    <label>
      {project ? "Project name" : "Model name"}
      <input
        autoFocus={focus}
        required
        maxLength={80}
        name="name"
        pattern=".*\S.*"
        aria-describedby="entryHelp formIssues"
      />
    </label>
  );
}
function Minimum({ value }: { value?: number | null }) {
  return (
    <div className="gapField">
      <label>
        Minimum gap between parts (mm)
        <input
          type="number"
          required
          min={0}
          max={10000}
          step="any"
          name="minimum"
          defaultValue={value ?? ""}
          aria-describedby="gapHelp formIssues"
        />
      </label>
      <p id="gapHelp">
        Enter the smallest gap required between parts, from 0 to 10,000 mm. More
        specific rules can override this project default.
      </p>
      <details>
        <summary>What is clearance?</summary>
        <p>
          Use the required space between parts from your drawing or design
          requirements. If unsure, ask the person responsible for the design.
          This rule is separate from measured distances, overall size and
          manufacturing tolerance.
        </p>
      </details>
    </div>
  );
}
function Create({
  c,
  project = false,
  first = false,
  reset,
}: {
  c: Controls;
  project?: boolean;
  first?: boolean;
  reset: () => void;
}) {
  const [visible, toggle] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  function close() {
    toggle(false);
    reset();
    trigger.current?.focus();
  }
  return (
    <>
      {!first && (
        <button
          type="button"
          className="createAction"
          ref={trigger}
          aria-expanded={visible}
          onClick={() => {
            if (visible) close();
            else toggle(true);
          }}
        >
          {project ? (
            <FolderPlus size={19} aria-hidden />
          ) : (
            <Plus size={19} aria-hidden />
          )}
          {project ? "New project" : "New model"}
        </button>
      )}
      {(first || visible) && (
        <div className="startGrid">
          <form
            className="nameForm"
            onKeyDown={(e) => {
              if (e.key === "Escape" && !first) {
                e.preventDefault();
                close();
              }
            }}
            onSubmit={submit((f) =>
              c.act(async () => {
                const name = val(f, "name");
                if (project) {
                  const row = await c.send("POST /api/projects", {
                    name,
                    minimum: Number(f.get("minimum")),
                  });
                  if (
                    c.active() &&
                    row.name === name &&
                    row.minimum === Number(f.get("minimum"))
                  )
                    location.hash = link([row.id]);
                  else throw Error();
                } else {
                  const m = await c.send(
                    "POST /api/projects/{project}/models",
                    { name },
                    c.context
                  );
                  if (
                    c.active() &&
                    m.project_id === c.context.project &&
                    m.name === name
                  )
                    location.hash = link([c.context.project, m.id]);
                  else throw Error();
                }
              })
            )}
          >
            <h2>
              {first
                ? "Create your first model"
                : project
                ? "Project details"
                : "Name your model"}
            </h2>
            <p id="entryHelp">
              {project
                ? "Choose a name for the designs and requirements you’ll keep together."
                : "A model groups the versions of one part or assembly. After you name it, upload its STEP file."}
            </p>
            <Name project={project} focus={!first} />
            {project && <Minimum />}
            <div className="entryTools">
              <button>
                {project ? "Create project" : "Create model"}
                <ArrowRight size={18} aria-hidden />
              </button>
              {!first && (
                <button type="button" className="quiet" onClick={close}>
                  Cancel
                </button>
              )}
            </div>
          </form>
          {!project && (
            <div className="guide">
              <Box size={24} aria-hidden />
              <h3>From design to results</h3>
              <ol>
                <li aria-current="step">Name model</li>
                <li>Upload STEP file</li>
                <li>Inspect results</li>
              </ol>
              <p>
                Default clearance ·{" "}
                {c.p?.minimum == null ? "Not configured" : c.p.minimum + " mm"}
              </p>
              <button className="quiet" onClick={() => openSettings()}>
                View clearance rules
              </button>
            </div>
          )}
        </div>
      )}
    </>
  );
}
function openSettings() {
  const el = document.querySelector<HTMLDetailsElement>("#settings");
  if (el) {
    el.open = true;
    el.querySelector("summary")?.focus();
    el.scrollIntoView({ block: "start" });
  }
}
function Members({ c }: { c: Controls }) {
  const { send, members, context, act } = c;
  const roleSelect = (role?: Grant["role"]) => (
    <label>
      Role
      <select name="role" defaultValue={role ?? "viewer"}>
        {["viewer", "engineer", "reviewer", "owner"].map((r) => (
          <option key={r}>{r}</option>
        ))}
      </select>
    </label>
  );
  function grant(f: FormData, uid = val(f, "uid")) {
    act(async () => {
      await send(
        "PUT /api/projects/{project}/members/{uid}",
        { role: val(f, "role") as Grant["role"] },
        { ...context, uid }
      );
      return "Membership updated.";
    });
  }
  return (
    <details className="members">
      <summary>Members and roles</summary>
      <p>
        Ask the account holder for the User UUID shown in their account details,
        or request it from the operator who created their account. Keep at least
        one owner. Reviewer role alone does not qualify a reviewer. Manage
        reviewer designations separately in the model review.
      </p>
      <form onSubmit={submit((f) => grant(f))}>
        <label>
          User UUID
          <input name="uid" pattern="[a-fA-F0-9\-]{36}" required />
        </label>
        {roleSelect()}
        <button>Assign role</button>
      </form>
      {members.map((m) => (
        <form
          aria-label={"Membership for " + m.user_id}
          key={m.user_id}
          onSubmit={submit((f) => grant(f, m.user_id))}
        >
          <strong>
            {m.user_id}
            {m.user_id === c.identity.id ? " (you)" : ""} · {m.role}
          </strong>
          {roleSelect(m.role)}
          <button>Change role</button>
          <button
            type="button"
            className="danger"
            onClick={() => {
              if (confirm("Remove " + m.user_id + " from " + c.p?.name + "?"))
                act(async () => {
                  await send(
                    "DELETE /api/projects/{project}/members/{uid}",
                    undefined,
                    { ...context, uid: m.user_id }
                  );
                  return "Member removed.";
                });
            }}
          >
            Remove member
          </button>
        </form>
      ))}
    </details>
  );
}
function Counts({ t }: { t: Totals }) {
  const rows = (groups: Totals["by_kind"]) =>
    Object.entries(groups).map(([group, states]) => (
      <tr key={group}>
        <th>{group}</th>
        <td>
          {Object.entries(states)
            .map(([k, v]) => k + " " + v)
            .join(" · ")}
        </td>
      </tr>
    ));
  return (
    <>
      <div className="stats">
        <div className="metrics">
          {(
            [
              ["Checks", t.checks, SquareCheck],
              ["Failed", t.states.failed ?? 0, CircleX],
              ["For review", t.states.review ?? 0, Eye],
              ["Incomplete", t.states.incomplete ?? 0, Hourglass],
            ] as const
          ).map(([name, n, Icon]) => (
            <div key={name}>
              <Icon aria-hidden />
              <strong>{n}</strong>
              {name}
            </div>
          ))}
        </div>
        <div className="rate">
          <span>
            Pass rate ·{" "}
            {t.binary_denominator
              ? (t.states.passed ?? 0) +
                " of " +
                t.binary_denominator +
                " passed"
              : "No pass or fail results yet"}
          </span>
          {!!t.binary_denominator && t.pass_rate != null && (
            <strong>{rate(t.pass_rate, t.binary_denominator)}</strong>
          )}
        </div>
      </div>
      <p className="scopeNote">
        Checks with a pass or fail result: {t.binary_denominator}. Only these
        count toward the pass rate. {scopeNote(t)} Passing checks does not grant
        approval. Review is separate.
      </p>
      <details className="breakdown">
        <summary>Outcomes by type and severity</summary>
        <div className="aux">
          {Object.entries({
            "Static findings": t.static_findings,
            "Obstacle rows": t.obstacle_rows,
            Nonpassing: t.nonpassing_checks,
            "Awaiting contact review": t.states.review ?? 0,
            Unrequested: t.unrequested,
          }).map(([k, v]) => (
            <div key={k}>
              {k}
              <strong>{v}</strong>
            </div>
          ))}
        </div>

        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th scope="col">Category</th>
                <th scope="col">Outcomes</th>
              </tr>
            </thead>
            <tbody>
              {rows({
                Outcomes: Object.fromEntries(
                  [
                    "passed",
                    "failed",
                    "review",
                    "incomplete",
                    "unsupported",
                    "failed_to_compute",
                  ].map((x) => [x, t.states[x] ?? 0])
                ),
              })}
              <tr>
                <th colSpan={2}>By check type</th>
              </tr>
              {rows(t.by_kind)}
              <tr>
                <th colSpan={2}>By severity</th>
              </tr>
              {rows(t.by_severity)}
            </tbody>
          </table>
        </div>
      </details>
    </>
  );
}
function Summary({ c }: { c: Controls }) {
  const [expanded, expand] = useState(false);
  const [d, set] = useState<Dashboard | null>(c.dashboard);
  const [base, choose] = useState("");
  const [revision, select] = useState("");
  const [options, list] = useState<string[]>([]);
  const [message, note] = useState("");
  const epoch = useRef(0);
  async function scope(r: string, b: string) {
    const n = ++epoch.current;
    select(r);
    choose(b);
    set(null);
    note("Loading summary…");
    if (!b) list([]);
    try {
      const query: Record<string, string> = {};
      if (r) query.revision = r;
      if (b) query.baseline = b;
      const response = await c.get(
        "/api/projects/{project}/dashboard",
        c.context,
        query
      );
      const model = c.rows.find((row) => row.id === r)?.model_id;
      const history =
        r && !b
          ? await Promise.all(
              c.rows
                .filter((row) => row.model_id === model)
                .map((row) =>
                  c.get("/api/projects/{project}/revisions/{key}/validation", {
                    ...c.context,
                    key: row.id,
                  })
                )
            )
          : [];
      if (c.active() && epoch.current === n) {
        set(response);
        if (!b) list(history.flatMap((s) => s.history.map((h) => h.id)));
        note("");
      }
    } catch (e) {
      if (c.active() && epoch.current === n) {
        if (e instanceof Problem && [401, 403, 404].includes(e.status))
          c.refresh("Check access.");
        else
          note(
            "Summary unavailable. Choose a compatible earlier baseline or refresh."
          );
      }
    }
  }
  return (
    <section className="dashboard">
      <div className="dashboardTools">
        <div>
          <h2>Project dashboard</h2>
          {d && (
            <p>
              Project totals · {countLabel(d.models, "model")} ·{" "}
              {countLabel(d.revisions, "version")}
            </p>
          )}
        </div>
        {c.rows.length > 0 && (
          <label>
            Check scope
            <select
              value={revision}
              onChange={(e) => scope(e.target.value, "")}
            >
              <option value="">Latest revision of each model</option>
              {c.rows.map((r) => (
                <option
                  key={r.id}
                  value={r.id}
                  label={
                    r.model +
                    " · R" +
                    r.number +
                    (c.rows.some(
                      (other) =>
                        other.id !== r.id &&
                        other.model === r.model &&
                        other.number === r.number
                    )
                      ? " · " + r.id.slice(0, 8)
                      : "")
                  }
                />
              ))}
            </select>
          </label>
        )}
        <button className="quiet" onClick={() => c.refresh("")}>
          <RefreshCw size={16} aria-hidden /> Refresh workspace
        </button>
      </div>
      {!d && !message && <p role="status">Loading results…</p>}
      {d &&
        !revision &&
        !c.model &&
        d.revisions === 0 &&
        !c.rows.length &&
        d.models === c.models.length &&
        d.models > 0 && (
          <p className="nextVersion">
            No versions yet.{" "}
            {!c.write ? (
              "An owner or engineer can upload a STEP file."
            ) : d.models === 1 ? (
              <a
                className="resumeUpload"
                href={link([c.context.project, c.models[0].id])}
              >
                Upload STEP to {c.models[0].name}
              </a>
            ) : (
              "Choose the intended model below to upload a STEP file."
            )}
          </p>
        )}
      {d && revision && !d.counts.checks && <p>No checks in this filter.</p>}
      {d?.selections.some((x) => x.stale) && (
        <p>Some results need rechecking. See revision scope for details.</p>
      )}
      {d?.selections.some((x) => !x.bundle_id) && (
        <p>Saved results are unavailable for at least one selected version.</p>
      )}
      {!!revision && (
        <p className="recordId">
          Revision ID · {revision}
          {base && <> · Bundle {base}</>}
        </p>
      )}
      {!!revision && (
        <label>
          Baseline bundle
          <select
            value={base}
            onChange={(e) => scope(revision, e.target.value)}
          >
            <option value="">None</option>
            {options.map((id) => (
              <option key={id}>{id}</option>
            ))}
          </select>
        </label>
      )}
      {message && <p role="status">{message}</p>}
      {d && (
        <>
          <Counts t={d.counts} />
          {d.changes && (
            <p>
              Baseline {d.changes.baseline} → {d.changes.target} · Geometry
              changed: {String(d.changes.geometry_changed)} · Scope changed:{" "}
              {String(d.changes.scope_changed)} · Classification changed:{" "}
              {String(d.changes.classification_changed)}
            </p>
          )}
          {!!d.selections.length && (
            <details onToggle={(event) => expand(event.currentTarget.open)}>
              <summary>
                Revision scope and bundle identities ({d.selections.length})
              </summary>
              {expanded &&
                d.selections.map((s) => (
                  <article key={s.revision_id}>
                    <a
                      href={link([
                        c.context.project,
                        s.model_id,
                        s.revision_id,
                      ])}
                    >
                      {c.models.find((m) => m.id === s.model_id)?.name} ·{" "}
                      {s.revision_id}
                    </a>
                    <p>
                      {s.historical ? "Historical" : "Current"} ·{" "}
                      {s.stale ? "Stale" : "Up to date"} · Review {s.review} ·
                      Bundle {s.bundle_id ?? "Unavailable"}
                    </p>
                  </article>
                ))}
            </details>
          )}
        </>
      )}
    </section>
  );
}
export function Workspace({
  library,
  reviewData,
  inspection,
  data,
  result,
  pinned,
  notice,
  active,
  refresh,
}: Props) {
  const [busy, set] = useState("");
  const [error, fail] = useState("");
  const lock = useRef(false);
  const [issues, listIssues] = useState<{ id: string; message: string }[]>([]);
  function invalid(form: HTMLFormElement) {
    const fields = Array.from(form.elements).filter(
      (x): x is HTMLInputElement | HTMLSelectElement =>
        x instanceof HTMLInputElement || x instanceof HTMLSelectElement
    );
    listIssues(
      fields
        .filter((x) => !x.validity.valid)
        .map((x) => {
          if (!x.id) x.id = "field-" + crypto.randomUUID();
          return {
            id: x.id,
            message:
              (x.labels?.[0]?.firstChild?.textContent?.trim() || x.name) +
              " · " +
              x.validationMessage,
          };
        })
    );
  }
  const { p, context, owner, write, send, model, rows, status, ids } = data;
  const { key, project } = context;
  async function act(
    job: () => Promise<string | void>,
    processing = "Saving…"
  ) {
    if (lock.current || !active()) return;
    lock.current = true;
    set(processing);
    fail("");
    try {
      const msg = await job();
      if (active() && msg) refresh(msg);
    } catch (e) {
      if (!active()) return;
      const code = e instanceof Problem ? e.status : -1;
      if ([401, 403, 404, 409].includes(code))
        refresh(
          code === 409
            ? "Conflict. Data reloaded. Check the current version."
            : "Access changed or resource unavailable."
        );
      else
        fail(
          e instanceof Problem
            ? code === 422
              ? "Invalid input. Check the fields and STEP geometry."
              : e.message + ". Check server state before retrying."
            : "Operation could not be verified. Refresh before retrying."
        );
    } finally {
      if (active()) {
        lock.current = false;
        set("");
      }
    }
  }
  const c = { ...data, act, active, refresh };
  const reset = () => {
    listIssues([]);
    fail("");
  };
  const revisions = rows.filter((r) => r.model_id === model);
  const rev = revisions.find((r) => r.id === key);
  return (
    <div
      className="work"
      onInvalidCapture={(e) => {
        const f = (e.target as HTMLInputElement).form;
        if (f && !inspection && !reviewData) invalid(f);
      }}
      onInputCapture={(e) => {
        const f = (e.target as HTMLInputElement).form;
        if (f && issues.length) invalid(f);
      }}
    >
      {!!issues.length && (
        <div id="formIssues" className="issues" role="alert">
          Check these fields
          <ul>
            {issues.map((i) => (
              <li key={i.id}>
                <button
                  className="quiet"
                  onClick={() => document.getElementById(i.id)?.focus()}
                >
                  {i.message}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="updates" aria-live="polite">
        {busy || error || notice}
        {busy && <progress aria-label="Processing" />}
        {!busy && (inspection || reviewData) && (
          <button onClick={() => refresh("")}>Refresh workspace</button>
        )}
      </div>
      <fieldset disabled={!!busy}>
        {reviewData && result ? (
          <Review c={c} r={result} b={pinned} data={reviewData} />
        ) : inspection && result ? (
          <Suspense fallback={<p>Opening inspection...</p>}>
            <Inspection c={c} r={result} bundle={pinned} initial={inspection} />
          </Suspense>
        ) : !p ? (
          <section className="projectShelf">
            <div className="libraryHead">
              <h1>Projects</h1>
              <button
                className="quiet"
                aria-label="Refresh workspace"
                onClick={() => refresh("")}
              >
                <RefreshCw size={16} aria-hidden /> Refresh
              </button>
              <Create c={c} project reset={reset} />
            </div>
            {library}
            <details>
              <summary>Account details</summary>
              <div className="copyIdRow">
                <span className="recordId">User UUID · {data.identity.id}</span>
                <button
                  type="button"
                  className="copyBtn"
                  onClick={() =>
                    void navigator.clipboard?.writeText(data.identity.id)
                  }
                >
                  Copy ID
                </button>
              </div>
            </details>
          </section>
        ) : (
          <>
            {!model && (
              <>
                {data.models.length > 0 && <Summary c={c} />}
                <section id="models" tabIndex={-1}>
                  <div className="libraryHead">
                    <h2>Models</h2>
                    {!data.models.length && (
                      <button
                        className="quiet"
                        aria-label="Refresh workspace"
                        title="Refresh workspace"
                        onClick={() => refresh("")}
                      >
                        <RefreshCw size={18} aria-hidden />
                      </button>
                    )}
                    <button className="quiet" onClick={openSettings}>
                      <Settings size={17} aria-hidden /> Settings
                    </button>
                    {write && data.models.length > 0 && (
                      <Create c={c} reset={reset} />
                    )}
                  </div>
                  {!data.models.length &&
                    (data.rows.length || data.dashboard?.models !== 0 ? (
                      <p role="alert">
                        The model list changed. Refresh the workspace.
                      </p>
                    ) : write ? (
                      <Create c={c} first reset={reset} />
                    ) : (
                      <p>
                        No models yet. Ask an owner or engineer to create a
                        model and upload a STEP file.
                      </p>
                    ))}
                  {library}
                </section>
                <details id="settings">
                  <summary>Project settings</summary>
                  <section className="settings">
                    <h2>Clearance rules</h2>
                    <p>
                      Default clearance ·{" "}
                      {p.minimum == null ? "Not configured" : p.minimum + " mm"}
                    </p>
                    {owner && (
                      <>
                        <p>
                          Changing this rule affects future checks. Reevaluate
                          each affected version to see new results. Saved
                          decisions stay attached to the original checks.
                        </p>
                        <form
                          onSubmit={submit((f) =>
                            act(async () => {
                              await send(
                                "PATCH /api/projects/{project}",
                                { minimum: Number(f.get("minimum")) },
                                context
                              );
                              return "Minimum saved. Reevaluate affected versions to check the new rule.";
                            })
                          )}
                        >
                          <Minimum value={p.minimum} />
                          <button>Update minimum</button>
                        </form>
                        <Members c={c} />
                      </>
                    )}
                    <details>
                      <summary>Technical details</summary>Project ID · {project}
                    </details>
                  </section>
                  <Rules c={c} />
                </details>
              </>
            )}
            {model && !key && (
              <section className="modelPage">
                {revisions.length > 0 && (
                  <h2 className="lineage">
                    <GitBranch size={20} aria-hidden /> Version history
                  </h2>
                )}
                {!revisions.length && !write && (
                  <p>Ask an owner or engineer to upload the first STEP file.</p>
                )}
                {revisions.map((r) => (
                  <article className="revisionRow" key={r.id}>
                    <a href={link([project, model, r.id])}>
                      R{r.number} · {r.filename}
                    </a>{" "}
                    <time dateTime={r.created} title={r.created}>
                      {utc(r.created)}
                    </time>
                    <button
                      onClick={() =>
                        act(async () => {
                          const history = await c.get(
                            "/api/projects/{project}/revisions/{key}/validation",
                            { project, key: r.id }
                          );
                          const b = exactEvaluation(history, r);
                          if (active())
                            location.hash = b
                              ? inspect([project, model, r.id, b.run_id], b.id)
                              : link([project, model, r.id]);
                        }, "Loading model…")
                      }
                    >
                      View in 3D · R{r.number}
                    </button>
                    <details>
                      <summary>Technical details</summary>
                      <div className="copyIdRow">
                        <span className="recordId">Revision ID · {r.id}</span>
                        <button
                          type="button"
                          className="copyBtn"
                          onClick={() =>
                            void navigator.clipboard?.writeText(r.id)
                          }
                        >
                          Copy ID
                        </button>
                      </div>
                      <span className="recordId">
                        Parent · {r.parent_id ?? "Initial"}
                      </span>
                    </details>
                  </article>
                ))}
                {write && (
                  <>
                    <Upload notice={notice} c={c} revisions={revisions} />
                    {busy && <p aria-hidden="true">{busy}</p>}
                  </>
                )}
              </section>
            )}
            {rev && status && (
              <section className="history">
                <h2>Validation history</h2>
                <p>
                  Each evaluation saves its checks together as a bundle. Choose
                  a bundle to inspect the design or compare versions.
                </p>
                <p>
                  Revision ID · {rev.id}
                  <br />
                  Parent {rev.parent_id ?? "Initial"}
                  <br />
                  SHA-256 {rev.digest}
                </p>
                {write && (
                  <a download href={"/api/revisions/" + key + "/source"}>
                    Download original STEP
                  </a>
                )}
                <p>
                  {status.head ? "Latest revision" : "Earlier revision"} ·{" "}
                  {status.stale
                    ? "Stale or missing evaluation"
                    : "Current configuration"}{" "}
                  · Unrequested:{" "}
                  {status.not_requested.map(checkKindLabel).join(", ") ||
                    "none"}
                </p>
                {status.history.map((h) => (
                  <article key={h.id}>
                    <a href={link([project, model, key, h.run_id], h.id)}>
                      {status.latest === h.id
                        ? "Latest bundle"
                        : "Prior bundle"}{" "}
                      {h.id}
                    </a>{" "}
                    · Run {h.run_id}{" "}
                    <a href={review([project, model, key, h.run_id], h.id)}>
                      Review bundle
                    </a>{" "}
                    <a href={inspect([project, model, key, h.run_id], h.id)}>
                      Inspect bundle
                    </a>{" "}
                    · {h.created}
                  </article>
                ))}
                {write && (
                  <button
                    onClick={() =>
                      act(async () => {
                        const b = await send(
                          "POST /api/projects/{project}/revisions/{key}/validation",
                          {
                            configuration: status.configuration,
                            request_key: crypto.randomUUID(),
                          },
                          context
                        );
                        if (active()) {
                          const url = link(
                            [project, model, key, b.run_id],
                            b.id
                          );
                          if (location.hash === url)
                            return "Existing evaluation retrieved.";
                          location.hash = url;
                        }
                      }, "Reevaluating all configured checks…")
                    }
                  >
                    Reevaluate
                  </button>
                )}
              </section>
            )}
            {pinned && (
              <section>
                <h2>Selected validation bundle</h2>
                <p>
                  {pinned.id} · {pinned.created} ·{" "}
                  {pinned.id === status?.latest && !status.stale
                    ? "Latest for this revision"
                    : "Historical evidence"}{" "}
                  · {pinned.retryable ? "Retry available" : "Recorded"}
                </p>
                <p>
                  Checks refer to this bundle only. The project dashboard has
                  its own scope.
                </p>
                {pinned.snapshot.checks.map((check) => (
                  <article key={check.kind + check.subject}>
                    {check.kind} · {check.state} ·{" "}
                    {check.required ? "Required" : "Optional"} ·{" "}
                    {check.severity} · {check.subject} {check.reason}
                  </article>
                ))}
                <p>
                  Not requested:{" "}
                  {pinned.snapshot.not_requested
                    .map(checkKindLabel)
                    .join(", ") || "none"}
                </p>
              </section>
            )}
            {result && <a href={review(ids, pinned?.id)}>Compare and review</a>}
            {result && <Measurements result={result} finding={ids[4]} />}
            {key && <Components c={c} />}
            {model && revisions.length > 0 && <Summary c={c} />}
            {model && <Rules c={c} />}
          </>
        )}
      </fieldset>
    </div>
  );
}
