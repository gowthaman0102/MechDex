import { memo, useEffect, useRef, useState } from "react";
import { Problem, request } from "./api";
import {
  focusBandLabel,
  formatAdviceDisplayText,
  g03StatusSummary,
  passiveLoadError,
  priorityMetricLabel,
  scopeModeLabel,
  worklistScopeKey,
} from "./recommendLogic";
import { useAiStatus } from "./useAiStatus";
import type {
  EvaluationWorklist,
  PrioritiesSummaryResponse,
  WorklistPriorityItem,
} from "./wire";
import type { Controls } from "./workspace";
import { countLabel } from "./designScope";

type Props = {
  c: Controls;
  projectId: string;
  revisionId: string;
  runId: string;
  bundleId?: string;
  onJumpToItem: (item: WorklistPriorityItem) => void;
};

type SumState =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "done"; payload: PrioritiesSummaryResponse }
  | { kind: "error"; message: string };

export const WorklistPanel = memo(function WorklistPanel({
  c,
  projectId,
  revisionId,
  runId,
  bundleId,
  onJumpToItem,
}: Props) {
  const aiStatus = useAiStatus(c);
  const scopeKey = worklistScopeKey(projectId, revisionId, runId, bundleId);
  const activeKey = useRef(scopeKey);
  const mounted = useRef(true);
  const [worklist, setWorklist] = useState<EvaluationWorklist | null>(null);
  const [loadErr, setLoadErr] = useState("");
  const [bandFilter, setBandFilter] = useState<string>("all");
  const [sumState, setSumState] = useState<SumState>({ kind: "idle" });
  const sumController = useRef<AbortController | null>(null);

  useEffect(() => {
    mounted.current = true;
    activeKey.current = scopeKey;
    sumController.current?.abort();
    setSumState({ kind: "idle" });
    setWorklist(null);
    setLoadErr("");

    const ctrl = new AbortController();
    const url = `/api/projects/${encodeURIComponent(
      projectId
    )}/revisions/${encodeURIComponent(revisionId)}/runs/${encodeURIComponent(
      runId
    )}/priorities`;
    request<EvaluationWorklist>(url, {
      signal: ctrl.signal,
      query: bundleId ? { bundle_id: bundleId } : undefined,
    })
      .then((data) => {
        if (!mounted.current || activeKey.current !== scopeKey) return;
        setWorklist(data);
      })
      .catch((err) => {
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (!mounted.current || activeKey.current !== scopeKey) return;
        setLoadErr(
          passiveLoadError(err, "Could not load evaluation worklist.")
        );
      });

    return () => {
      mounted.current = false;
      ctrl.abort();
      sumController.current?.abort();
    };
  }, [scopeKey]);

  const requestSummary = async () => {
    const startKey = scopeKey;
    sumController.current?.abort();
    const ctrl = new AbortController();
    sumController.current = ctrl;
    setSumState({ kind: "loading" });

    try {
      const url = `/api/projects/${encodeURIComponent(
        projectId
      )}/revisions/${encodeURIComponent(revisionId)}/runs/${encodeURIComponent(
        runId
      )}/priorities/summarize`;
      const data = await request<PrioritiesSummaryResponse>(url, {
        method: "POST",
        csrf: c.identity.csrf,
        body: { bundle_id: bundleId ?? null },
        signal: ctrl.signal,
      });
      if (!mounted.current || activeKey.current !== startKey) return;
      setWorklist(data.worklist);
      setSumState({ kind: "done", payload: data });
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      if (!mounted.current || activeKey.current !== startKey) return;
      if (
        err instanceof Problem &&
        (err.status === 401 || err.status === 403)
      ) {
        c.refresh("Check access.");
        return;
      }
      setSumState({
        kind: "error",
        message:
          err instanceof Problem
            ? err.message
            : "Priority synthesis request failed.",
      });
    }
  };

  const sumPayload = sumState.kind === "done" ? sumState.payload : null;
  const verifiedSum =
    sumPayload?.status === "available" && sumPayload.summary
      ? sumPayload.summary
      : null;

  const shownItems =
    worklist?.items.filter(
      (it) => bandFilter === "all" || it.priority_band === bandFilter
    ) ?? [];

  return (
    <section
      className="aiAdvisory worklistPanel"
      aria-label="Correction priorities"
      data-testid="correction-priorities"
    >
      <div className="aiAdvisoryHead">
        <h2>Correction priorities</h2>
        <span className="aiBadge">
          {worklist
            ? `${scopeModeLabel(worklist.coverage.scope_mode)} · ${
                worklist.coverage.blocking_count
              } blocking / ${worklist.coverage.total_checks} total`
            : "Loading scope"}
        </span>
      </div>

      {loadErr && <p className="aiStatus">{loadErr}</p>}

      {worklist && (
        <>
          <p className="aiScope">{worklist.coverage.scope_disclosure}</p>
          {worklist.stale && (
            <p className="aiStale" role="status">
              Evaluation scope is stale or superseded. Revalidate before
              approval.
            </p>
          )}

          <div className="aiTools">
            <button
              type="button"
              disabled={sumState.kind === "loading"}
              onClick={requestSummary}
            >
              {sumState.kind === "loading"
                ? "Synthesizing priorities..."
                : "Synthesize priorities (AI)"}
            </button>
            <label>
              Priority band{" "}
              <select
                aria-label="Priority band filter"
                value={bandFilter}
                onChange={(e) => setBandFilter(e.target.value)}
              >
                <option value="all">All ({worklist.items.length})</option>
                <option value="P1_blocker_or_missing_evidence">
                  Blockers &amp; missing evidence
                </option>
                <option value="P2_review_required">Review required</option>
                <option value="P3_optional_issue">Optional issues</option>
                <option value="P4_clear_retain">Clear / retain</option>
              </select>
            </label>
          </div>

          {!verifiedSum && (
            <p className="aiStatus">
              <span className="aiFallbackBadge">Not AI inference</span>{" "}
              {sumPayload
                ? g03StatusSummary(
                    sumPayload.status,
                    sumPayload.reason_code,
                    aiStatus
                  )
                : sumState.kind === "error"
                ? sumState.message
                : worklist.skip_reason ??
                  "Deterministic worklist ranked separately by blocking tier, severity, and unit family (mm vs mm³ never summed)."}
            </p>
          )}

          {verifiedSum && sumPayload && (
            <div className="aiBody" aria-live="polite">
              <p className="aiSummary">
                <strong>
                  AI synthesis ({focusBandLabel(verifiedSum.focus_band)}):
                </strong>{" "}
                {formatAdviceDisplayText(verifiedSum.headline)}
              </p>
              <p className="aiMeta">{verifiedSum.scope_note}</p>
              {(verifiedSum.top_priority_checks?.length ?? 0) > 0 && (
                <ul>
                  {verifiedSum.top_priority_checks?.map((pick) => (
                    <li key={pick.check_id}>
                      {formatAdviceDisplayText(pick.summary_line)}
                    </li>
                  ))}
                </ul>
              )}
              <p className="aiProvenance">
                {sumPayload.provenance.provider ?? "provider"} /{" "}
                {sumPayload.provenance.model ?? "model"} ·{" "}
                {sumPayload.provenance.prompt_version ?? "mechdex-recommend-v3"}{" "}
                · {sumPayload.provenance.latency_ms ?? 0} ms · band{" "}
                {verifiedSum.focus_band}
              </p>
            </div>
          )}

          {worklist.groups.length > 0 && (
            <div className="g03GroupRow">
              <h3>Occurrence-linked check groups</h3>
              <ul className="g03GroupList">
                {worklist.groups.slice(0, 6).map((g) => (
                  <li key={g.group_id} className="g03GroupCard">
                    <strong>{g.title}</strong> (
                    {countLabel(g.check_count, "check")} · {g.static_count}{" "}
                    static / {g.path_count} path)
                    <p className="aiMeta">{g.note}</p>
                  </li>
                ))}
              </ul>
            </div>
          )}

          <div
            className="g03TableWrap"
            role="region"
            aria-label="Correction priorities table"
            tabIndex={0}
          >
            <table>
              <thead>
                <tr>
                  <th>Rank</th>
                  <th>Check</th>
                  <th>State</th>
                  <th>Metric</th>
                  <th>Next corrective step</th>
                  <th>Inspect</th>
                </tr>
              </thead>
              <tbody>
                {shownItems.map((it) => (
                  <tr key={it.check_id}>
                    <td>#{it.priority_rank}</td>
                    <td>
                      {it.kind} · {it.required ? "required" : "optional"}
                    </td>
                    <td>
                      {it.state} ({it.severity})
                    </td>
                    <td>{priorityMetricLabel(it)}</td>
                    <td>
                      <strong>{it.primary_action.title}</strong>
                      <div className="aiMeta">{it.priority_reason}</div>
                    </td>
                    <td>
                      <button type="button" onClick={() => onJumpToItem(it)}>
                        Open check
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
});
