import { forgetOrigin } from "./Review";
import { forget, bound } from "./inspection";
import { clearAiStatusCache } from "./useAiStatus";
import { loadReview } from "./reviewData";
import { Workspace, loadWorkspace } from "./workspace";
import { useLayoutEffect, useRef, useState, type FormEvent } from "react";
import { createRoot } from "react-dom/client";
import { flushSync } from "react-dom";
import {
  PanelLeft,
  Search,
  FolderOpen,
  UserRound,
  ArrowRight,
  X,
  House,
  Scan,
  Columns2,
  ClipboardCheck,
  ChevronRight,
  LogOut,
  Box,
} from "lucide-react";
import { Gate, Problem, login, logout, reader } from "./api";
import { parse, link, inspect, review } from "./routes";
import type { Project, Identity, Credentials } from "./wire";
import "@fontsource-variable/inter";
import "./workspace.css";
import "./design.css";
import "./journey.css";

type Item = {
  name: string;
  href: string;
  detail?: string;
  statusText?: string;
  statusTone?: "clear" | "warn" | "blocked" | "info" | "neutral";
  revText?: string;
  timestamp?: string;
  actionText?: string;
};
type View = {
  loadedModels?: import("./wire").Model[];
  loadedCatalog?: import("./wire").Catalog;
  opening?: boolean;
  inspecting?: boolean;
  workspace?: React.ReactNode;
  result?: import("./wire").Revision;
  pinned?: import("./wire").Bundle;
  title: string;
  note: string;
  items?: Item[];
  crumbs?: Item[];
  alert?: boolean;
};
const home = link([]);
const gate = new Gate();
const root = createRoot(document.getElementById("root")!);
const marker = "mechdex.session-change";
let user: Identity | undefined;
let projects: Project[] = [];
let phase: "checking" | "in" | "out" | "login" | "logout" | "error" | "locked" =
  "checking";
let selected = "";
let view: View = { title: "Checking session", note: "Please wait…" };
const locked = () =>
  localStorage.getItem(marker)?.startsWith("locked:") === true;
function announce(event: string) {
  localStorage.setItem(marker, event + ":" + crypto.randomUUID());
}
function discard() {
  history.replaceState(null, "", location.pathname + home);
}
function clear(retainView = false) {
  clearAiStatusCache();
  if (!retainView) {
    forget();
    forgetOrigin();
    lastModel = undefined;
    pendingJump = undefined;
  }
  user = undefined;
  projects = [];
  selected = "";
}
function routeLink(r: import("./wire").Revision, b?: import("./wire").Bundle) {
  const current = parse(location.hash);
  return current && <a href={inspect(current.ids, b?.id)}>Inspect in 3D</a>;
}
function paint(next: View) {
  view = next;
  document.title = next.title ? `MechDex · ${next.title}` : "MechDex";
  flushSync(() => root.render(<App />));
}
function lock() {
  clear();
  discard();
  phase = "locked";
  paint({
    title: "Workspace locked",
    note: "Sign-out is unconfirmed. The server session may still be active.",
    alert: true,
  });
}
function signedOut(message = "") {
  clear();
  phase = "out";
  paint({ title: "Sign in", note: message, alert: !!message });
}
const missing = () => new Problem(404);

