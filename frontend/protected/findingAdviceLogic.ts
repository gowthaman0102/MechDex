import type { AIStatus, FindingExplanation, PathExplanation } from "./wire";
import { intervalMm, lengthMm, volume } from "./values.ts";

export type StaticAdviceScope = {
  kind: "static";
  projectId: string;
  modelId: string;
  revisionId: string;
  runId: string;
  findingId: string;
  bundleId?: string;
};

export type PathAdviceScope = {
  kind: "path";
  projectId: string;
  modelId: string;
  revisionId: string;
  runId: string;
  specId: string;
  resultId: string;
  obstacleId?: string;
  bundleId?: string;
};

export type AdviceScope = StaticAdviceScope | PathAdviceScope;
export type AdviceResult = FindingExplanation | PathExplanation;

export function scopeIdentity(scope: AdviceScope): string {
  if (scope.kind === "static") {
    return [
      "static",
      scope.projectId,
      scope.modelId,
      scope.revisionId,
      scope.runId,
      scope.bundleId ?? "",
      scope.findingId,
    ].join("/");
  }
  return [
    "path",
    scope.projectId,
    scope.modelId,
    scope.revisionId,
    scope.runId,
    scope.bundleId ?? "",
    scope.specId,
    scope.resultId,
    scope.obstacleId ?? "whole",
  ].join("/");
}

export function buildExplainRequest(scope: AdviceScope): {
  path: string;
  body: Record<string, string>;
} {
  const body: Record<string, string> = {};
  if (scope.bundleId) body.bundle_id = scope.bundleId;
  if (scope.kind === "static") {
    return {
      path:
        `/api/projects/${encodeURIComponent(scope.projectId)}` +
        `/revisions/${encodeURIComponent(scope.revisionId)}` +
        `/runs/${encodeURIComponent(scope.runId)}` +
        `/findings/${encodeURIComponent(scope.findingId)}/explain`,
      body,
    };
  }
  if (scope.obstacleId) body.obstacle_id = scope.obstacleId;
  return {
    path:
      `/api/projects/${encodeURIComponent(scope.projectId)}` +
      `/revisions/${encodeURIComponent(scope.revisionId)}` +
      `/path-results/${encodeURIComponent(scope.resultId)}/explain`,
    body,
  };
}

export function matchesScope(res: AdviceResult, scope: AdviceScope): boolean {
  if (
    res.advisory_only !== true ||
    res.project_id !== scope.projectId ||
    res.model_id !== scope.modelId ||
    res.revision_id !== scope.revisionId ||
    res.run_id !== scope.runId ||
    (res.bundle_id ?? undefined) !== (scope.bundleId || undefined)
  ) {
    return false;
  }
  if (scope.kind === "static") {
    return "finding_id" in res && res.finding_id === scope.findingId;
  }
  return (
    "result_id" in res &&
    res.result_id === scope.resultId &&
    res.spec_id === scope.specId &&
    (res.obstacle_id ?? undefined) === (scope.obstacleId || undefined)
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

export function fallbackMessage(res: AdviceResult): string {
  switch (res.status) {
    case "disabled":
      return "AI advisory is disabled. Use the deterministic evidence below.";
    case "invalid_output":
      return "Advisory output did not pass semantic and numeric verification and was discarded. Deterministic facts remain visible below.";
    case "timeout":
      return "AI advisory timed out before finishing. Deterministic facts remain available below.";
    case "insufficient_evidence":
      switch (res.reason_code) {
        case "failed_to_compute_retryable":
          return "AI inference was skipped because this path check did not finish computing and can be retried.";
        case "unsupported_path_spec":
          return "AI inference was skipped because this path uses an unsupported trajectory, orientation, or solid form.";
        case "missing_target_binding":
        case "missing_path_start":
        case "missing_path_envelope":
          return "AI inference was skipped because required target bindings or path inputs are missing.";
        default:
          return "AI inference was skipped due to insufficient deterministic evidence.";
      }
    case "unavailable":
      return res.reason_code === "ai_busy"
        ? "AI advisory is busy with another request. Wait a moment and retry."
        : res.reason_code === "model_missing"
        ? "Configured local AI model is missing. Deterministic facts remain available below."
        : "AI advisory is unavailable right now. Deterministic facts remain available below.";
    case "error":
      return "AI advisory encountered an error. Deterministic facts remain available below.";
    default:
      return "AI advisory is unavailable.";
  }
}

export function deterministicSummaryLines(res: AdviceResult): string[] {
  const d = res.deterministic;
  if (!("whole_path_outcome" in d)) {
    const lines = [
      `Outcome: ${d.outcome} (${d.status}, ${d.geometric}, ${d.severity} severity)`,
      `Measured gap: ${lengthMm(d.gap_mm)}` +
        (d.required_minimum_mm != null
          ? ` · Required minimum: ${lengthMm(d.required_minimum_mm)}`
          : " · No active minimum rule"),
    ];
    if (d.deficit_mm != null) {
      lines.push(
        `Deficit: ${lengthMm(d.deficit_mm)}` +
          (d.spare_mm != null ? ` · Spare: ${lengthMm(d.spare_mm)}` : "")
      );
    }
    lines.push(`Common overlap: ${volume(d.overlap_mm3)} · Basis: ${d.basis}`);
    return lines;
  }

  const lines = [
    `Whole path (${d.kind}, ${
      d.envelope_mode === "moving_occurrence"
        ? "moving linear stroke"
        : "stationary envelope"
    }): ${d.whole_path_outcome}` +
      (d.whole_path_reason ? ` (${d.whole_path_reason})` : ""),
  ];
  if (d.subject_scope === "obstacle" && d.selected_outcome) {
    lines.push(
      `Selected ${d.selected_role ?? "obstacle"}: ${d.selected_outcome} (${
        d.selected_geometric ?? "unknown"
      }) · Minimum gap: ${lengthMm(d.minimum_gap_mm)}`
    );
    if (d.required_minimum_mm != null) {
      lines.push(
        `Rule minimum: ${lengthMm(d.required_minimum_mm)} · Deficit: ${lengthMm(
          d.deficit_mm
        )}` + (d.spare_mm != null ? ` · Spare: ${lengthMm(d.spare_mm)}` : "")
      );
    }
    if (d.swept_overlap_mm3 != null) {
      lines.push(`Overlap volume: ${volume(d.swept_overlap_mm3)}`);
    }
    if (d.contact_interval_mm) {
      lines.push(`Contact bounds: ${intervalMm(d.contact_interval_mm)}`);
    } else if (d.first_contact_mm != null) {
      lines.push(
        `First contact: ${lengthMm(
          d.first_contact_mm
        )} (interval bounds unavailable)`
      );
    }
  } else {
    lines.push(
      `Obstacles evaluated: ${d.obstacle_count} (${d.blocked_count} blocked, ${d.review_count} review, ${d.incomplete_count} incomplete, ${d.clear_count} clear)`
    );
  }
  return lines;
}
