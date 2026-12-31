import { useEffect, useState, useRef, FormEvent } from "react";
import { createRoot } from "react-dom/client";
import {
  ArrowRight,
  Box,
  CheckCircle2,
  ChevronRight,
  CircleAlert,
  Database,
  Download,
  FileBox,
  Folder,
  GitCompare,
  History,
  Layers3,
  LoaderCircle,
  Plus,
  Ruler,
  ShieldAlert,
  X,
  Upload,
  ScanLine,
} from "lucide-react";
import "@fontsource-variable/inter";
import "@fontsource/ibm-plex-mono/500.css";
import "./style.css";
import {
  Catalog,
  Comparison,
  Header,
  Pair,
  Result,
  api,
  fmt,
  labels,
  rev,
} from "./domain";
import { Viewer } from "./Viewer";

function Inspector({
  data,
  pair,
  index,
  choose,
}: {
  data: Result;
  pair: Pair;
  index: number;
  choose: (i: number) => void;
}) {
  const ok = pair.status === "clear",
    scale = Math.max(pair.gap, data.minimum, 0.001) * 1.12;
  return (
    <section className="card inspect">
      <div className="paneltitle">
        <Ruler size={17} />
        Clearance check
        <span className="micro ml-auto">
          {data.rule_version ? "RULE V" + data.rule_version : "EXAMPLE"}
        </span>
      </div>
      <div className="pad">
        <label>
          Solid pair{" "}
          <span className="float-right">{data.pairs.length} checked</span>
          <select
            value={index}
            onChange={(e) => choose(Number(e.target.value))}
          >
            {data.pairs.map((p, i) => (
              <option key={i} value={i}>
                Solid {p.a + 1} ↔ Solid {p.b + 1} · {labels[p.status]}
              </option>
            ))}
          </select>
        </label>
        <div className={"reading " + pair.status}>
          <div className="micro">MEASURED GAP</div>
          <div className="flex items-center justify-between flex-wrap">
            <strong>
              {fmt(pair.gap)} <small>mm</small>
            </strong>
            <span className="badge">
              {ok ? <CheckCircle2 size={14} /> : <CircleAlert size={14} />}
              {labels[pair.status]}
            </span>
          </div>
          <div className="meter" aria-hidden="true">
            <div style={{ width: (pair.gap / scale) * 100 + "%" }} />
            <i style={{ left: (data.minimum / scale) * 100 + "%" }} />
          </div>
          <div className="flex justify-between text-xs">
            <span>0 mm</span>
            <b>{fmt(data.minimum)} mm minimum</b>
          </div>
          <div className="outcome">
            {pair.status === "clash"
              ? fmt(pair.overlap) + " mm³ overlap"
              : pair.status === "contact"
                ? "Confirm mating intent"
                : ok
                  ? fmt(Math.max(0, pair.gap - data.minimum)) + " mm spare"
                  : fmt(pair.deficit) + " mm shortfall"}
            <span>
              {pair.severity === "none"
                ? "Rule passed"
                : pair.severity === "review"
                  ? "Manual review"
                  : pair.severity + " severity"}
            </span>
          </div>
        </div>
        <details>
          <summary>Measurement evidence</summary>
          <div>STEP length unit · {data.parts[pair.a].source_unit}</div>
          {[pair.a, pair.b].map((i) => (
            <div key={i}>
              Solid {i + 1} · {data.parts[i].size.map(fmt).join(" × ")} mm
              bounds
            </div>
          ))}
          {pair.points.map((v, i) => (
            <div key={i}>
              Point {i + 1} ·{" "}
              {v.map((n) => fmt(Math.abs(n) < 1e-10 ? 0 : n)).join(", ")} mm
            </div>
          ))}
          <div>Gap deficit · {fmt(pair.deficit)} mm</div>
          <div>Overlap · {fmt(pair.overlap)} mm³</div>
          <div>SHA-256 · {data.digest}</div>
          {pair.id && <div>Finding · {pair.id}</div>}
          <div>
            {data.engine} · {data.elapsed_ms} ms
          </div>
        </details>
        <div className="notice">
          <ShieldAlert size={17} />
          <div>
            <b>Engineering review required</b>
            <p>
              Maintenance, tool access, removal and installation paths are
              unchecked.
            </p>
          </div>
        </div>
      </div>
    </section>
  );
}