async function lookup(
  signal: AbortSignal,
  route: ReturnType<typeof parse>
): Promise<View> {
  if (!route)
    return {
      title: "Invalid link",
      note: "Choose a project to continue.",
      alert: true,
    };
  const { ids, bundle } = route;
  const [project, model, key, run, finding] = ids;
  const get = reader(signal);
  const crumbs: Item[] = [];
  const child = (name: string, id: string, detail?: string) => ({
    name,
    href: link([...ids, id], bundle),
    detail,
  });
  if (!project)
    return {
      title: "Projects",
      note: projects.length
        ? "Select a project to work on a design or check its results."
        : "No projects yet. A project groups your CAD models, their versions and shared clearance rules.",
      items: projects.map((p) => child(p.name, p.id, p.role)),
    };
  const p = projects.find((x) => x.id === project);
  if (!p) throw missing();
  const models = await get("/api/projects/{project}/models", { project });
  if (models.some((m) => m.project_id !== project)) throw missing();
  if (!model)
    return {
      loadedModels: models,
      title: p.name,
      note: models.length ? "Models" : "No models in this project.",
      items: models.map((m) => child(m.name, m.id, m.id)),
    };
  crumbs.push({ name: p.name, href: link([project]) });
  const m = models.find((x) => x.id === model && x.project_id === project);
  if (!m) throw missing();
  const catalog = await get("/api/revisions", {}, { project_id: project });
  const revisions = catalog.items.filter(
    (r) => r.model_id === model && r.project_id === project
  );
  if (!key)
    return {
      crumbs,
      loadedModels: models,
      loadedCatalog: catalog,
      title: m.name,
      note: revisions.length
        ? "Open a saved revision or upload a correction below."
        : "No revisions yet. Upload a STEP assembly to start validation.",
      items: revisions.map((r) =>
        child("R" + r.number + " · " + r.filename, r.id, r.id)
      ),
    };
  const revision = revisions.find((r) => r.id === key);
  if (!revision) throw missing();
  crumbs.push({ name: m.name, href: link(ids.slice(0, 2)) });
  const title = "R" + revision.number + " · " + revision.filename;
  const runs = await get("/api/revisions/{key}/runs", { key });
  if (!run)
    return {
      crumbs,
      loadedModels: models,
      loadedCatalog: catalog,
      title,
      note: runs.length ? "Choose an evaluation" : "No evaluations available.",
      items: runs.map((r) => child(r.id, r.id, r.engine)),
    };
  if (!runs.some((r) => r.id === run && r.revision_id === key)) throw missing();
  crumbs.push({ name: title, href: link(ids.slice(0, 3)) });
  let pinned: import("./wire").Bundle | undefined;
  if (bundle) {
    const b = await get("/api/projects/{project}/bundles/{bundle}", {
      project,
      bundle,
    });
    if (
      b.id !== bundle ||
      b.project_id !== project ||
      b.model_id !== model ||
      b.revision_id !== key ||
      b.run_id !== run
    )
      throw missing();
    pinned = b;
  }
  const result = await get("/api/revisions/{key}", { key }, { run_id: run });
  if (
    result.id !== key ||
    result.model_id !== model ||
    result.project_id !== project ||
    result.run_id !== run
  )
    throw missing();
  const scope = "Run " + run + (bundle ? " · Bundle " + bundle : "");
  if (!finding)
    return {
      loadedModels: models,
      loadedCatalog: catalog,
      result,
      pinned,
      crumbs,
      title: scope,
      note: result.pairs.length
        ? "Findings"
        : "No findings in this evaluation.",
      items: result.pairs.map((f) => child(f.id, f.id, f.status)),
    };
  const f = result.pairs.find((f) => f.id === finding);
  if (!f) throw missing();
  crumbs.push({
    name: scope,
    detail: "Saved results",
    href: link(ids.slice(0, 4), bundle),
  });
  return {
    crumbs,
    loadedModels: models,
    loadedCatalog: catalog,
    result,
    pinned,
    title: "Finding " + f.id,
    note: f.status + " · " + f.severity,
  };
}

