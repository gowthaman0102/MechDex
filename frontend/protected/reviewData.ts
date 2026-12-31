import type { Data } from "./workspace";
import type {
  Revision,
  Bundle,
  Audit,
  Difference,
  Comparison,
  PathEvidence,
} from "./wire";
import { earlier, headersOK, type Choice } from "./reviewCore";
import { Problem, request } from "./api";

function ensure(valid: unknown): asserts valid {
  if (!valid) throw new Problem(404);
}
export async function auditPages(c: Data) {
  const rows: Audit[] = [];
  let last = 0;
  for (;;) {
    const page = await c.get("/api/projects/{project}/audit", c.context, {
      after: String(last),
    });
    for (const x of page) {
      ensure(x.project_id === c.context.project && x.id > last);
      last = x.id;
      rows.push(x);
    }
    if (page.length < 100) return rows;
  }
}
export async function loadReview(
  c: Data,
  r: Revision,
  b: Bundle | undefined,
  route: { base: string; filter: string }
) {
  const { get, context: ctx, model } = c;
  const project = ctx.project,
    manager = c.owner || c.p?.role === "reviewer";
  const items = c.rows
    .filter((x) => x.model_id === model && x.project_id === project)
    .sort((a, b) => a.number - b.number);
  const choices: Choice[] = [];
  for (const row of items) {
    const key = row.id;
    const [status, runs] = await Promise.all([
      key === ctx.key && c.status
        ? c.status
        : get("/api/projects/{project}/revisions/{key}/validation", {
            project,
            key,
          }),
      get("/api/revisions/{key}/runs", { key }),
    ]);
    for (const h of status.history) {
      ensure(
        h.project_id === project &&
          h.model_id === model &&
          h.revision_id === key &&
          runs.some((run) => run.id === h.run_id)
      );
      choices.push({
        id: h.id,
        key,
        run: h.run_id,
        number: row.number,
        seq: h.seq,
        bundle: h.id,
        time: h.created,
        configuration: h.configuration,
      });
    }
    runs.forEach((v, seq) => {
      ensure(v.revision_id === key);
      choices.push({
        id: v.id,
        key,
        run: v.id,
        number: row.number,
        seq,
        bundle: "",
        time: v.evaluated_at ?? row.created,
        configuration: v.configuration,
      });
    });
  }
  const selected = choices.find(
    (x) => x.id === (b?.id ?? r.run_id) && x.key === r.id && x.run === r.run_id
  );
  ensure(selected);
  function verify(x: Bundle, v: Choice) {
    const s = x.snapshot.static;
    ensure(
      x.id === v.id &&
        x.configuration === v.configuration &&
        x.model_id === model &&
        x.project_id === project &&
        x.revision_id === v.key &&
        x.run_id === v.run &&
        s.run_id === v.run &&
        s.id === v.key &&
        s.model_id === model &&
        s.project_id === project &&
        s.digest === items.find((row) => row.id === v.key)?.digest &&
        x.snapshot.motions.every(
          (m) => m.revision_id === v.key && m.project_id === project
        )
    );
  }
  if (b) verify(b, selected);
  let prior: Bundle | undefined,
    previous: Revision | undefined,
    difference: Difference | undefined,
    comparison: Comparison | undefined;
  if (route.base) {
    const base = choices.find((x) => x.id === route.base);
    ensure(base && earlier(base, selected));
    if (b) {
      prior = await get("/api/projects/{project}/bundles/{bundle}", {
        project,
        bundle: base.id,
      });
      verify(prior, base);
      difference = await get(
        "/api/projects/{project}/bundles/{bundle}/compare/{baseline}",
        { project, bundle: b.id, baseline: base.id }
      );
      ensure(difference.baseline === base.id && difference.target === b.id);
      if ("rows" in difference.static)
        comparison = difference.static as unknown as Comparison;
    } else {
      previous = await get(
        "/api/revisions/{key}",
        { key: base.key },
        { run_id: base.run }
      );
      ensure(
        previous.id === base.key &&
          previous.run_id === base.run &&
          previous.model_id === model &&
          previous.project_id === project
      );
      comparison = await get(
        "/api/revisions/{key}/compare/{base}",
        { key: r.id, base: base.key },
        { run_id: r.run_id, base_run_id: base.run }
      );
    }
    if (comparison)
      ensure(
        comparison.target === r.id &&
          comparison.baseline === base.key &&
          comparison.baseline_run === base.run &&
          comparison.target_run === r.run_id
      );
  }
  const [events, designations, members, decisions] = await Promise.all([
    manager ? auditPages(c) : [],
    manager ? get("/api/projects/{project}/designations", ctx) : [],
    c.owner ? get("/api/projects/{project}/members", ctx) : [],
    b
      ? get("/api/projects/{project}/bundles/{bundle}/decisions", {
          project,
          bundle: b.id,
        })
      : [],
  ]);
  ensure(
    decisions.every(
      (d, i) =>
        d.bundle_id === b?.id &&
        d.project_id === project &&
        d.model_id === model &&
        d.version === i + 1
    ) && designations.every((x) => x.project_id === project)
  );
  return {
    choices,
    selected,
    prior,
    previous,
    difference,
    comparison,
    events,
    designations,
    members,
    decisions,
    manager,
    route,
  };
}
export type ReviewData = Awaited<ReturnType<typeof loadReview>>;