function Compare({
  data,
  older,
  pair,
}: {
  data: Result;
  older: Header[];
  pair: Pair;
}) {
  const [base, select] = useState(older[0].id);
  const [diff, set] = useState<Comparison>();
  const [err, error] = useState("");
  useEffect(() => {
    let active = true;
    set(undefined);
    error("");
    api<Comparison>("/api/revisions/" + data.id + "/compare/" + base)
      .then((d) => {
        if (active) set(d);
      })
      .catch((e) => {
        if (active) error(e.message);
      });
    return () => {
      active = false;
    };
  }, [base, data.id]);
  const row =
    diff?.baseline === base
      ? diff.rows.find((r) => r.after === pair.id)
      : undefined;
  return (
    <section className="card compare">
      <div className="paneltitle">
        <GitCompare size={17} />
        Revision comparison{" "}
        <select
          aria-label="Compare with"
          value={base}
          onChange={(e) => select(e.target.value)}
        >
          {older.map((h) => (
            <option key={h.id} value={h.id}>
              From {rev(h.number)} · {h.filename}
            </option>
          ))}
        </select>
      </div>
      {row ? (
        <div className="comparison">
          {row.delta != null && (
            <div className="values">
              <b>{fmt(row.previous_gap!)} mm</b>
              <ArrowRight size={19} />
              <b>{fmt(pair.gap)} mm</b>
              <span>
                {row.delta > 0 ? "+" : ""}
                {fmt(row.delta)} mm
              </span>
            </div>
          )}
          <b className={row.change === "Resolved" ? "success" : ""}>
            {row.change}
          </b>
          <small>
            {row.change === "Unmatched"
              ? "Check occurrence identity manually. No unique match."
              : "Provisional geometry match · " +
                (row.previous_status ? labels[row.previous_status] : "") +
                " → " +
                labels[pair.status]}
            {row.change === "Criteria changed"
              ? " · Previous minimum " + diff?.previous_minimum + " mm"
              : ""}
            {!!diff?.unmatched_before.length &&
              " · " +
                diff.unmatched_before.length +
                " earlier pair(s) unmatched"}
          </small>
        </div>
      ) : (
        <p className="p-4">{err || "Comparing measurements…"}</p>
      )}
    </section>
  );
}