async function restore(keep = false, notice = "") {
  if (phase === "logout" || phase === "login") return;
  const signal = gate.begin();
  if (locked()) return lock();
  const prior = user?.id;
  let hash = location.hash;
  const active = () =>
    gate.current(signal) && location.hash === hash && !locked();
  const route = parse(hash);
  selected = "";
  if (!keep) {
    clear(!!route?.inspection);
    phase = "checking";
  }
  paint({ opening: !user, title: "Checking access", note: "Please wait…" });
  try {
    const get = reader(signal);
    const identity = await get("/api/me");
    if (!active()) return;
    if (prior && prior !== identity.id) {
      clear();
      discard();
      return void restore();
    }
    user = identity;
    const list = await get("/api/projects");
    if (!active()) return;
    projects = list;
    phase = "in";
    const requested = route?.ids[0];
    if (lastModel && lastModel.project !== requested) lastModel = undefined;
    selected = list.find((p) => p.id === requested)?.id ?? "";
    paint({
      opening: !prior && !keep,
      title: "Loading workspace",
      note: "Checking resource access…",
    });
    const data = await lookup(signal, route);
    if (!active()) return;
    if (!route?.inspection && !route?.review) forgetOrigin();
    if (route && !data.alert) {
      const context = await loadWorkspace(
        signal,
        route.ids,
        list,
        identity,
        data.loadedModels,
        data.loadedCatalog
      );
      if (!active()) return;
      let viewer;
      if (route.inspection && data.result) {
        const { get, context: ctx } = context;
        const [all, specs, rules] = await Promise.all([
          get("/api/projects/{project}/revisions/{key}/path-results", ctx),
          get("/api/projects/{project}/revisions/{key}/paths", ctx),
          get("/api/projects/{project}/path-rules", ctx),
        ]);
        if (!active()) return;
        const { motion, part, obstacle } = route.inspection;
        const rows = data.pinned?.snapshot.motions ?? all;
        const row = rows.find((x) => x.id === motion);
        if (
          (motion && !row) ||
          (part && !context.components.some((x) => x.id === part))
        )
          throw missing();
        const evidence = row
          ? await get(
              "/api/projects/{project}/revisions/{key}/path-results/{result}",
              { ...ctx, result: motion }
            )
          : undefined;
        if (!active()) return;
        if (
          evidence &&
          (!bound(data.result, evidence, motion) ||
            row?.run_id !== evidence.run_id ||
            row.spec_id !== evidence.spec_id ||
            (obstacle &&
              !evidence.obstacles.some((x) => x.obstacle_id === obstacle)))
        )
          throw missing();
        viewer = {
          sync: (next: string) => {
            if (active() && hash !== next) {
              history.replaceState(history.state, "", next);
              hash = next;
            }
          },
          part,
          obstacle,
          rows,
          specs,
          rules,
          evidence,
        };
      }
      const reviewData =
        route.review && data.result
          ? await loadReview(context, data.result, data.pinned, route.review)
          : undefined;
      if (!active()) return;
      data.inspecting = !!route.inspection || !!reviewData;
      data.workspace = (
        <Workspace
          library={
            !route.ids[1] ? (
              <>
                {!selected && <p className="projectIntro">{data.note}</p>}
                <Library
                  models={!!selected}
                  items={(data.items ?? []).map((item) => {
                    if (!selected) return item;
                    const modelId = item.detail ?? "";
                    const revs = context.rows
                      .filter((r) => r.model_id === modelId)
                      .sort((a, b) => b.number - a.number);
                    const latest = revs[0];
                    const sel = context.dashboard?.selections.find(
                      (s) => s.model_id === modelId
                    );
                    const statusText = !latest
                      ? "No versions"
                      : sel?.stale
                      ? "Needs recheck"
                      : sel?.review === "approve"
                      ? "Approved"
                      : sel?.review === "reject"
                      ? "Rejected"
                      : sel?.review === "request_changes"
                      ? "Changes requested"
                      : "Pending review";
                    const statusTone: Item["statusTone"] = !latest
                      ? "neutral"
                      : sel?.stale
                      ? "warn"
                      : sel?.review === "approve"
                      ? "clear"
                      : sel?.review === "reject"
                      ? "blocked"
                      : sel?.review === "request_changes"
                      ? "warn"
                      : "info";
                    return {
                      ...item,
                      statusText,
                      statusTone,
                      revText: latest
                        ? `R${latest.number} · ${latest.filename}`
                        : undefined,
                      timestamp: latest?.created,
                      actionText: latest
                        ? `Open R${latest.number}`
                        : context.write
                        ? "Upload STEP"
                        : "Open model",
                    };
                  })}
                />
              </>
            ) : null
          }
          reviewData={reviewData}
          inspection={viewer}
          data={context}
          result={data.result}
          pinned={data.pinned}
          notice={notice}
          active={active}
          refresh={(msg) => void restore(false, msg)}
        />
      );
    }
    if (active()) {
      paint(data);
      if (
        !pendingJump &&
        document.activeElement === document.body &&
        route?.ids.length
      )
        document
          .querySelector<HTMLElement>("main h1")
          ?.focus({ preventScroll: true });
      if (pendingJump?.href === location.hash) jump(pendingJump.target);
      pendingJump = undefined;
    }
  } catch (e) {
    if (!active()) return;
    const status = e instanceof Problem ? e.status : 500;
    if (status === 401)
      return signedOut(prior || user ? "Session expired. Sign in again." : "");
    if ([403, 404, 422].includes(status) && user) {
      forgetOrigin();
      forget();
      selected = "";
      projects = [];
      phase = "in";
      paint({
        title: "Resource unavailable",
        note: "The link is missing or access is denied.",
        alert: true,
      });
      return;
    }
    clear();
    phase = "error";
    paint({
      title: status === 0 ? "Connection unavailable" : "Service unavailable",
      note: "Check your connection and try again.",
      alert: true,
    });
  }
}
async function enter(body: Credentials) {
  if (phase !== "out" && phase !== "locked") return;
  const signal = gate.begin();
  phase = "login";
  paint({ title: "Signing in", note: "Checking credentials…" });
  try {
    await login(body, signal);
    if (!gate.current(signal)) return;
    if (!parse(location.hash)) discard();
    announce("login");
    phase = "checking";
    void restore();
  } catch (e) {
    if (!gate.current(signal)) return;
    if (locked()) return lock();
    signedOut(
      e instanceof Problem && [401, 422].includes(e.status)
        ? "Check your username and password."
        : "Sign-in unavailable. Try again."
    );
  }
}
async function leave() {
  if (phase === "logout") return;
  const signal = gate.begin();
  const token = user?.csrf;
  clear();
  discard();
  phase = "logout";
  announce("locked");
  paint({ title: "Signing out", note: "Confirming server revocation…" });
  try {
    const csrf = token ?? (await reader(signal)("/api/me")).csrf;
    if (!gate.current(signal)) return;
    await logout(csrf, signal);
  } catch (e) {
    if (!gate.current(signal)) return;
    if (!(e instanceof Problem && e.status === 401)) return lock();
  }
  if (gate.current(signal)) {
    announce("out");
    signedOut();
  }
}

