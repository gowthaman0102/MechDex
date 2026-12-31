import type { AIStatus, FindingExplanation } from "./wire";

export type AdviceScope = {
  projectId: string;
  modelId: string;
  revisionId: string;
  runId: string;
  findingId: string;
  bundleId?: string;
};

export function matchesScope(res: FindingExplanation, scope: AdviceScope) {
  return (
    res.advisory_only === true &&
    res.finding_id === scope.findingId &&
    res.project_id === scope.projectId &&
    res.model_id === scope.modelId &&
    res.revision_id === scope.revisionId &&
    res.run_id === scope.runId &&
    (res.bundle_id ?? undefined) === (scope.bundleId || undefined)
  );
}

export function describeStatus(status: AIStatus | null) {
  if (!status) {
    return {
      canRequest: false,
      state: "checking" as const,
      note: "Checking AI advisory availability…",
    };
  }
  if (status.status === "ready" && status.enabled) {
    return {
      canRequest: true,
      state: "ready" as const,
      note: `Ready · ${status.model ?? "local model"} (advisory only)`,
    };
  }
  if (status.status === "disabled") {
    return {
      canRequest: false,
      state: "disabled" as const,
      note: "AI advisory is disabled. Deterministic results remain authoritative.",
    };
  }
  if (status.status === "invalid_config") {
    return {
      canRequest: false,
      state: "unavailable" as const,
      note: "AI advisory configuration is invalid. Deterministic results remain available.",
    };
  }
  return {
    canRequest: false,
    state: "unavailable" as const,
    note:
      status.reason_code === "model_missing"
        ? "Configured local AI model is not installed. Deterministic results remain available."
        : "AI advisory service is currently unavailable. Deterministic results remain available.",
  };
}

export function fallbackMessage(res: FindingExplanation) {
  switch (res.status) {
    case "disabled":
      return "AI advisory is disabled. Use the deterministic finding details above.";
    case "invalid_output":
      return "Advisory output did not pass evidence verification and was discarded. Use the deterministic result above.";
    case "timeout":
      return "AI advisory timed out before finishing. Deterministic results remain available.";
    case "unavailable":
      return res.reason_code === "ai_busy"
        ? "AI advisory is busy with another request. Wait a moment and retry."
        : res.reason_code === "model_missing"
        ? "Configured local AI model is missing. Deterministic results remain available."
        : "AI advisory is unavailable right now. Deterministic results remain available.";
    case "error":
      return "AI advisory encountered an error. Deterministic results remain available.";
    default:
      return "AI advisory is unavailable.";
  }
}