type Mode = "new" | "sample" | "revision";
function UploadDialog({
  mode,
  head,
  done,
  close,
}: {
  mode: Mode;
  head?: Header;
  done: (d: Result) => Promise<void>;
  close: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const revise = mode === "revision",
    sample = mode === "sample";
  const [choice, select] = useState(sample ? "65" : "file");
  const [busy, wait] = useState(false);
  const [error, fail] = useState("");
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    wait(true);
    fail("");
    try {
      if (revise) fd.set("parent", head!.id);
      if (choice !== "file") {
        const name = "gap_" + choice + ".step",
          res = await fetch("/samples/" + name);
        if (!res.ok) throw Error("Sample unavailable.");
        fd.set("file", await res.blob(), name);
      }
      await done(await api<Result>("/api/revisions", fd));
    } catch (e) {
      fail((e as Error).message);
      wait(false);
    }
  }
  return (
    <dialog
      ref={dialog}
      onCancel={(e) => {
        e.preventDefault();
        if (!busy) close();
      }}
    >
      <form onSubmit={submit}>
        <div className="flex items-center justify-between">
          <h2>
            {revise
              ? "Upload revision"
              : sample
                ? "Save example as R01"
                : "New model"}
          </h2>
          <button
            type="button"
            aria-label="Close"
            onClick={close}
            disabled={busy}
          >
            <X size={16} />
          </button>
        </div>
        <label>
          Project
          <input
            required
            maxLength={80}
            name="project"
            defaultValue={
              revise ? head!.project : sample ? "Clearance study" : ""
            }
            readOnly={revise}
            placeholder="Project name"
          />
        </label>
        <label>
          Model
          <input
            required
            maxLength={80}
            name="model"
            defaultValue={revise ? head!.model : sample ? "Cover and pipe" : ""}
            readOnly={revise}
            placeholder="Assembly name"
          />
        </label>
        <label>
          STEP source
          <select value={choice} onChange={(e) => select(e.target.value)}>
            <option value="file">Upload a local file</option>
            <option value="65">Baseline · gap_65.step</option>
            <option value="110">Correction · gap_110.step</option>
            <option value="-5">Overlap · gap_-5.step</option>
          </select>
        </label>
        {choice === "file" && (
          <input
            aria-label="STEP file"
            type="file"
            accept=".step,.stp"
            name="file"
            required
          />
        )}
        <label>
          Minimum gap (mm)
          <input
            type="number"
            name="minimum"
            step="any"
            min="0"
            max="10000"
            required
            defaultValue={revise ? head!.minimum : 100}
          />
        </label>
        <p>
          One rule applies to all solid pairs. Use trusted files up to 5 MB with
          2–25 solids. The original file stays in local PostgreSQL.
        </p>
        {error && (
          <div className="error" role="alert">
            {error}
          </div>
        )}
        <button className="primary w-full" disabled={busy}>
          {busy ? (
            <>
              <LoaderCircle size={16} className="animate-spin" />
              Measuring CAD solids…
            </>
          ) : (
            <>
              <ScanLine size={16} />
              Validate and save {rev(revise ? head!.number + 1 : 1)}
            </>
          )}
        </button>
      </form>
    </dialog>
  );
}

