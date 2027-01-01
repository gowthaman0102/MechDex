import { memo, useEffect, useRef, useState } from "react";
import { Problem } from "./api";
import type { Controls } from "./workspace";
import type { AIStatus, RelatedCheckRef } from "./wire";
import { RecommendPanel } from "./RecommendPanel";
import {
  buildExplainRequest,
  describeStatus,
  deterministicSummaryLines,
  fallbackMessage,
  matchesScope,
  scopeIdentity,
  type AdviceResult,
  type AdviceScope,
} from "./findingAdviceLogic";

type Props = {
  c: Controls;
  scope: AdviceScope;
  revisionNumber: number;
  onLocateTarget?: () => void;
  locateLabel?: string;
  onLocatePose?: () => void;
  poseLabel?: string;
  onSelectCheck?: (ref: RelatedCheckRef) => void;
};

type ViewState =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "cancelled" }
  | { kind: "done"; result: AdviceResult }
  | { kind: "error"; message: string; retryable: boolean };

export const FindingAdvice = memo(function FindingAdvice({
  c,
  scope,
  revisionNumber,
  onLocateTarget,
  locateLabel,
  onLocatePose,
  poseLabel,
  onSelectCheck,
}: Props) {
  const [aiStatus, setAiStatus] = useState<AIStatus | null>(null);
  const [state, setState] = useState<ViewState>({ kind: "idle" });
  const [statusTick, recheckStatus] = useState(0);
  const activeController = useRef<AbortController | null>(null);
  const requestSeq = useRef(0);
  const mounted = useRef(true);
  const scopeKey = scopeIdentity(scope);

  useEffect(() => {
    mounted.current = true;
    const statusAbort = new AbortController();
    const readStatus = async () => {
      try {
        const res = await fetch("/api/ai/status", {
          credentials: "same-origin",
          cache: "no-store",
          redirect: "error",
          signal: statusAbort.signal,
        });
        if (res.status === 401 || res.status === 403) {
          if (mounted.current && c.active()) {
            setAiStatus({
              enabled: false,
              status: "unavailable",
              reason_code: "status_unavailable",
            });
          }
          return;
        }
        if (!res.ok) throw new Problem(res.status);
        const data = (await res.json()) as AIStatus;
        if (mounted.current && c.active() && !statusAbort.signal.aborted) {
          setAiStatus(data);
        }
      } catch (e) {
        if (
          statusAbort.signal.aborted ||
          (e instanceof Error && e.name === "AbortError")
        )
          return;
        if (mounted.current && c.active()) {
          setAiStatus({
            enabled: false,
            status: "unavailable",
            reason_code: "status_unreachable",
          });
        }
      }
    };
    void readStatus();
    return () => {
      mounted.current = false;
      statusAbort.abort();
      activeController.current?.abort();
      activeController.current = null;
    };
  }, [statusTick]);

  // Clear pending and displayed advisory output immediately if selection, user, or role changes.
  useEffect(() => {
    requestSeq.current += 1;
    activeController.current?.abort();
    activeController.current = null;
    setState({ kind: "idle" });
  }, [scopeKey, c.identity.id, c.p?.role]);

  const availability = describeStatus(aiStatus);

  function cancel() {
    requestSeq.current += 1;
    activeController.current?.abort();
    activeController.current = null;
    if (mounted.current) setState({ kind: "cancelled" });
  }

  async function requestAdvice() {
    if (activeController.current || !c.active()) return;
    const controller = new AbortController();
    const seq = ++requestSeq.current;
    const expectedKey = scopeKey;
    activeController.current = controller;
    setState({ kind: "loading" });
    try {
      const { path, body } = buildExplainRequest(scope);
      const response = await fetch(path, {
        method: "POST",
        credentials: "same-origin",
        cache: "no-store",
        redirect: "error",
        signal: controller.signal,
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": c.identity.csrf,
        },
        body: JSON.stringify(body),
      });
      if (
        !mounted.current ||
        !c.active() ||
        controller.signal.aborted ||
        requestSeq.current !== seq
      )
        return;
      if (
        response.status === 401 ||
        response.status === 403 ||
        response.status === 404
      ) {
        c.refresh("Access changed or resource unavailable.");
        return;
      }
      if (response.status === 409) {
        setState({
          kind: "error",
          message: "An explanation for this selection is already in progress.",
          retryable: true,
        });
        return;
      }
      if (!response.ok) throw new Problem(response.status);
      if (!response.headers.get("content-type")?.includes("application/json"))
        throw new Problem(502);
      const result = (await response.json()) as AdviceResult;
      if (
        !mounted.current ||
        !c.active() ||
        controller.signal.aborted ||
        requestSeq.current !== seq ||
        expectedKey !== scopeIdentity(scope)
      )
        return;
      if (!matchesScope(result, scope)) {
        setState({
          kind: "error",
          message:
            "Returned explanation did not match the selected record and was discarded.",
          retryable: true,
        });
        return;
      }
      setState({ kind: "done", result });
    } catch (e) {
      if (
        !mounted.current ||
        !c.active() ||
        controller.signal.aborted ||
        requestSeq.current !== seq ||
        (e instanceof Error && e.name === "AbortError")
      )
        return;
      setState({
        kind: "error",
        message:
          e instanceof Problem
            ? e.message + ". Deterministic results remain available."
            : "Connection unavailable. Deterministic results remain available.",
        retryable: true,
      });
    } finally {
      if (activeController.current === controller) {
        activeController.current = null;
      }
    }
  }

  const done = state.kind === "done" ? state.result : null;
  const verifiedExplanation =
    done?.status === "available" &&
    done.provenance.verified === true &&
    done.explanation
      ? done.explanation
      : null;

  const headingId =
    scope.kind === "static" ? "aiAdvisoryHeading" : "aiPathAdvisoryHeading";

  return (
    <aside
      className="aiAdvisory"
      aria-labelledby={headingId}
      data-ai-scope={scope.kind}
      data-ai-state={done ? done.status : state.kind}
    >
      <div className="aiAdvisoryHead">
        <h3 id={headingId}>AI advisory explanation</h3>
        <span className="aiBadge">Advisory only</span>
      </div>
      <p className="aiScope">
        R{revisionNumber} ·{" "}
        {scope.kind === "static"
          ? `Finding ${scope.findingId}`
          : `Path ${scope.resultId}` +
            (scope.obstacleId
              ? ` · Obstacle ${scope.obstacleId}`
              : " · Whole path")}
        {scope.bundleId ? ` · Bundle ${scope.bundleId}` : ""}
      </p>
      <p className="aiMeta">{availability.note}</p>

      <div className="tools aiActions">
        {state.kind === "loading" ? (
          <button type="button" onClick={cancel}>
            Cancel explanation
          </button>
        ) : (
          <button
            type="button"
            disabled={!availability.canRequest}
            onClick={() => void requestAdvice()}
          >
            {verifiedExplanation
              ? "Refresh explanation"
              : state.kind === "error" || (done && !verifiedExplanation)
              ? "Retry explanation"
              : scope.kind === "path"
              ? "Explain path"
              : "Explain finding"}
          </button>
        )}
        {availability.state === "unavailable" && (
          <button
            type="button"
            className="quiet"
            onClick={() => {
              setAiStatus(null);
              recheckStatus((n) => n + 1);
            }}
          >
            Recheck AI status
          </button>
        )}
        {onLocateTarget && (
          <button type="button" className="quiet" onClick={onLocateTarget}>
            {locateLabel ?? "Locate in 3D"}
          </button>
        )}
        {onLocatePose && (
          <button type="button" className="quiet" onClick={onLocatePose}>
            {poseLabel ?? "Jump to contact pose"}
          </button>
        )}
      </div>

      {state.kind === "loading" && (
        <p role="status" className="aiStatus">
          Requesting advisory explanation from the local model…
        </p>
      )}
      {state.kind === "cancelled" && (
        <p role="status" className="aiStatus">
          Explanation request cancelled. Deterministic results remain available.
        </p>
      )}
      {state.kind === "error" && (
        <p role="alert" className="aiError">
          {state.message}
        </p>
      )}
      {done && !verifiedExplanation && (
        <>
          <p role="status" className="aiStatus">
            {fallbackMessage(done)}
          </p>
          <div className="aiFallback" data-ai-fallback="deterministic">
            <div className="aiAdvisoryHead">
              <h4>Deterministic fallback</h4>
              <span className="aiFallbackBadge">Not AI inference</span>
            </div>
            {done.stale && (
              <p className="aiStale" role="status">
                Historical or superseded evaluation. Confirm currentness above.
              </p>
            )}
            <ul>
              {deterministicSummaryLines(done).map((line, idx) => (
                <li key={idx}>{line}</li>
              ))}
            </ul>
          </div>
        </>
      )}
      {verifiedExplanation && done && (
        <div className="aiBody" aria-live="polite">
          {done.stale && (
            <p className="aiStale" role="status">
              A newer evaluation, specification, or bundle exists for this
              revision. Confirm currentness above before acting.
            </p>
          )}
          <p className="aiSummary">
            <strong>AI headline:</strong> {verifiedExplanation.summary}
          </p>
          <h4>Verified source evidence</h4>
          <ul>
            {verifiedExplanation.evidence_notes.map((note, idx) => (
              <li key={idx}>{note}</li>
            ))}
          </ul>
          <h4>Limitations</h4>
          <ul>
            {verifiedExplanation.limitations.map((lim, idx) => (
              <li key={idx}>{lim}</li>
            ))}
          </ul>
          <p className="aiProvenance">
            Deterministic result above is authoritative ·{" "}
            {done.provenance.provider ?? "provider"} /{" "}
            {done.provenance.model ?? "model"} ·{" "}
            {done.provenance.prompt_version ?? "v2"} ·{" "}
            {done.provenance.latency_ms ?? 0} ms · controlling factor{" "}
            {verifiedExplanation.controlling_factor} · facts rendered from saved
            records
          </p>
        </div>
      )}
      <RecommendPanel
        c={c}
        scope={scope}
        aiStatus={aiStatus}
        onSelectCheck={onSelectCheck}
      />
    </aside>
  );
});
