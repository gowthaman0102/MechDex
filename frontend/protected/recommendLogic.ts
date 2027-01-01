import type {
  AIStatus,
  ComparisonSummaryResponse,
  PathVerificationDelta,
  StaticVerificationDelta,
  WorklistPriorityItem,
} from "./wire";
import type { AdviceScope } from "./findingAdviceLogic";

export function passiveLoadError(err: unknown, fallback: string): string {
  const status =
    err && typeof err === "object" && "status" in err
      ? (err as { status?: unknown }).status
      : undefined;
  if (status === 401 || status === 403) {
    return "Access check unavailable. Refresh workspace if needed.";
  }
  if (err instanceof Error && typeof status === "number" && err.message) {
    return err.message;
  }
  return fallback;
}

export function recommendationScopeKey(scope: AdviceScope): string {
  if (scope.kind === "static") {
    return [
      scope.kind,
      scope.projectId,
      scope.modelId,
      scope.revisionId,
      scope.runId,
      scope.findingId,
      scope.bundleId ?? "",
      "rec",
    ].join("|");
  }
  return [
    scope.kind,
    scope.projectId,
    scope.modelId,
    scope.revisionId,
    scope.runId,
    scope.specId,
    scope.resultId,
    scope.obstacleId ?? "whole",
    scope.bundleId ?? "",
    "rec",
  ].join("|");
}

export function recommendationTargets(scope: AdviceScope): {
  getPath: string;
  getQuery: Record<string, string> | undefined;
  getUrl: string;
  postOp:
    | "POST /api/projects/{project}/revisions/{key}/runs/{run}/findings/{finding}/recommend"
    | "POST /api/projects/{project}/revisions/{key}/path-results/{result}/recommend";
  postParams: Record<string, string>;
  postBody: { bundle_id?: string | null; obstacle_id?: string | null };
} {
  if (scope.kind === "static") {
    const getPath = `/api/projects/${encodeURIComponent(
      scope.projectId
    )}/revisions/${encodeURIComponent(
      scope.revisionId
    )}/runs/${encodeURIComponent(scope.runId)}/findings/${encodeURIComponent(
      scope.findingId
    )}/recommendations`;
    const getQuery = scope.bundleId ? { bundle_id: scope.bundleId } : undefined;
    const qs = getQuery ? `?${new URLSearchParams(getQuery).toString()}` : "";
    return {
      getPath,
      getQuery,
      getUrl: `${getPath}${qs}`,
      postOp:
        "POST /api/projects/{project}/revisions/{key}/runs/{run}/findings/{finding}/recommend",
      postParams: {
        project: scope.projectId,
        key: scope.revisionId,
        run: scope.runId,
        finding: scope.findingId,
      },
      postBody: { bundle_id: scope.bundleId ?? null },
    };
  }
  const getPath = `/api/projects/${encodeURIComponent(
    scope.projectId
  )}/revisions/${encodeURIComponent(
    scope.revisionId
  )}/path-results/${encodeURIComponent(scope.resultId)}/recommendations`;
  const q: Record<string, string> = {};
  if (scope.bundleId) q.bundle_id = scope.bundleId;
  if (scope.obstacleId) q.obstacle_id = scope.obstacleId;
  const getQuery = Object.keys(q).length ? q : undefined;
  const qs = getQuery ? `?${new URLSearchParams(getQuery).toString()}` : "";
  return {
    getPath,
    getQuery,
    getUrl: `${getPath}${qs}`,
    postOp:
      "POST /api/projects/{project}/revisions/{key}/path-results/{result}/recommend",
    postParams: {
      project: scope.projectId,
      key: scope.revisionId,
      result: scope.resultId,
    },
    postBody: {
      bundle_id: scope.bundleId ?? null,
      obstacle_id: scope.obstacleId ?? null,
    },
  };
}

export function worklistScopeKey(
  projectId: string,
  revisionId: string,
  runId: string,
  bundleId?: string | null
): string {
  return `${projectId}|${revisionId}|${runId}|${bundleId ?? ""}`;
}

export function intelligenceScopeKey(
  projectId: string,
  revisionId: string,
  runId: string,
  baseRevisionId: string,
  baseRunId?: string | null,
  bundleId?: string | null,
  baseBundleId?: string | null
): string {
  return [
    projectId,
    revisionId,
    runId,
    baseRevisionId,
    baseRunId ?? "",
    bundleId ?? "",
    baseBundleId ?? "",
  ].join("|");
}

export function intelligenceQuery(opts: {
  baseRunId?: string | null;
  bundleId?: string | null;
  baseBundleId?: string | null;
  mappingVersion?: number | null;
}): Record<string, string> {
  const q: Record<string, string> = {};
  if (opts.baseRunId) q.base_run_id = opts.baseRunId;
  if (opts.bundleId) q.bundle_id = opts.bundleId;
  if (opts.baseBundleId) q.base_bundle_id = opts.baseBundleId;
  if (opts.mappingVersion !== undefined && opts.mappingVersion !== null) {
    q.mapping_version = String(opts.mappingVersion);
  }
  return q;
}