function App() {
  const [cat, setCat] = useState<Catalog>({ items: [], persistent: false });
  const [data, show] = useState<Result>();
  const [ix, pick] = useState(0);
  const [error, fail] = useState("");
  const [mode, open] = useState<Mode>();
  const [busy, wait] = useState(true);
  async function load(id?: string) {
    wait(true);
    fail("");
    try {
      const list = await api<Catalog>("/api/revisions");
      setCat(list);
      const target = id ?? list.items[0]?.id;
      const d = await api<Result>(
        target ? "/api/revisions/" + target : "/api/example",
      );
      show(d);
      pick(0);
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
    }
  }
  useEffect(() => {
    load();
  }, []);
  async function saved(d: Result) {
    open(undefined);
    show(d);
    pick(0);
    fail("");
    wait(true);
    try {
      setCat(await api<Catalog>("/api/revisions"));
    } catch {
      fail("Revision saved. Refresh to reconnect to the model list.");
    } finally {
      wait(false);
    }
  }
  const models = cat.items.filter(
    (h, i) => cat.items.findIndex((r) => r.model_id === h.model_id) === i,
  );
  const history = cat.items
    .filter((h) => h.model_id === data?.model_id)
    .sort((a, b) => b.number - a.number);
  const older = history.filter((h) => h.number < (data?.number || 0));
  const pair = data?.pairs[ix];
  const disabled = busy || !cat.persistent;
  const issues = data?.pairs.filter(
    (p) => p.status === "clash" || p.status === "clearance",
  ).length;
  const contacts = data?.pairs.filter((p) => p.status === "contact").length;
  return (
    <div className="shell">
      <aside>
        <div className="brand">
          <svg width="33" height="36" viewBox="0 0 36 38" fill="none">
            <path d="M2 10 18 1 34 10 18 19Z" fill="#58e2c9" />
            <path d="M2 14 16 22V37L2 29Z" fill="#21aa9b" />
            <path d="M20 22 34 14V29L20 37Z" fill="#baf5e9" />
            <path d="M11 10 18 6 25 10 18 14Z" fill="#102638" />
          </svg>
          MechDex
        </div>
        <button className="new" disabled={disabled} onClick={() => open("new")}>
          <Plus size={17} />
          New model
        </button>
        <nav>
          <div className="micro">WORKSPACE</div>
          {models.map((h) => (
            <button
              className={h.model_id === data?.model_id ? "chosen" : ""}
              key={h.id}
              onClick={() => load(h.id)}
              disabled={busy}
            >
              <Box size={17} />
              <span>
                {h.model}
                <small>{h.project}</small>
              </span>
            </button>
          ))}
          <button
            className={!data?.id ? "chosen" : ""}
            onClick={() => load("")}
            disabled={busy}
          >
            <FileBox size={17} />
            <span>
              Example model<small>Cover and pipe</small>
            </span>
          </button>
        </nav>
        <div className="storage">
          <Database size={15} />
          {cat.persistent
            ? "PostgreSQL connected"
            : busy
              ? "Connecting…"
              : "Preview only"}
        </div>
      </aside>
      <main>
        <header>
          <Folder size={16} />
          <span>{data?.project || "Examples"}</span>
          <ChevronRight size={14} />
          <b>Design review</b>
          {data?.id && (
            <a
              href={"/api/revisions/" + data.id + "/evidence"}
              className="ml-auto"
            >
              <Download size={15} />
              Evidence JSON
            </a>
          )}
        </header>
        <div className="content">
          {error && (
            <div role="alert" className="error">
              {error} <button onClick={() => load()}>Reload</button>
            </div>
          )}
          {busy && (
            <div className="loading" role="status">
              <LoaderCircle size={18} className="animate-spin" />
              Loading assembly…
            </div>
          )}
          {data && pair && !busy && (
            <>
              {!cat.persistent && (
                <div className="error mb-4">
                  Connect PostgreSQL to save revisions.{" "}
                  <a href="/legacy">Open temporary review</a>
                </div>
              )}
              <div className="heading">
                <div>
                  <h1>
                    {data.model || "Cover and pipe"}{" "}
                    <span className="rev">
                      {data.number ? rev(data.number) : "PREVIEW"}
                    </span>
                  </h1>
                  <div className="subtitle">
                    <Layers3 size={15} />
                    {data.filename || "gap_65.step"}
                    <span>·</span>
                    {issues} {issues === 1 ? "issue" : "issues"}
                    {contacts ? " · " + contacts + " contact(s)" : ""}
                    <span>·</span>
                    {data.id ? "Pending review" : "Unsaved example"}
                  </div>
                </div>
                <button
                  disabled={disabled}
                  className="primary"
                  onClick={() => open(data.id ? "revision" : "sample")}
                >
                  <Upload size={16} />
                  {data.id ? "Upload revision" : "Save as baseline"}
                </button>
              </div>
              {!!older.length && (
                <Compare key={data.id} data={data} older={older} pair={pair} />
              )}
              <div className="workspace">
                <Viewer key={data.id || "example"} data={data} pair={pair} />
                <Inspector data={data} pair={pair} index={ix} choose={pick} />
              </div>
              <section className="card history">
                <div className="paneltitle">
                  <History size={17} />
                  Revision history{" "}
                  <span className="micro ml-auto">{history.length} SAVED</span>
                </div>
                {history.length ? (
                  history.map((h) => (
                    <div
                      key={h.id}
                      className={"record " + (h.id === data.id ? "active" : "")}
                    >
                      <button
                        onClick={() => load(h.id)}
                        aria-current={h.id === data.id}
                        disabled={busy}
                      >
                        <b>{rev(h.number)}</b>
                        <span>{h.filename}</span>
                        <span>{fmt(h.minimum)} mm rule</span>
                        <span>{new Date(h.created).toLocaleString()}</span>
                        <span>{h.id === data.id ? "Viewing" : "Open"}</span>
                      </button>
                      <a
                        href={"/api/revisions/" + h.id + "/source"}
                        title="Download original STEP"
                        aria-label={"Download " + rev(h.number)}
                      >
                        <Download size={16} />
                      </a>
                    </div>
                  ))
                ) : (
                  <p>
                    Save the example as a baseline, then upload a corrected STEP
                    file to compare measurements.
                  </p>
                )}
              </section>
            </>
          )}
        </div>
      </main>
      {mode && (
        <UploadDialog
          mode={mode}
          head={history[0]}
          done={saved}
          close={() => open(undefined)}
        />
      )}
    </div>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