function Brand() {
  return (
    <strong>
      <svg width="34" height="30" viewBox="0 0 36 30" aria-hidden>
        <path fill="#1159B3" d="M1 6 9 1 18 8 27 1 35 6 18 20Z" />
        <path fill="#1583ed" d="M1 6 9 12V29L1 24ZM35 6 27 12V29L35 24Z" />
        <path fill="#49b3ff" d="M9 1 18 8 10 14 1 6Z" />
      </svg>
      MechDex
    </strong>
  );
}
function SignIn() {
  const [visible, setVisible] = useState(false);
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    void enter({
      username: String(data.get("username")),
      password: String(data.get("password")),
    });
  }
  return (
    <form onSubmit={submit}>
      <label>
        Username
        <input name="username" autoComplete="username" required />
      </label>
      <label>
        Password
        <input
          name="password"
          type={visible ? "text" : "password"}
          autoComplete="current-password"
          required
        />
      </label>
      <label className="check">
        <input
          type="checkbox"
          checked={visible}
          onChange={() => setVisible(!visible)}
        />
        Show password
      </label>
      <button aria-label="Sign in">
        Sign in <ArrowRight aria-hidden size={18} />
      </button>
      <p className="authNote">
        Accounts are managed by your workspace operator. Contact your
        administrator if you need access or a password reset.
      </p>
    </form>
  );
}
let lastModel:
  | { project: string; href: string; query: string; top: number }
  | undefined;
