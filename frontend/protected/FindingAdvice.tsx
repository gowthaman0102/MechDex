import { useEffect, useRef, useState } from "react";
import { Problem } from "./api";
import type { Controls } from "./workspace";
import type { AIStatus, FindingExplanation } from "./wire";
import {
  describeStatus,
  fallbackMessage,
  matchesScope,
  type AdviceScope,
} from "./findingAdviceLogic";

type Props = {
  c: Controls;
  scope: AdviceScope;
  revisionNumber: number;
};

type ViewState =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "cancelled" }
  | { kind: "done"; result: FindingExplanation }
  | { kind: "error"; message: string; retryable: boolean };

export function FindingAdvice({ c, scope, revisionNumber }: Props) {
  const [aiStatus, setAiStatus] = useState<AIStatus | null>(null);
  const [state, setState] = useState<ViewState>({ kind: "idle" });
  const [statusTick, recheckStatus] = useState(0);
  const activeController = useRef<AbortController | null>(null);
  const mounted = useRef(true);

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
          if (mounted.current && c.active()) c.refresh("Check access.");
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

  const availability = describeStatus(aiStatus);

  function cancel() {
    activeController.current?.abort();
    activeController.current = null;
    if (mounted.current) setState({ kind: "cancelled" });
  }

  async function requestAdvice() {
    if (activeController.current || !c.active()) return;
    const controller = new AbortController();
    activeController.current = controller;
    setState({ kind: "loading" });
    try {
      const path =
        `/api/projects/${encodeURIComponent(scope.projectId)}` +
        `/revisions/${encodeURIComponent(scope.revisionId)}` +
        `/runs/${encodeURIComponent(scope.runId)}` +
        `/findings/${encodeURIComponent(scope.findingId)}/explain`;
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
        body: JSON.stringify(
          scope.bundleId ? { bundle_id: scope.bundleId } : {}
        ),
      });
      if (!mounted.current || !c.active() || controller.signal.aborted) return;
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
          message: "An explanation for this finding is already in progress.",
          retryable: true,
        });
        return;
      }
      if (!response.ok) throw new Problem(response.status);
      if (!response.headers.get("content-type")?.includes("application/json"))
        throw new Problem(502);
      const result = (await response.json()) as FindingExplanation;
      if (!mounted.current || !c.active() || controller.signal.aborted) return;
      if (!matchesScope(result, scope)) {
        setState({
          kind: "error",
          message:
            "Returned explanation did not match the selected finding and was discarded.",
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

  return (
    <aside
      className="aiAdvisory"
      aria-labelledby="aiAdvisoryHeading"
      data-ai-state={done ? done.status : state.kind}
    >
      <div className="aiAdvisoryHead">
        <h3 id="aiAdvisoryHeading">AI advisory explanation</h3>
        <span className="aiBadge">Advisory only</span>
      </div>
      <p className="aiScope">
        R{revisionNumber} · Finding {scope.findingId}
        {scope.bundleId ? ` · Bundle ${scope.bundleId}` : ""}
      </p>
      <p className="aiMeta">{availability.note}</p>

      <div className="tools aiActions">
        {state.kind === "loading" ? (
          <>
            <button type="button" onClick={cancel}>
              Cancel explanation
            </button>
          </>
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
        <p role="status" className="aiStatus">
          {fallbackMessage(done)}
        </p>
      )}
      {verifiedExplanation && done && (
        <div className="aiBody" aria-live="polite">
          {done.stale && (
            <p className="aiStale" role="status">
              A newer evaluation or bundle exists for this revision. Confirm
              currentness above before acting.
            </p>
          )}
          <p className="aiSummary">{verifiedExplanation.summary}</p>
          <h4>Evidence notes</h4>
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
            {done.provenance.prompt_version ?? "v1"} ·{" "}
            {done.provenance.latency_ms ?? 0} ms · verified against saved facts
          </p>
        </div>
      )}
    </aside>
  );
}