export function priorityMetricLabel(item: WorklistPriorityItem): string {
  if (
    item.metric_family === "overlap_mm3" &&
    item.metric_value !== null &&
    item.metric_value !== undefined
  ) {
    return `${item.metric_value} mm³ clash overlap`;
  }
  if (
    item.metric_family === "deficit_mm" &&
    item.metric_value !== null &&
    item.metric_value !== undefined
  ) {
    return `${item.metric_value} mm shortfall`;
  }
  if (item.metric_family === "review") return "Contact / interface review";
  if (item.metric_family === "missing_evidence")
    return "Incomplete or uncomputed evidence";
  return "Within active criteria";
}

export function g03StatusSummary(
  status: string,
  reasonCode?: string | null,
  aiStatus?: AIStatus | null
): string {
  if (status === "available") return "Verified AI synthesis available.";
  if (status === "disabled" || aiStatus?.status === "disabled") {
    return "Optional AI is disabled (`MECHDEX_AI_ENABLED=false`). Showing deterministic fallback.";
  }
  if (status === "insufficient_evidence") {
    return `AI synthesis skipped cleanly (${
      reasonCode ?? "insufficient_evidence"
    }). Showing deterministic guidance.`;
  }
  if (status === "invalid_output") {
    return `AI draft rejected (${
      reasonCode ?? "verification_failed"
    }). Deterministic guidance retained.`;
  }
  if (status === "timeout") {
    return "AI synthesis timed out. Deterministic guidance retained.";
  }
  if (status === "unavailable") {
    return `AI service unavailable (${
      reasonCode ?? "provider_unreachable"
    }). Deterministic guidance retained.`;
  }
  if (status === "error") {
    return `AI synthesis failed (${
      reasonCode ?? "provider_error"
    }). Deterministic guidance retained.`;
  }
  return "Deterministic engineering guidance.";
}

export function verificationBadgeLabel(status: string): string {
  const map: Record<string, string> = {
    verified_resolution: "Verified resolved",
    resolved_provisional: "Provisional — verify mapping",
    context_changed_pass: "Context changed / stale",
    criteria_changed_pass: "Criteria changed — not physical fix",
    criteria_changed: "Policy / criteria changed",
    route_changed: "Path route changed",
    context_changed: "Classification / context changed",
    improved_but_open: "Improved (still open)",
    persistent_issue: "Persistent blocker",
    worsened_issue: "Worsened / regression",
    new_issue: "New issue",
    new_clear_check: "New clear check",
    still_clear: "Still clear",
    review_required: "Review required",
    incomplete: "Incomplete",
    incomplete_or_unsupported: "Incomplete / unsupported",
    unverified_correspondence: "Unverified correspondence",
    dropped_or_unmatched_before: "Dropped — never verified fixed",
    dropped_check: "Dropped path — never verified fixed",
  };
  return map[status] ?? status;
}

export function assessmentBadgeLabel(
  resp: ComparisonSummaryResponse["summary"] | null | undefined
): string {
  if (!resp) return "";
  const map: Record<string, string> = {
    verified_improvement: "Verified physical improvement",
    regressed_or_blocked: "Regressions / open blockers remain",
    mixed_partial_open: "Mixed progress — open items remain",
    criteria_or_context_only: "Criteria / context changed only",
    unverified_correspondence: "Unverified correspondence",
    no_change_clear: "No change — remains clear",
  };
  return map[resp.overall_assessment] ?? resp.overall_assessment;
}

export function deltaCardMatchesFilter(
  delta: StaticVerificationDelta | PathVerificationDelta,
  filter: "all" | "regressions" | "policy_or_provisional" | "resolved"
): boolean {
  if (filter === "all") return true;
  if (filter === "regressions") {
    return (
      delta.verification_status === "worsened_issue" ||
      delta.verification_status === "new_issue" ||
      delta.verification_status === "persistent_issue" ||
      delta.verification_status === "improved_but_open"
    );
  }
  if (filter === "policy_or_provisional") {
    return (
      delta.verification_status === "criteria_changed" ||
      delta.verification_status === "criteria_changed_pass" ||
      delta.verification_status === "route_changed" ||
      delta.verification_status === "resolved_provisional" ||
      delta.verification_status === "context_changed_pass" ||
      delta.verification_status === "context_changed" ||
      delta.verification_status === "unverified_correspondence" ||
      delta.verification_status === "dropped_or_unmatched_before" ||
      delta.verification_status === "dropped_check"
    );
  }
  return delta.verification_status === "verified_resolution";
}
