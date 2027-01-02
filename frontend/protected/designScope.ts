import type { Status, RevisionHeader, Finding, Header, Totals } from "./wire";
export function exactEvaluation(status: Status, row: RevisionHeader) {
  const selected = status.history.filter((h) => h.id === status.latest);
  if (selected.length !== 1) return;
  const h = selected[0];
  if (
    h.revision_id === row.id &&
    h.project_id === row.project_id &&
    h.model_id === row.model_id
  )
    return h;
}

export function findingTitle(x: Finding) {
  if (x.status === "clash") return "Parts overlap";
  if (x.status === "contact") return "Parts touch";
  if (x.status === "incomplete" || x.evaluation?.outcome === "incomplete")
    return "Incomplete check";
  if (x.status === "clearance") return "Gap below requirement";
  if (x.status !== "clear") return "Result unavailable";
  if (x.evaluation && x.evaluation.outcome !== "pass")
    return x.evaluation.outcome === "review"
      ? "Review needed"
      : "Result unavailable";
  return "Clear";
}
export function cursor(start: number, length: number, elapsed: number) {
  return Math.min(length, start + (length * Math.max(0, elapsed)) / 5000);
}

export function countLabel(n: number, unit: string) {
  return n + " " + unit + (n === 1 ? "" : "s");
}

export type ReviewStatusBadge = {
  tone: "clear" | "warn" | "blocked";
  label: string;
};

export function reviewStatusLabel(
  checks: readonly { state: string }[],
  notRequestedCount: number
): ReviewStatusBadge {
  if (!checks.length) {
    return { tone: "warn", label: "! No checks requested" };
  }
  if (checks.some((x) => x.state === "failed")) {
    return { tone: "blocked", label: "× Failed checks" };
  }
  const passed = checks.filter((x) => x.state === "passed").length;
  const binary = passed + checks.filter((x) => x.state === "failed").length;
  if (binary === checks.length && passed === binary) {
    return {
      tone: "clear",
      label:
        notRequestedCount > 0
          ? "✓ Requested checks passed · unrequested remain"
          : "✓ Requested checks passed · review separate",
    };
  }
  return { tone: "warn", label: "! Review required" };
}

export function reviewSummaryText(
  checks: readonly { state: string }[],
  staticPairs: number,
  obstacleRows: number,
  notRequestedCount: number
): string {
  const passed = checks.filter((x) => x.state === "passed").length;
  const binary = passed + checks.filter((x) => x.state === "failed").length;
  const passText = binary
    ? passed + " of " + binary + " passed"
    : "No pass or fail results yet";
  const scopeText =
    binary === checks.length && binary > 0
      ? notRequestedCount > 0
        ? "all requested checks ran · unrequested checks remain"
        : "all requested checks ran · review separate"
      : "incomplete or review required";
  return [
    countLabel(checks.length, "check"),
    countLabel(staticPairs, "static pair"),
    countLabel(obstacleRows, "obstacle row"),
    passText,
    scopeText,
  ].join(" · ");
}

export function scopeNote(t: Totals) {
  const { states: s } = t;
  if (!t.checks) return "No checks recorded for this scope.";
  return (
    [
      s.incomplete && "Some checks are incomplete.",
      s.unsupported && "Some checks are unsupported.",
      s.failed_to_compute && "Some checks could not be calculated.",
      s.review && "Contact needs review.",
      t.unrequested && "Some checks were not requested.",
    ]
      .filter(Boolean)
      .join(" ") || (t.complete ? "Complete scope." : "Scope is limited.")
  );
}

export function resultAge(status: Status | null, selected?: Header) {
  const unknown = "Result status unavailable";
  if (
    !selected ||
    !status ||
    !status.latest ||
    typeof status.head !== "boolean" ||
    typeof status.stale !== "boolean"
  )
    return unknown;
  const match = (id: string) => status.history.filter((h) => h.id === id);
  const rows = match(selected.id);
  const latest = match(status.latest);
  const bound = (h: Header) =>
    h.project_id === selected.project_id &&
    h.model_id === selected.model_id &&
    h.revision_id === selected.revision_id;
  if (
    rows.length !== 1 ||
    latest.length !== 1 ||
    !bound(rows[0]) ||
    !bound(latest[0]) ||
    rows[0].run_id !== selected.run_id ||
    rows[0].configuration !== selected.configuration
  )
    return unknown;
  const current = selected.id === status.latest;
  return [
    current ? "Latest results" : "Earlier results",
    !status.head && "Older design",
    (current
      ? status.stale
      : selected.configuration !== status.configuration) &&
      "Results need rechecking",
  ]
    .filter(Boolean)
    .join(" · ");
}

export function pairVerdict(f: Finding) {
  const title = findingTitle(f);
  const min = f.evaluation?.rule?.minimum_mm;
  if (
    title === "Gap below requirement" &&
    f.evaluation?.outcome === "fail" &&
    f.deficit != null &&
    Number.isFinite(f.deficit) &&
    f.deficit > 0 &&
    min != null &&
    f.gap < min
  )
    return "The gap is " + f.deficit + " mm too small";
  if (title !== "Clear") return title;
  if (!f.evaluation || min == null || !Number.isFinite(f.gap) || f.gap < min)
    return "Result unavailable";
  return f.gap === min
    ? "This pair meets the minimum"
    : "This pair has " + Number((f.gap - min).toPrecision(12)) + " mm to spare";
}

export function previewDistance(n: number) {
  const rounded = Number(n.toPrecision(8));
  return (rounded === n ? "" : "≈ ") + rounded + " mm";
}
