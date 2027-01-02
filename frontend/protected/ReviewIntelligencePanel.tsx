import { useEffect, useRef, useState } from "react";
import { Problem, request } from "./api";
import {
  assessmentBadgeLabel,
  bindingStatusLabel,
  correspondenceLabel,
  deltaCardMatchesFilter,
  formatIntelligenceDisplayText,
  g03StatusSummary,
  intelligenceQuery,
  intelligenceScopeKey,
  lineageLabel,
  passiveLoadError,
  pathRouteChangeLabel,
  scopeModeLabel,
  verificationBadgeLabel,
} from "./recommendLogic";
import { checkKindLabel } from "./designScope";
import { useAiStatus } from "./useAiStatus";
import type {
  Bundle,
  ComparisonSummaryResponse,
  Revision,
  RevisionIntelligence,
} from "./wire";
import type { Controls } from "./workspace";

type Props = {
  c: Controls;
  projectId: string;
  targetRevisionId: string;
  targetRunId: string;
  targetBundleId?: string;
  priorBundle?: Bundle;
  previousRevision?: Revision;
};

type CompareAIState =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "done"; payload: ComparisonSummaryResponse }
  | { kind: "error"; message: string };

export function ReviewIntelligencePanel({
  c,
  projectId,
  targetRevisionId,
  targetRunId,
  targetBundleId,
  priorBundle,
  previousRevision,
}: Props) {
  const aiStatus = useAiStatus(c);
  const baseRevisionId = targetBundleId
    ? priorBundle?.revision_id
    : previousRevision?.id;
  const baseRunId = targetBundleId
    ? priorBundle?.run_id
    : previousRevision?.run_id;
  const baseBundleId = targetBundleId ? priorBundle?.id : undefined;

  const hasBaseline = Boolean(
    baseRevisionId &&
      ((targetBundleId && baseBundleId) || (!targetBundleId && baseRunId))
  );

  const scopeKey = hasBaseline
    ? intelligenceScopeKey(
        projectId,
        targetRevisionId,
        targetRunId,
        baseRevisionId!,
        baseRunId,
        targetBundleId,
        baseBundleId
      )
    : "none";

  const activeKey = useRef(scopeKey);
  const mounted = useRef(true);
  const [intel, setIntel] = useState<RevisionIntelligence | null>(null);
  const [loadErr, setLoadErr] = useState("");
  const [deltaFilter, setDeltaFilter] = useState<
    "all" | "regressions" | "policy_or_provisional" | "resolved"
  >("all");
  const [aiState, setAiState] = useState<CompareAIState>({ kind: "idle" });
  const aiController = useRef<AbortController | null>(null);

  useEffect(() => {
    mounted.current = true;
    activeKey.current = scopeKey;
    aiController.current?.abort();
    setAiState({ kind: "idle" });
    setIntel(null);
    setLoadErr("");

    if (!hasBaseline || !baseRevisionId) {
      return () => {
        mounted.current = false;
      };
    }

    const ctrl = new AbortController();
    const q = intelligenceQuery({
      baseRunId,
      bundleId: targetBundleId,
      baseBundleId,
    });
    const url = `/api/projects/${encodeURIComponent(
      projectId
    )}/revisions/${encodeURIComponent(
      targetRevisionId
    )}/runs/${encodeURIComponent(
      targetRunId
    )}/intelligence/${encodeURIComponent(baseRevisionId)}`;
    request<RevisionIntelligence>(url, {
      signal: ctrl.signal,
      query: Object.keys(q).length ? q : undefined,
    })
      .then((data) => {
        if (!mounted.current || activeKey.current !== scopeKey) return;
        setIntel(data);
      })
      .catch((err) => {
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (!mounted.current || activeKey.current !== scopeKey) return;
        setLoadErr(
          passiveLoadError(err, "Could not load revision intelligence.")
        );
      });

    return () => {
      mounted.current = false;
      ctrl.abort();
      aiController.current?.abort();
    };
  }, [scopeKey]);

  const requestComparisonSummary = async () => {
    if (!hasBaseline || !baseRevisionId) return;
    const startKey = scopeKey;
    aiController.current?.abort();
    const ctrl = new AbortController();
    aiController.current = ctrl;
    setAiState({ kind: "loading" });

    try {
      const url = `/api/projects/${encodeURIComponent(
        projectId
      )}/revisions/${encodeURIComponent(
        targetRevisionId
      )}/runs/${encodeURIComponent(
        targetRunId
      )}/intelligence/${encodeURIComponent(baseRevisionId)}/summarize`;
      const data = await request<ComparisonSummaryResponse>(url, {
        method: "POST",
        csrf: c.identity.csrf,
        body: {
          base_run_id: baseRunId ?? null,
          bundle_id: targetBundleId ?? null,
          base_bundle_id: baseBundleId ?? null,
        },
        signal: ctrl.signal,
      });
      if (!mounted.current || activeKey.current !== startKey) return;
      setIntel(data.intelligence);
      setAiState({ kind: "done", payload: data });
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
      setAiState({
        kind: "error",
        message:
          err instanceof Problem
            ? err.message
            : "Comparison AI synthesis failed.",
      });
    }
  };

  const payload = aiState.kind === "done" ? aiState.payload : null;
  const verifiedSummary =
    payload?.status === "available" && payload.summary ? payload.summary : null;

  const filteredStatic =
    intel?.static_deltas.filter((d) =>
      deltaCardMatchesFilter(d, deltaFilter)
    ) ?? [];
  const filteredPath =
    intel?.path_deltas.filter((d) => deltaCardMatchesFilter(d, deltaFilter)) ??
    [];

  return (
    <section
      className="g03ReviewIntel"
      aria-label="Revision and follow-up intelligence"
      data-testid="revision-intelligence"
    >
      <div className="g03IntelHead">
        <h2>Revision &amp; follow-up intelligence</h2>
        {intel && (
          <span className="g03Pill">
            {scopeModeLabel(intel.scope_mode)} · r{intel.baseline_number} → r
            {intel.target_number} · {lineageLabel(intel.baseline_lineage)}
          </span>
        )}
      </div>

      {!hasBaseline && (
        <p>
          Select a baseline validation bundle or revision above to inspect
          physical vs policy comparison intelligence.
        </p>
      )}

      {loadErr && <p className="g03Warn">{loadErr}</p>}

      {intel && (
        <>
          {intel.stale_target && (
            <p className="g03Warn" role="status">
              Target bundle/run is stale; revalidate before confirming final
              closure.
            </p>
          )}

          <div className="g03SummaryGrid">
            <div className="g03Stat">
              <strong>{intel.summary_counts.resolved_verified}</strong>
              <span>Verified resolved</span>
            </div>
            <div className="g03Stat">
              <strong>
                {intel.summary_counts.resolved_provisional_or_context}
              </strong>
              <span>Provisional / context</span>
            </div>
            <div className="g03Stat">
              <strong>{intel.summary_counts.improved_open}</strong>
              <span>Improved (open)</span>
            </div>
            <div className="g03Stat">
              <strong>
                {intel.summary_counts.worsened_issue +
                  intel.summary_counts.new_issue}
              </strong>
              <span>Worsened / new risks</span>
            </div>
            <div className="g03Stat">
              <strong>{intel.summary_counts.criteria_or_route_changed}</strong>
              <span>Criteria / route changed</span>
            </div>
            <div className="g03Stat">
              <strong>{intel.summary_counts.unverified_or_dropped}</strong>
              <span>Unverified / dropped</span>
            </div>
          </div>

          <div className="g03Controls">
            <button
              type="button"
              disabled={aiState.kind === "loading"}
              onClick={requestComparisonSummary}
            >
              {aiState.kind === "loading"
                ? "Synthesizing comparison..."
                : "Synthesize comparison (AI)"}
            </button>
            <label>
              Intelligence view{" "}
              <select
                aria-label="Intelligence verification filter"
                value={deltaFilter}
                onChange={(e) =>
                  setDeltaFilter(
                    e.target.value as
                      | "all"
                      | "regressions"
                      | "policy_or_provisional"
                      | "resolved"
                  )
                }
              >
                <option value="all">
                  All deltas (
                  {intel.static_deltas.length + intel.path_deltas.length})
                </option>
                <option value="regressions">
                  Regressions &amp; open blockers
                </option>
                <option value="policy_or_provisional">
                  Policy / route / provisional / dropped
                </option>
                <option value="resolved">Verified physical resolutions</option>
              </select>
            </label>
          </div>

          {!verifiedSummary && (
            <p className="g03FallbackNote">
              <span className="g03Pill">Not AI inference</span>{" "}
              {payload
                ? g03StatusSummary(
                    payload.status,
                    payload.reason_code,
                    aiStatus
                  )
                : aiState.kind === "error"
                ? aiState.message
                : intel.skip_reason ??
                  "Deterministic verification matrix separates physical separation deltas from policy threshold changes, route changes, and unverified/dropped checks."}
            </p>
          )}

          {verifiedSummary && payload && (
            <div className="g03AiSummaryBox" aria-live="polite">
              <p>
                <strong>
                  AI comparison ({assessmentBadgeLabel(verifiedSummary)}):
                </strong>{" "}
                {formatIntelligenceDisplayText(verifiedSummary.headline)}
              </p>
              {(verifiedSummary.key_highlights?.length ?? 0) > 0 && (
                <ul>
                  {verifiedSummary.key_highlights?.map((line, i) => (
                    <li key={i}>{formatIntelligenceDisplayText(line)}</li>
                  ))}
                </ul>
              )}
              {(verifiedSummary.next_steps?.length ?? 0) > 0 && (
                <>
                  <h3>Verified follow-up next steps</h3>
                  <ul>
                    {verifiedSummary.next_steps?.map((step, i) => (
                      <li key={i}>{formatIntelligenceDisplayText(step)}</li>
                    ))}
                  </ul>
                </>
              )}
              <p className="g03MetaText">
                {payload.provenance.provider ?? "provider"} /{" "}
                {payload.provenance.model ?? "model"} ·{" "}
                {payload.provenance.prompt_version ?? "mechdex-recommend-v3"} ·{" "}
                {payload.provenance.latency_ms ?? 0} ms · assessment{" "}
                {verifiedSummary.overall_assessment}
              </p>
            </div>
          )}

          <div className="g03CompareColumns">
            <div>
              <h3>Static pair verification deltas ({filteredStatic.length})</h3>
              {filteredStatic.length === 0 && (
                <p>No matching static pair deltas.</p>
              )}
              {filteredStatic.map((sd) => (
                <article key={sd.delta_id} className="g03DeltaCard">
                  <div className="g03IntelHead">
                    <strong>{sd.occurrence_labels.join(" / ")}</strong>
                    <span className="g03Pill">
                      {verificationBadgeLabel(sd.verification_status)}
                    </span>
                  </div>
                  <p>
                    {formatIntelligenceDisplayText(sd.physical_vs_policy_note)}
                  </p>
                  <p className="g03MetaText">
                    Correspondence:{" "}
                    {correspondenceLabel(sd.correspondence_status)} (
                    {sd.correspondence_verified ? "verified" : "unverified"}) ·
                    Legacy: {sd.legacy_change}
                  </p>
                  <ul>
                    {sd.reasons.map((reason, idx) => (
                      <li key={idx}>{formatIntelligenceDisplayText(reason)}</li>
                    ))}
                  </ul>
                  <details className="identities">
                    <summary>Technical record</summary>
                    <p>
                      Delta {sd.delta_id} · status {sd.verification_status}
                    </p>
                    <p>{sd.physical_vs_policy_note}</p>
                  </details>
                </article>
              ))}
            </div>

            <div>
              <h3>Path &amp; obstacle deltas ({filteredPath.length})</h3>
              {filteredPath.length === 0 && (
                <p>No path deltas in current scope.</p>
              )}
              {filteredPath.map((pd) => (
                <article key={pd.delta_id} className="g03DeltaCard">
                  <div className="g03IntelHead">
                    <strong>{checkKindLabel(pd.kind)} path</strong>
                    <span className="g03Pill">
                      {verificationBadgeLabel(pd.verification_status)}
                    </span>
                  </div>
                  <p>
                    {formatIntelligenceDisplayText(
                      pd.physical_vs_policy_note,
                      pd.kind
                    )}
                  </p>
                  <p className="g03MetaText">
                    Target binding: {bindingStatusLabel(pd.binding_status)} ·{" "}
                    {pathRouteChangeLabel(pd.kind, pd.route_changed)} ·
                    Obstacles verified:{" "}
                    {pd.obstacle_verification_ok ? "yes" : "no"}
                  </p>
                  <ul>
                    {pd.reasons.map((reason, idx) => (
                      <li key={idx}>
                        {formatIntelligenceDisplayText(reason, pd.kind)}
                      </li>
                    ))}
                  </ul>
                  <details className="identities">
                    <summary>Technical record</summary>
                    <p>
                      Delta {pd.delta_id} · status {pd.verification_status} ·
                      binding {pd.binding_status}
                    </p>
                    <p>{pd.physical_vs_policy_note}</p>
                  </details>
                </article>
              ))}
            </div>
          </div>

          {(intel.unverified_items.length > 0 ||
            intel.new_risks.length > 0 ||
            intel.remaining_checklist.length > 0) && (
            <div className="g03CompareColumns">
              {intel.new_risks.length > 0 && (
                <div>
                  <h3>New or worsened risks</h3>
                  <ul>
                    {intel.new_risks.map((risk, idx) => (
                      <li key={idx}>{risk}</li>
                    ))}
                  </ul>
                </div>
              )}
              {(intel.unverified_items.length > 0 ||
                intel.remaining_checklist.length > 0) && (
                <div>
                  <h3>Verification &amp; follow-up checklist</h3>
                  <ul>
                    {[
                      ...intel.unverified_items,
                      ...intel.remaining_checklist,
                    ].map((item, idx) => (
                      <li key={idx}>{item}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}
        </>
      )}
    </section>
  );
}