export async function download(
  c: Data,
  b: Bundle,
  v: number | PathEvidence | null,
  active: () => boolean
) {
  const project = b.project_id,
    key = b.revision_id,
    html = typeof v === "number",
    motion = typeof v === "object" && v;
  const path = html
    ? "/api/projects/" + project + "/bundles/" + b.id + "/report"
    : motion
    ? "/api/projects/" +
      project +
      "/revisions/" +
      key +
      "/path-results/" +
      motion.id +
      "/evidence"
    : "/api/revisions/" + key + "/evidence";
  const name =
    "MechDex-" +
    (html ? b.id + "-v" + v + ".html" : (motion ? motion.id : key) + ".json");
  const mime = html ? "text/html" : "application/json";
  const response = await request<Response>(path, {
    attachment: true,
    signal: c.signal,
    query: html
      ? { decision_version: String(v) }
      : motion
      ? undefined
      : { run_id: b.run_id },
  });
  if (!headersOK(response.headers, mime, name, !!motion))
    throw new Problem(502);
  const blob = await response.blob();
  const body = await blob.text();
  if (!active()) return;
  if (html) {
    if (
      !body.startsWith("<!doctype html>") ||
      ![
        b.id,
        b.run_id,
        key,
        b.configuration,
        "<th>decision version</th><td>" + v + "</td>",
      ].every((x) => body.includes(x))
    )
      throw new Problem(502);
  } else {
    const data = JSON.parse(body);
    const expected = motion || b.snapshot.static;
    if (
      data.id !== expected.id ||
      data.project_id !== project ||
      data.run_id !== expected.run_id ||
      (motion
        ? data.revision_id !== key ||
          data.spec_id !== motion.spec_id ||
          data.configuration !== motion.configuration ||
          !Array.isArray(data.obstacles)
        : data.digest !== b.snapshot.static.digest ||
          data.model_id !== b.model_id ||
          !Array.isArray(data.pairs))
    )
      throw new Problem(502);
  }
  // Recheck the cookie and current export permission after the body has arrived.
  const user = await c.get("/api/me");
  const list = await c.get("/api/projects");
  if (!active()) return;
  if (
    user.id !== c.identity.id ||
    !list.some(
      (x) => x.id === project && x.role === c.p?.role && x.role !== "viewer"
    )
  )
    throw new Problem(403);
  const url = URL.createObjectURL(blob);
  try {
    const el = document.createElement("a");
    el.href = url;
    el.download = name;
    el.click();
  } finally {
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
}
