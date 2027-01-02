import { memo, useEffect, useRef, useState } from "react";
import { Problem, request } from "./api";
import { type AdviceScope } from "./findingAdviceLogic";
import {
  actionCategoryLabel,
  actionDisplayLabel,
  formatAdviceDisplayText,
  g03StatusSummary,
  passiveLoadError,
  recommendationScopeKey,
  recommendationTargets,
  scopeModeLabel,
} from "./recommendLogic";
import type {
  AIStatus,
  FocusedGuidance,
  FocusedRecommendationResponse,
  RelatedCheckRef,
} from "./wire";
import type { Controls } from "./workspace";

type Props = {
  c: Controls;
  scope: AdviceScope;
  aiStatus: AIStatus | null;
  onSelectCheck?: (ref: RelatedCheckRef) => void;
};

type RecState =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "done"; payload: FocusedRecommendationResponse }
  | { kind: "error"; message: string };

export const RecommendPanel = memo(function RecommendPanel({
  c,
  scope,
  aiStatus,
  onSelectCheck,
}: Props) {
  const scopeKey = recommendationScopeKey(scope);
  const activeKey = useRef(scopeKey);
  const mounted = useRef(true);
  const [guidance, setGuidance] = useState<FocusedGuidance | null>(null);
  const [loadErr, setLoadErr] = useState("");
  const [recState, setRecState] = useState<RecState>({ kind: "idle" });
  const recController = useRef<AbortController | null>(null);

  useEffect(() => {
    mounted.current = true;
    activeKey.current = scopeKey;
    recController.current?.abort();
    setRecState({ kind: "idle" });
    setGuidance(null);
    setLoadErr("");

    const ctrl = new AbortController();
    const { getPath, getQuery } = recommendationTargets(scope);
    request<FocusedGuidance>(getPath, {
      signal: ctrl.signal,
      query: getQuery,
    })
      .then((data) => {
        if (!mounted.current || activeKey.current !== scopeKey) return;
        setGuidance(data);
      })
      .catch((err) => {
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (!mounted.current || activeKey.current !== scopeKey) return;
        setLoadErr(
          passiveLoadError(err, "Could not load corrective guidance.")
        );
      });

    return () => {
      mounted.current = false;
      ctrl.abort();
      recController.current?.abort();
    };
  }, [scopeKey]);

  const requestAISynthesis = async () => {
    const startKey = scopeKey;
    recController.current?.abort();
    const ctrl = new AbortController();
    recController.current = ctrl;
    setRecState({ kind: "loading" });

    try {
      const { postOp, postBody, postParams } = recommendationTargets(scope);
      const url = postOp
        .replace(/^(POST|GET|PUT|DELETE) /, "")
        .replace(/\{(\w+)\}/g, (_, k) =>
          encodeURIComponent(postParams[k] ?? "")
        );
      const data = await request<FocusedRecommendationResponse>(url, {
        method: "POST",
        csrf: c.identity.csrf,
        body: postBody,
        signal: ctrl.signal,
      });
      if (!mounted.current || activeKey.current !== startKey) return;
      setGuidance(data.guidance);
      setRecState({ kind: "done", payload: data });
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
      setRecState({
        kind: "error",
        message:
          err instanceof Problem ? err.message : "AI synthesis request failed.",
      });
    }
  };

  const recPayload = recState.kind === "done" ? recState.payload : null;
  const verifiedRec =
    recPayload?.status === "available" && recPayload.recommendation
      ? recPayload.recommendation
      : null;

  return (
    <div className="g03SubPanel" data-testid="focused-recommendations">
      <div className="aiAdvisoryHead">
        <h3>Suggested corrections</h3>
        <span className="aiBadge">
          {guidance
            ? `Guidance · ${scopeModeLabel(guidance.scope_mode)}`
            : "Corrective guidance"}
        </span>
      </div>

      {loadErr && <p className="aiStatus">{loadErr}</p>}

      {guidance && (
        <>
          {guidance.stale && (
            <p className="aiStale" role="status">
              Snapshot is stale or historical; revalidate before acting on
              approval.
            </p>
          )}
          <p className="aiSummary">
            <strong>Condition:</strong> {guidance.condition_summary}
          </p>
          <p className="aiMeta">
            <strong>Controlling rule:</strong> {guidance.controlling_rule}
          </p>
          <p className="aiMeta">
            <strong>Measured:</strong> {guidance.measured_condition} ·{" "}
            <strong>Target:</strong> {guidance.target_condition}
          </p>

          <div className="aiTools">
            <button
              type="button"
              disabled={recState.kind === "loading"}
              onClick={requestAISynthesis}
            >
              {recState.kind === "loading"
                ? "Synthesizing correction..."
                : "Synthesize correction (AI)"}
            </button>
          </div>

          {!verifiedRec && (
            <p className="aiStatus">
              <span className="aiFallbackBadge">Not AI inference</span>{" "}
              {recPayload
                ? g03StatusSummary(
                    recPayload.status,
                    recPayload.reason_code,
                    aiStatus
                  )
                : recState.kind === "error"
                ? recState.message
                : guidance.skip_reason ??
                  "Deterministic corrective options rendered from saved evidence."}
            </p>
          )}

          {verifiedRec && recPayload && (
            <div className="aiBody" aria-live="polite">
              <p className="aiSummary">
                <strong>
                  AI recommendation (
                  {actionDisplayLabel(
                    verifiedRec.primary_action_id,
                    guidance.actions
                  )}
                  ):
                </strong>{" "}
                {formatAdviceDisplayText(
                  verifiedRec.headline,
                  guidance.actions
                )}
              </p>
              <p className="aiMeta">
                {formatAdviceDisplayText(
                  verifiedRec.rationale,
                  guidance.actions
                )}
              </p>
              {(verifiedRec.expected_trade_offs?.length ?? 0) > 0 && (
                <>
                  <h4>Assumptions &amp; trade-offs</h4>
                  <ul>
                    {verifiedRec.expected_trade_offs?.map((item, idx) => (
                      <li key={idx}>
                        {formatAdviceDisplayText(item, guidance.actions)}
                      </li>
                    ))}
                  </ul>
                </>
              )}
              {(verifiedRec.verification_steps?.length ?? 0) > 0 && (
                <>
                  <h4>Verification workflow</h4>
                  <ul>
                    {verifiedRec.verification_steps?.map((step, idx) => (
                      <li key={idx}>
                        {formatAdviceDisplayText(step, guidance.actions)}
                      </li>
                    ))}
                  </ul>
                </>
              )}
              <p className="aiProvenance">
                {recPayload.provenance.provider ?? "provider"} /{" "}
                {recPayload.provenance.model ?? "model"} ·{" "}
                {recPayload.provenance.prompt_version ?? "mechdex-recommend-v3"}{" "}
                · {recPayload.provenance.latency_ms ?? 0} ms · action{" "}
                {verifiedRec.primary_action_id} · verified selection
              </p>
            </div>
          )}

          <h4>Deterministic action options ({guidance.actions.length})</h4>
          <ul className="g03ActionList">
            {guidance.actions.map((act) => (
              <li
                key={act.action_id}
                className={
                  verifiedRec?.primary_action_id === act.action_id
                    ? "g03Action g03ActionSelected"
                    : "g03Action"
                }
              >
                <div className="aiAdvisoryHead">
                  <strong>{act.title}</strong>
                  <span className="aiBadge">
                    {actionCategoryLabel(act.category)}
                  </span>
                </div>
                <p className="aiMeta">{act.rationale}</p>
                <p className="aiMeta">
                  <strong>Target:</strong> {act.target_condition}
                </p>
                {act.trade_offs.length > 0 && (
                  <p className="aiMeta">
                    <strong>Trade-offs:</strong> {act.trade_offs.join(" ")}
                  </p>
                )}
                {act.verification_steps.length > 0 && (
                  <p className="aiMeta">
                    <strong>Next:</strong> {act.verification_steps.join(" ")}
                  </p>
                )}
              </li>
            ))}
          </ul>

          {guidance.related_checks.length > 0 && (
            <>
              <h4>
                Linked checks sharing occurrences (
                {guidance.related_checks.length})
              </h4>
              <ul className="g03RelatedList">
                {guidance.related_checks.slice(0, 6).map((ref) => (
                  <li key={`${ref.kind}-${ref.check_id}`}>
                    <span>
                      {ref.kind} ({ref.state}, {ref.severity}) — {ref.summary}
                    </span>
                    {onSelectCheck && (
                      <button type="button" onClick={() => onSelectCheck(ref)}>
                        Open related check
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            </>
          )}
        </>
      )}
    </div>
  );
});
