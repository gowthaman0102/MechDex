import type { Audit, Designation, Bundle, Status, Submission } from "./wire";
import { lengthMm, signedMm } from "./values.ts";
export type Choice = {
  id: string;
  key: string;
  run: string;
  number: number;
  seq: number;
  bundle: string;
  time: string;
  configuration: string | null;
};
export const earlier = (a: Choice, b: Choice) =>
  !!a.bundle === !!b.bundle &&
  (a.number < b.number || (a.key === b.key && a.seq < b.seq));
export const signed = signedMm;
export function current(b: Bundle, status: Status | null) {
  return !!(status?.head && !status.stale && status.latest === b.id);
}
export function approvable(b: Bundle, status: Status | null) {
  return (
    current(b, status) &&
    !b.retryable &&
    b.snapshot.checks.length > 0 &&
    b.snapshot.checks.every((x) => x.state === "passed")
  );
}
export function designated(
  model: string,
  uid: string,
  scope: Designation[],
  events: Audit[]
) {
  const last = scope.find((x) => x.model_id === model && x.reviewer === uid);
  const member = [...events]
    .reverse()
    .find(
      (e) =>
        e.subject === uid && ["member.set", "member.remove"].includes(e.action)
    );
  return last?.active &&
    member?.action === "member.set" &&
    member.role === "reviewer" &&
    last.membership_event === member.id
    ? last
    : undefined;
}
export function validReason(s: string) {
  return !!s.trim() && Array.from(s.trim()).length <= 500;
}
export const labels: Record<Submission["decision"], string> = {
  request_changes: "Request changes",
  reject: "Reject",
  approve: "Approve",
};
export function headersOK(
  h: Headers,
  mime: string,
  name: string,
  inline: boolean
) {
  const disposition = h.get("content-disposition");
  return (
    h.get("content-type")?.split(";")[0].trim().toLowerCase() === mime &&
    h
      .get("cache-control")
      ?.split(",")
      .some((v) => v.trim() === "no-store") &&
    ((inline && !disposition) ||
      disposition === 'attachment; filename="' + name + '"') &&
    (mime !== "text/html" ||
      (h.get("cache-control")?.includes("private") &&
        h.get("x-content-type-options") === "nosniff" &&
        h.get("content-security-policy")?.includes("sandbox")))
  );
}

export function comparisonMargin(
  gap: number | null | undefined,
  minimum: number | null | undefined,
  deficit: number | null | undefined
) {
  if (minimum == null || !Number.isFinite(minimum)) return null;
  if (deficit != null && Number.isFinite(deficit) && deficit > 0)
    return { kind: "negative", text: deficit + " mm short" };
  if (gap != null && Number.isFinite(gap) && gap > minimum)
    return { kind: "positive", text: gap - minimum + " mm spare" };
  return null;
}

export function comparisonMarginDisplay(
  gap: number | null | undefined,
  minimum: number | null | undefined,
  deficit: number | null | undefined
) {
  const raw = comparisonMargin(gap, minimum, deficit);
  if (!raw) return null;
  const amount =
    raw.kind === "negative"
      ? deficit
      : gap != null && minimum != null
      ? gap - minimum
      : null;
  if (amount == null || !Number.isFinite(amount)) return raw;
  return {
    kind: raw.kind,
    text: `${lengthMm(amount)} ${raw.kind === "negative" ? "short" : "spare"}`,
  };
}