function Library({
  items,
  models = false,
}: {
  items: Item[];
  models?: boolean;
}) {
  const filter = useRef<HTMLInputElement>(null);
  const prior =
    models &&
    lastModel?.project === selected &&
    items.some((i) => i.href === lastModel?.href)
      ? lastModel
      : undefined;
  const [q, set] = useState(prior?.query ?? "");
  useLayoutEffect(() => {
    if (!models || !prior) return;
    lastModel = undefined;
    const a = Array.from(
      document.querySelectorAll<HTMLAnchorElement>("#models a")
    ).find((a) => a.hash === prior.href);
    if (a) {
      a.focus({ preventScroll: true });
      window.scrollBy(0, a.getBoundingClientRect().top - prior.top);
    }
  }, []);
  const rows = items.filter((i) =>
    (i.name + " " + i.detail + " " + i.href)
      .toLowerCase()
      .includes(q.toLowerCase())
  );
  return (
    <>
      {items.length > 0 && (
        <div className="filterBar">
          <span role="status">
            {rows.length} of {items.length}
          </span>
          <label>
            <Search size={18} aria-hidden />
            <span>
              {models
                ? "Search models"
                : selected
                ? "Filter records"
                : "Search projects"}
            </span>
            <input
              ref={filter}
              placeholder={
                models
                  ? "Find model by name or ID"
                  : selected
                  ? "Filter records"
                  : "Search projects"
              }
              type="search"
              value={q}
              onChange={(e) => set(e.target.value)}
            />
          </label>
          {q && (
            <button
              type="button"
              className="quiet"
              aria-label="Clear filter"
              title="Clear filter"
              onClick={() => {
                set("");
                filter.current?.focus();
              }}
            >
              <X size={18} aria-hidden />
            </button>
          )}
        </div>
      )}
      {!rows.length && q && (
        <p role="status">
          {!selected ? "No matching projects." : "No matches."} Try another name
          or clear the filter.
        </p>
      )}
      {rows.map((i) => (
        <a
          className="item"
          key={i.href}
          href={i.href}
          onClick={(e) => {
            if (models && !e.ctrlKey && !e.metaKey && !e.shiftKey && !e.altKey)
              lastModel = {
                project: selected,
                href: i.href,
                query: q,
                top: e.currentTarget.getBoundingClientRect().top,
              };
          }}
        >
          {selected ? (
            <Box size={19} aria-hidden />
          ) : (
            <FolderOpen size={22} aria-hidden />
          )}
          <span>
            {i.name}
            <em>
              {models ? (
                <span className="itemMetaRow">
                  {i.statusText && (
                    <span
                      className="statusPill"
                      data-tone={i.statusTone ?? "neutral"}
                    >
                      {i.statusTone === "clear"
                        ? "✓ "
                        : i.statusTone === "blocked"
                        ? "× "
                        : i.statusTone === "warn"
                        ? "! "
                        : ""}
                      {i.statusText}
                    </span>
                  )}
                  {i.revText && <span>{i.revText}</span>}
                  {i.timestamp && (
                    <time dateTime={i.timestamp} title={i.timestamp}>
                      {i.timestamp.slice(0, 10)}
                    </time>
                  )}
                  {!i.statusText && "Open model"}
                </span>
              ) : (
                <span>{i.detail}</span>
              )}
              {(!selected || models) &&
                (i.name.length > 48 ||
                  items.some(
                    (x) => x.name === i.name && x.href !== i.href
                  )) && <> · {i.href.split("/").at(-1)}</>}
            </em>
          </span>
          {models && i.actionText && (
            <small className="itemAction">{i.actionText}</small>
          )}
          <ChevronRight aria-hidden />
        </a>
      ))}
    </>
  );
}
function Rail() {
  const route = parse(location.hash);
  const [fold, setFold] = useState(
    !!route?.inspection || matchMedia("(max-width:1080px)").matches
  );
  const [open, setOpen] = useState(false);
  const drawer = useRef<HTMLDialogElement>(null);
  const toggle = useRef<HTMLButtonElement>(null);
  useLayoutEffect(() => {
    const mobile = matchMedia("(max-width:800px)");
    function resize() {
      if (!mobile.matches) drawer.current?.close();
      setFold(matchMedia("(max-width:1080px)").matches || !!route?.inspection);
    }
    mobile.addEventListener("change", resize);
    return () => mobile.removeEventListener("change", resize);
  }, [!!route?.inspection]);
  const run = view.result && route ? route.ids.slice(0, 4) : null;
  const scope = run ? review(run, view.pinned?.id) : "";
  const entries = [
    {
      title: selected ? "Overview" : "Projects",
      Icon: House,
      href: selected ? link([selected]) : home,
    },
    ...(selected
      ? [{ title: "Models", Icon: Box, href: link([selected]) }]
      : []),
    ...(run
      ? [
          {
            title: "Inspection",
            Icon: Scan,
            href: route?.inspection
              ? location.hash
              : inspect(route!.ids, view.pinned?.id),
          },
          {
            title: "Compare",
            Icon: Columns2,
            href: route?.review ? location.hash : scope,
          },
          ...(view.pinned
            ? [
                {
                  title: "Review",
                  Icon: ClipboardCheck,
                  href: route?.review ? location.hash : scope,
                },
              ]
            : []),
        ]
      : []),
  ];
  const links = (
    <nav aria-label="Destinations">
      {entries.map(({ title, Icon, href }) => (
        <a
          key={title}
          href={href}
          title={title}
          aria-label={title}
          aria-current={
            title ===
            (route?.inspection
              ? "Inspection"
              : route?.review
              ? "Compare"
              : route?.ids[1]
              ? "Models"
              : selected
              ? "Overview"
              : "Projects")
              ? "page"
              : undefined
          }
          onClick={(e) => {
            drawer.current?.close();
            if (e.ctrlKey || e.shiftKey || e.metaKey || e.altKey) return;
            const target =
              title === "Models"
                ? "#models"
                : title === "Review"
                ? ".readiness"
                : title === "Compare"
                ? ".comparison"
                : "main";
            if (href === location.hash) {
              e.preventDefault();
              jump(target);
            } else pendingJump = { href, target };
          }}
        >
          <Icon size={21} aria-hidden />
          <span>{title}</span>
        </a>
      ))}
    </nav>
  );
  return (
    <>
      <button
        ref={toggle}
        aria-label="Navigation"
        aria-expanded={matchMedia("(max-width:800px)").matches ? open : !fold}
        className="menuButton"
        onClick={() =>
          matchMedia("(max-width: 800px)").matches
            ? setOpen(true)
            : setFold(!fold)
        }
      >
        <PanelLeft aria-hidden />
      </button>
      <aside className={fold ? "rail narrow" : "rail"}>{links}</aside>
      {open && (
        <dialog
          className="drawer"
          aria-label="Workspace navigation"
          ref={(node) => {
            drawer.current = node;
            if (node && !node.open) node.showModal();
          }}
          onClose={() => {
            setOpen(false);
            toggle.current?.focus();
          }}
        >
          <button autoFocus onClick={() => drawer.current?.close()}>
            <X size={18} aria-hidden />
            Close navigation
          </button>
          {links}
        </dialog>
      )}
    </>
  );
}
let pendingJump: { href: string; target: string } | undefined;
function jump(target: string) {
  const el = document.querySelector<HTMLElement>(target);
  if (el) {
    el.tabIndex = -1;
    el.focus({ preventScroll: true });
    el.scrollIntoView();
  }
}
function App() {
  const role = projects.find((p) => p.id === selected)?.role;
  return (
    <>
      <button
        className="skip"
        onClick={() => document.querySelector("main")?.focus()}
      >
        Skip to content
      </button>
      <header hidden={!user}>
        {user && view.workspace && <Rail key={location.hash} />}
        {user && <Brand />}{" "}
        {user && (
          <>
            <span className="identity">
              <UserRound aria-hidden size={17} />
              {user.username}
            </span>
            <button onClick={leave}>
              <LogOut aria-hidden size={16} />
              Sign out
            </button>
          </>
        )}
      </header>
      <main
        tabIndex={-1}
        className={
          user
            ? view.inspecting && parse(location.hash)?.inspection
              ? "cadPage"
              : ""
            : "auth"
        }
      >
        {user && (selected || !view.workspace) && (
          <nav aria-label="Workspace">
            <a
              href={home}
              onClick={() => {
                if (location.hash === home) void restore();
              }}
            >
              <FolderOpen aria-hidden size={18} /> Projects
            </a>
            {!!selected && projects.length > 0 && (
              <label>
                <span className="switchCaption">Project</span>
                <select
                  title={projects.find((x) => x.id === selected)?.name}
                  value={selected}
                  onChange={(e) =>
                    (location.hash = link(
                      e.target.value ? [e.target.value] : []
                    ))
                  }
                >
                  <option value="">All projects</option>
                  {projects.map((p) => (
                    <option value={p.id} key={p.id}>
                      {p.name}
                      {projects.some(
                        (other) => other.id !== p.id && other.name === p.name
                      )
                        ? " · " + p.id
                        : ""}
                    </option>
                  ))}
                </select>
              </label>
            )}
            {role && <b>{role}</b>}
          </nav>
        )}
        {view.crumbs && (
          <nav aria-label="Breadcrumbs">
            {view.crumbs.map((c) => (
              <a key={c.href} href={c.href}>
                {view.inspecting && c.detail ? c.detail : c.name}
              </a>
            ))}
          </nav>
        )}
        {!view.inspecting && (selected || !view.workspace) && (
          <section
            className={
              view.opening
                ? "opening"
                : view.workspace && selected && !view.crumbs
                ? "hero"
                : ""
            }
          >
            {user ? (
              <small>
                {!selected
                  ? "Engineering workspace"
                  : view.crumbs
                  ? "Model workspace"
                  : "Project overview"}
              </small>
            ) : (
              <Brand />
            )}
            <h1 tabIndex={-1}>{view.title}</h1>
            {phase === "out" && (
              <p>
                Sign in to validate STEP assemblies and review engineering
                checks.
              </p>
            )}
            {view.crumbs && selected && !view.result && (
              <details className="recordId">
                <summary>Technical details</summary>
                {parse(location.hash)?.ids[2] ? "Revision" : "Model"} ID ·{" "}
                {parse(location.hash)?.ids.at(-1)}
              </details>
            )}
            {(!selected || view.crumbs || !view.workspace) && (
              <p role={view.alert ? "alert" : "status"}>{view.note}</p>
            )}
            {view.items && view.crumbs && parse(location.hash)?.ids[2] && (
              <Library items={view.items} />
            )}
            {phase === "locked" && (
              <button onClick={leave}>Retry sign out</button>
            )}
            {(phase === "out" || phase === "locked") && <SignIn />}
            {phase === "error" && (
              <button onClick={() => void restore()}>Retry</button>
            )}
            {view.result && routeLink(view.result, view.pinned)}
          </section>
        )}
        {view.workspace}
      </main>
    </>
  );
}
window.addEventListener("hashchange", () => void restore(true));
window.addEventListener("storage", (e) => {
  if (e.key !== marker) return;
  gate.begin();
  clear();
  discard();
  phase = "checking";
  if (locked()) lock();
  else if (localStorage.getItem(marker)?.startsWith("out:")) signedOut();
  else void restore();
});
function hide() {
  if (phase === "logout" || phase === "login") return;
  gate.begin();
  clear(true);
  phase = "checking";
  paint({ title: "Checking session", note: "" });
}
window.addEventListener("pagehide", hide);
window.addEventListener("pageshow", (e) => {
  if (e.persisted) void restore();
});
document.addEventListener("visibilitychange", () => {
  if (document.hidden) hide();
  else void restore();
});
window.addEventListener("offline", () => {
  if (user) void restore();
});
void restore();
