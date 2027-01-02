import type {
  AIStatus,
  ActionOption,
  ComparisonSummaryResponse,
  PathVerificationDelta,
  StaticVerificationDelta,
  WorklistPriorityItem,
} from "./wire";
import type { AdviceScope } from "./findingAdviceLogic";
import { checkKindLabel } from "./designScope.ts";
import { lengthMm, lengthNumber, volume } from "./values.ts";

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
    return `${volume(item.metric_value)} clash overlap`;
  }
  if (
    item.metric_family === "deficit_mm" &&
    item.metric_value !== null &&
    item.metric_value !== undefined
  ) {
    return `${lengthMm(item.metric_value)} shortfall`;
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

const VERIFICATION_STATUS_LABELS: Record<string, string> = {
  verified_resolution: "Verified resolution",
  resolved_provisional: "Provisional — verify mapping",
  context_changed_pass: "Context changed / stale",
  criteria_changed_pass: "Criteria changed — not physical fix",
  criteria_changed: "Validation criteria changed",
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

const ACTION_DISPLAY_LABELS: Record<string, string> = {
  act_inspect_stroke_interval: "Inspect the installation path",
  act_investigate_clearance_layout: "Investigate clearance and layout",
  act_resolve_overlap_fit: "Resolve solid interference fit",
  act_resolve_stationary_envelope_fit: "Resolve stationary envelope fit",
  act_review_policy_vs_design: "Review validation criteria against design",
  act_review_contact_permission: "Review contact permission rule",
  act_preserve_clear_check: "Maintain verified clearance",
  act_verify_mount_interface: "Verify mount interface allowance",
  act_supply_missing_rule: "Define missing clearance rule",
  act_resolve_mapping_and_revalidate: "Confirm target binding and revalidate",
  act_use_linear_envelope_or_defer: "Verify linear envelope or alternate path",
  act_retry_computation: "Retry CAD calculation",
  act_revalidate_current_scope: "Revalidate current scope",
  act_recheck_shared_neighbors: "Recheck shared neighboring components",
};

const ACTION_CATEGORY_LABELS: Record<string, string> = {
  geometry_layout: "Geometry & layout",
  policy_review: "Validation criteria",
  interface_disposition: "Interface rule",
  neighbor_recheck: "Neighbor impact",
  motion_envelope: "Motion envelope",
  evidence_recovery: "Evidence recovery",
  retain_baseline: "Retain baseline",
};

const FOCUS_BAND_LABELS: Record<string, string> = {
  urgent_blockers: "Critical issues requiring attention",
  mixed_blockers_and_review: "Critical blockers and review items",
  review_only: "Contact and interface review items",
  missing_evidence_only: "Incomplete or unsupported checks",
  all_clear: "All evaluated checks clear",
};

const SCOPE_MODE_LABELS: Record<string, string> = {
  bundle: "Bundle scope",
  static_only: "Static-only scope",
  single_check: "Single-check scope",
};

const LINEAGE_LABELS: Record<string, string> = {
  same_revision: "Same revision",
  direct_parent: "Direct parent",
  earlier_revision: "Earlier revision",
};

const CORRESPONDENCE_LABELS: Record<string, string> = {
  confirmed: "Confirmed",
  verified_or_confirmed: "Confirmed",
  provisional: "Provisional",
  unverified: "Unverified",
  unmatched: "Unmatched",
};

const BINDING_STATUS_LABELS: Record<string, string> = {
  direct: "Direct target binding",
  confirmed: "Confirmed target binding",
  confirmed_occurrence: "Confirmed occurrence binding",
  inherited: "Inherited binding",
  unbound: "Unbound target",
  dropped: "Dropped check",
};

export function actionDisplayLabel(
  actionId: string,
  actions?: readonly Pick<ActionOption, "action_id" | "title">[]
): string {
  if (ACTION_DISPLAY_LABELS[actionId]) return ACTION_DISPLAY_LABELS[actionId];
  const matched = actions?.find((a) => a.action_id === actionId)?.title;
  if (matched) return matched;
  return actionId.replace(/^act_/, "").replace(/_/g, " ");
}

export function actionCategoryLabel(category: string): string {
  return ACTION_CATEGORY_LABELS[category] ?? category.replace(/_/g, " ");
}

export function focusBandLabel(focusBand: string): string {
  return FOCUS_BAND_LABELS[focusBand] ?? focusBand.replace(/_/g, " ");
}

export function scopeModeLabel(mode: string): string {
  return SCOPE_MODE_LABELS[mode] ?? mode.replace(/_/g, " ");
}

export function lineageLabel(lineage: string): string {
  return LINEAGE_LABELS[lineage] ?? lineage.replace(/_/g, " ");
}

export function correspondenceLabel(status: string): string {
  return CORRESPONDENCE_LABELS[status] ?? status.replace(/_/g, " ");
}

export function bindingStatusLabel(status: string): string {
  return BINDING_STATUS_LABELS[status] ?? status.replace(/_/g, " ");
}

export function pathRouteChangeLabel(
  kind: string | undefined,
  changed: boolean | null | undefined
): string {
  const prefix =
    kind === "installation"
      ? "Installation path"
      : kind === "removal"
      ? "Removal path"
      : kind === "maintenance"
      ? "Maintenance envelope"
      : kind === "tool"
      ? "Tool envelope"
      : "Path route";
  if (changed == null) return `${prefix} availability unknown`;
  return changed ? `${prefix} changed` : `${prefix} unchanged`;
}

export function criteriaChangeLabel(
  changed: boolean | null | undefined
): string {
  if (changed == null) return "Validation criteria availability unknown";
  return changed
    ? "Validation criteria changed"
    : "Validation criteria unchanged";
}

export function formatAdviceDisplayText(
  text: string,
  actions?: readonly Pick<ActionOption, "action_id" | "title">[]
): string {
  if (!text) return text;
  let out = text.replace(/\bact_[a-z0-9_]+\b/g, (id) =>
    actionDisplayLabel(id, actions)
  );
  for (const [token, label] of Object.entries(FOCUS_BAND_LABELS)) {
    out = out.replace(new RegExp(`\\b${token}\\b`, "g"), label);
  }
  return out;
}

export function formatIntelligenceDisplayText(
  text: string,
  contextKind?: string
): string {
  if (!text) return text;
  const detectedKind =
    contextKind ??
    text
      .match(/\b(installation|removal|maintenance|tool)\s+path\b/i)?.[1]
      ?.toLowerCase();

  let out = text.replace(
    /^\s*(installation|removal|maintenance|tool)\s+path\b/i,
    (_, kind: string) => `${checkKindLabel(kind.toLowerCase())} path`
  );

  out = out.replace(/\(([a-z0-9_]+)\)/g, (full, key: string) =>
    VERIFICATION_STATUS_LABELS[key]
      ? `(${VERIFICATION_STATUS_LABELS[key]})`
      : full
  );

  out = out.replace(
    /\broute changed\s*=\s*(true|false)\b/gi,
    (_, flag: string) =>
      pathRouteChangeLabel(detectedKind, flag.toLowerCase() === "true")
  );
  out = out.replace(
    /\bcriteria changed\s*=\s*(true|false)\b/gi,
    (_, flag: string) => criteriaChangeLabel(flag.toLowerCase() === "true")
  );
  out = out.replace(/(?<![.\deE-])(-?\d+\.\d{4,})(?![eE.\d])/g, (raw) => {
    const n = Number(raw);
    return Number.isFinite(n) && Math.abs(n) >= 0.001 ? lengthNumber(n) : raw;
  });

  return formatAdviceDisplayText(out);
}

export function verificationBadgeLabel(status: string): string {
  return VERIFICATION_STATUS_LABELS[status] ?? status;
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
