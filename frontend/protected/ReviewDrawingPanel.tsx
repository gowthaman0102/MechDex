import { memo, useEffect, useRef, useState } from "react";
import { Problem, request } from "./api";
import { drawingOverallLabel, validateDrawingFileMeta } from "./g04Logic";
import { passiveLoadError } from "./recommendLogic";
import { useAiStatus } from "./useAiStatus";
import { utc } from "./values";
import type {
  Bundle,
  DrawingCheckExplanation,
  DrawingCheckReport,
  DrawingMetadata,
  Revision,
} from "./wire";
import type { Controls } from "./workspace";

type Props = {
  c: Controls;
  r: Revision;
  b?: Bundle;
  approvedHead: boolean;
};

type ExplainState =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "done"; payload: DrawingCheckExplanation }
  | { kind: "error"; message: string };

async function saveAttachment(
  c: Controls,
  path: string,
  expectedType: string,
  fallbackName: string,
  signal: AbortSignal
) {
  const response = await request<Response>(path, {
    attachment: true,
    signal,
  });
  const ctype = response.headers.get("content-type") ?? "";
  const disp = response.headers.get("content-disposition") ?? "";
  if (!ctype.includes(expectedType) || !disp.includes("attachment"))
    throw new Problem(502);
  const blob = await response.blob();
  const me = await c.get("/api/me");
  const projects = await c.get("/api/projects");
  if (!c.active()) return;
  if (
    me.id !== c.identity.id ||
    !projects.some(
      (x) =>
        x.id === c.context.project &&
        x.role === c.p?.role &&
        x.role !== "viewer"
    )
  )
    throw new Problem(403);
  const url = URL.createObjectURL(blob);
  try {
    const el = document.createElement("a");
    el.href = url;
    el.download = fallbackName;
    el.click();
  } finally {
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
}

export const ReviewDrawingPanel = memo(function ReviewDrawingPanel({
  c,
  r,
  b,
  approvedHead,
}: Props) {
  const canExport = c.p?.role !== "viewer";
  const scopeKey = `${c.identity.id}:${c.p?.role ?? ""}:${r.project_id}:${
    r.id
  }:${b?.id ?? ""}`;
  const activeKey = useRef(scopeKey);
  const [drawings, setDrawings] = useState<DrawingMetadata[]>([]);
  const [checks, setChecks] = useState<DrawingCheckReport[]>([]);
  const [activeCheck, setActiveCheck] = useState<DrawingCheckReport | null>(
    null
  );
  const [titleNote, setTitleNote] = useState("");
  const [tolInput, setTolInput] = useState("");
  const [weldReq, setWeldReq] = useState(false);
  const [statusMsg, setStatusMsg] = useState("");
  const [errMsg, setErrMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [explainState, setExplainState] = useState<ExplainState>({
    kind: "idle",
  });
  const fileRef = useRef<HTMLInputElement>(null);
  const aiStatus = useAiStatus(c);
  const explainCtrl = useRef<AbortController | null>(null);
  const actionCtrl = useRef<AbortController | null>(null);

  const loadAll = async (signal: AbortSignal) => {
    try {
      const [drwList, chkList] = await Promise.all([
        b
          ? request<DrawingMetadata[]>(
              `/api/projects/${encodeURIComponent(
                r.project_id
              )}/bundles/${encodeURIComponent(b.id)}/drawings`,
              { signal }
            )
          : Promise.resolve([]),
        request<DrawingCheckReport[]>(
          `/api/projects/${encodeURIComponent(
            r.project_id
          )}/revisions/${encodeURIComponent(r.id)}/drawings/checks`,
          { signal }
        ),
      ]);
      if (activeKey.current !== scopeKey) return;
      setDrawings(drwList);
      setChecks(chkList);
      setActiveCheck((prev) =>
        prev && chkList.some((x) => x.id === prev.id)
          ? chkList.find((x) => x.id === prev.id)!
          : chkList[0] ?? null
      );
      setErrMsg("");
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      if (activeKey.current !== scopeKey) return;
      if (err instanceof Problem && [401, 403, 404].includes(err.status)) {
        setDrawings([]);
        setChecks([]);
        setActiveCheck(null);
      }
      setErrMsg(passiveLoadError(err, "Could not load drawing history."));
    }
  };

  useEffect(() => {
    activeKey.current = scopeKey;
    explainCtrl.current?.abort();
    actionCtrl.current?.abort();
    setExplainState({ kind: "idle" });
    setDrawings([]);
    setChecks([]);
    setActiveCheck(null);
    setBusy(false);
    setStatusMsg("");
    setErrMsg("");
    const ctrl = new AbortController();
    void loadAll(ctrl.signal);
    return () => {
      ctrl.abort();
      explainCtrl.current?.abort();
      actionCtrl.current?.abort();
    };
  }, [scopeKey]);

  const handleGenerate = async () => {
    if (!b || !approvedHead || !canExport || busy) return;
    const startKey = scopeKey;
    actionCtrl.current?.abort();
    const ctrl = new AbortController();
    actionCtrl.current = ctrl;
    setBusy(true);
    setErrMsg("");
    setStatusMsg("Generating approved 4-view DXF review drawing...");
    try {
      const created = await request<DrawingMetadata>(
        `/api/projects/${encodeURIComponent(
          r.project_id
        )}/bundles/${encodeURIComponent(b.id)}/drawings`,
        {
          method: "POST",
          csrf: c.identity.csrf,
          body: { title_note: titleNote.trim() || null },
          signal: ctrl.signal,
        }
      );
      if (ctrl.signal.aborted || activeKey.current !== startKey) return;
      setDrawings((prev) =>
        prev.some((x) => x.id === created.id) ? prev : [created, ...prev]
      );
      setStatusMsg(`Review drawing ${created.filename} ready.`);
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      if (activeKey.current !== startKey) return;
      if (err instanceof Problem && [401, 403, 404].includes(err.status)) {
        c.refresh("Access changed or resource unavailable.");
        return;
      }
      setStatusMsg("");
      setErrMsg(
        err instanceof Problem
          ? err.status === 409
            ? "Drawing generation requires an approved, non-stale head bundle."
            : err.message
          : "Could not generate DXF review drawing."
      );
    } finally {
      if (activeKey.current === startKey) setBusy(false);
    }
  };

  const handleDownload = async (d: DrawingMetadata) => {
    if (busy) return;
    const startKey = scopeKey;
    actionCtrl.current?.abort();
    const ctrl = new AbortController();
    actionCtrl.current = ctrl;
    setBusy(true);
    setErrMsg("");
    setStatusMsg(`Downloading ${d.filename}...`);
    try {
      await saveAttachment(
        c,
        `/api/projects/${encodeURIComponent(
          r.project_id
        )}/drawings/${encodeURIComponent(d.id)}/download`,
        "application/dxf",
        d.filename,
        ctrl.signal
      );
      if (ctrl.signal.aborted || activeKey.current !== startKey) return;
      setStatusMsg(`Downloaded ${d.filename}.`);
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      if (activeKey.current !== startKey) return;
      if (err instanceof Problem && [401, 403, 404].includes(err.status)) {
        c.refresh("Access changed or resource unavailable.");
        return;
      }
      setStatusMsg("");
      setErrMsg(
        err instanceof Problem
          ? err.message
          : "Download failed or access changed."
      );
    } finally {
      if (activeKey.current === startKey) setBusy(false);
    }
  };

  const handleCheckUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canExport || busy) return;
    const file = fileRef.current?.files?.[0];
    if (!file) {
      setErrMsg("Select a drawing file to check.");
      return;
    }
    const localErr = validateDrawingFileMeta(file);
    if (localErr) {
      setErrMsg(localErr);
      return;
    }
    const startKey = scopeKey;
    actionCtrl.current?.abort();
    const ctrl = new AbortController();
    actionCtrl.current = ctrl;
    setBusy(true);
    setErrMsg("");
    setExplainState({ kind: "idle" });
    setStatusMsg("Checking drawing entities against model geometry...");
    try {
      const form = new FormData();
      form.set("file", file);
      if (b) form.set("bundle_id", b.id);
      if (tolInput.trim())
        form.set("expected_tolerance_mm", String(Number(tolInput.trim())));
      form.set("require_weld_check", weldReq ? "true" : "false");
      const rep = await request<DrawingCheckReport>(
        `/api/projects/${encodeURIComponent(
          r.project_id
        )}/revisions/${encodeURIComponent(r.id)}/drawings/check`,
        {
          method: "POST",
          csrf: c.identity.csrf,
          body: form,
          signal: ctrl.signal,
        }
      );
      if (ctrl.signal.aborted || activeKey.current !== startKey) return;
      setChecks((prev) => [rep, ...prev]);
      setActiveCheck(rep);
      setStatusMsg(
        `Drawing check complete: ${drawingOverallLabel(rep.overall_status)}.`
      );
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      if (activeKey.current !== startKey) return;
      if (err instanceof Problem && [401, 403, 404].includes(err.status)) {
        c.refresh("Access changed or resource unavailable.");
        return;
      }
      setStatusMsg("");
      setErrMsg(
        err instanceof Problem ? err.message : "Could not check drawing."
      );
    } finally {
      if (activeKey.current === startKey) setBusy(false);
    }
  };

  const handleExplainCheck = async () => {
    if (!activeCheck) return;
    const startKey = scopeKey;
    explainCtrl.current?.abort();
    const ctrl = new AbortController();
    explainCtrl.current = ctrl;
    setExplainState({ kind: "loading" });
    try {
      const url = `/api/projects/${encodeURIComponent(
        r.project_id
      )}/revisions/${encodeURIComponent(
        r.id
      )}/drawings/checks/${encodeURIComponent(activeCheck.id)}/explain`;
      const data = await request<DrawingCheckExplanation>(url, {
        method: "POST",
        csrf: c.identity.csrf,
        signal: ctrl.signal,
      });
      if (activeKey.current !== startKey) return;
      setExplainState({ kind: "done", payload: data });
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      if (activeKey.current !== startKey) return;
      if (err instanceof Problem && [401, 403, 404].includes(err.status)) {
        c.refresh("Access changed or resource unavailable.");
        return;
      }
      setExplainState({
        kind: "error",
        message:
          err instanceof Problem
            ? err.status === 409
              ? "Drawing check explanation already running."
              : err.message
            : "Could not explain drawing check.",
      });
    }
  };

  return (
    <section className="g04Panel g04DrawingPanel">
      <div className="g03IntelHead">
        <h2>Review drawings &amp; bounded DXF checker</h2>
        <span className="g03Pill">ASCII DXF R2010 · mm · Review only</span>
      </div>
      {statusMsg && (
        <p className="g03MetaText" role="status">
          {statusMsg}
        </p>
      )}
      {errMsg && (
        <p className="g03Warn" role="alert">
          {errMsg}
        </p>
      )}

      <div className="g04Split">
        <div className="g04Card">
          <h3>Derived 4-view review drawing</h3>
          <p className="g03MetaText">
            Generates Front, Top, Right Side, and Isometric orthographic views
            from the approved CAD revision only. Historical files stay
            immutable.
          </p>
          {canExport ? (
            <>
              {b && approvedHead ? (
                <div className="g03Controls">
                  <label>
                    Sheet note (optional)
                    <input
                      maxLength={120}
                      value={titleNote}
                      onChange={(e) => setTitleNote(e.target.value)}
                      placeholder="Review note"
                    />
                  </label>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleGenerate()}
                  >
                    Generate DXF review drawing
                  </button>
                </div>
              ) : (
                <p className="g03MetaText">
                  Generation locked: requires a currently approved, non-stale
                  head bundle.
                </p>
              )}
            </>
          ) : (
            <p className="g03MetaText">DXF export unavailable for viewers.</p>
          )}

          {drawings.length ? (
            <ul className="g04List">
              {drawings.map((d) => (
                <li key={d.id} className="g04SubCard">
                  <strong>{d.filename}</strong> · v{d.approval_version} ·{" "}
                  {d.template_version}
                  <p className="g03MetaText">
                    {utc(d.created)} · Scale{" "}
                    {String(d.metadata.ortho_scale_label ?? "")} · digest{" "}
                    {d.digest.slice(0, 12)}
                  </p>
                  {canExport && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleDownload(d)}
                    >
                      Download DXF ({d.filename})
                    </button>
                  )}
                </li>
              ))}
            </ul>
          ) : (
            <p className="g03MetaText">
              No generated DXF review drawings saved for this bundle yet.
            </p>
          )}
        </div>

        <div className="g04Card">
          <h3>Check DXF drawing against R{r.number}</h3>
          <p className="g03MetaText">
            Inspects rendered DXF entities (`TEXT`, `LWPOLYLINE`, view labels,
            CAD extents, findings) up to 2 MB. PDF/DWG, XREFs, images, and
            unconfigured tolerances remain unsupported/unknown.
          </p>
          {canExport ? (
            <form onSubmit={(e) => void handleCheckUpload(e)}>
              <label>
                Drawing file (.dxf up to 2 MB)
                <input
                  ref={fileRef}
                  type="file"
                  accept=".dxf"
                  aria-label="Drawing file"
                />
              </label>
              <div className="g03Controls">
                <label>
                  Configured general tolerance mm (optional)
                  <input
                    type="number"
                    step="any"
                    min="0"
                    max="100"
                    value={tolInput}
                    onChange={(e) => setTolInput(e.target.value)}
                    placeholder="Leave blank = unknown"
                  />
                </label>
                <label>
                  <input
                    type="checkbox"
                    checked={weldReq}
                    onChange={(e) => setWeldReq(e.target.checked)}
                  />{" "}
                  Require weld spec check
                </label>
              </div>
              <button type="submit" disabled={busy}>
                Check uploaded drawing
              </button>
            </form>
          ) : (
            <p className="g03MetaText">
              Drawing upload checks unavailable for viewers.
            </p>
          )}

          {checks.length > 0 && (
            <div className="g03Controls">
              <label>
                Check history
                <select
                  aria-label="Drawing check history"
                  value={activeCheck?.id ?? ""}
                  onChange={(e) => {
                    const found =
                      checks.find((x) => x.id === e.target.value) ?? null;
                    setActiveCheck(found);
                    setExplainState({ kind: "idle" });
                  }}
                >
                  {checks.map((chk) => (
                    <option key={chk.id} value={chk.id}>
                      {chk.source_filename} · {chk.overall_status} ·{" "}
                      {utc(chk.created)}
                    </option>
                  ))}
                </select>
              </label>
            </div>
          )}

          {activeCheck && (
            <div className="g04CheckResult">
              <p>
                <strong>
                  {drawingOverallLabel(activeCheck.overall_status)}
                </strong>{" "}
                · {activeCheck.verified_count} verified ·{" "}
                {activeCheck.mismatch_count} mismatch ·{" "}
                {activeCheck.missing_count} missing ·{" "}
                {activeCheck.unknown_count} unknown ·{" "}
                {activeCheck.unsupported_count} unsupported
              </p>
              <div className="g03Controls">
                <button
                  type="button"
                  disabled={
                    explainState.kind === "loading" ||
                    activeCheck.overall_status === "unsupported"
                  }
                  onClick={() => void handleExplainCheck()}
                >
                  {explainState.kind === "loading"
                    ? "Checking explanation..."
                    : "Explain drawing check (AI)"}
                </button>
                <span className="g03MetaText">
                  {aiStatus?.status === "ready"
                    ? `Local AI (${aiStatus.model ?? "ollama"})`
                    : "Optional AI disabled or offline"}
                </span>
              </div>

              {explainState.kind === "error" && (
                <p className="g03Warn" role="alert">
                  {explainState.message}
                </p>
              )}
              {explainState.kind === "done" && (
                <div className="g03AiSummaryBox">
                  {explainState.payload.explanation ? (
                    <>
                      <strong>
                        Advisory AI summary (
                        {explainState.payload.provenance.model})
                      </strong>
                      <p>{explainState.payload.explanation.headline}</p>
                      <ul>
                        {(
                          explainState.payload.explanation.evidence_facts ?? []
                        ).map((f) => (
                          <li key={f.fact_id}>{f.statement}</li>
                        ))}
                      </ul>
                    </>
                  ) : (
                    <>
                      <strong>Not AI inference</strong>
                      <p>
                        Deterministic drawing report retained (
                        {explainState.payload.status}
                        {explainState.payload.reason_code
                          ? `: ${explainState.payload.reason_code}`
                          : ""}
                        ).
                      </p>
                    </>
                  )}
                </div>
              )}

              <ul className="g04List">
                {activeCheck.items.map((item, idx) => (
                  <li key={`${item.field_id}-${idx}`} className="g04SubCard">
                    <strong>{item.field_id}</strong> · {item.status} ·{" "}
                    {item.location}
                    <p className="g03MetaText">
                      Observed: {item.observed_value ?? "Missing"} | Expected:{" "}
                      {item.expected_rule}
                    </p>
                    <p>
                      {item.reason} <em>{item.corrective_action}</em>
                    </p>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </div>
    </section>
  );
});
