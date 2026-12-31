import type { Policy, Event, RevisionHeader } from "./wire";
export function latestEvent(events: Event[], id: string, target?: string) {
  return events
    .filter(
      (e) =>
        e.occurrence_id === id && (e.target_revision ?? "") === (target ?? "")
    )
    .sort((a, b) => b.seq - a.seq)[0];
}
export function heads(rules: Policy[]) {
  return rules.filter(
    (r) => !rules.some((v) => v.rule_id === r.rule_id && v.version > r.version)
  );
}
export function sameSelector(r: Policy, scope: string, ids: string[]) {
  return (
    r.scope === scope &&
    [...r.selectors].sort().join() === [...ids].sort().join()
  );
}
export function uploadError(file: { name: string; size: number }) {
  if (
    !/\.(step|stp)$/i.test(file.name) ||
    file.name.length > 255 ||
    /[\x00-\x1f]/.test(file.name)
  )
    return "Select a valid STEP or STP file.";
  if (!file.size || file.size > 5000000)
    return "File must contain 1 to 5,000,000 bytes.";
  return "";
}
export function possibleReceipt(
  rows: RevisionHeader[],
  model: string,
  parent: string,
  digest: string
) {
  return rows.find(
    (r) =>
      r.model_id === model &&
      (r.parent_id ?? "") === parent &&
      r.digest === digest
  );
}

export function dragState(
  files: ArrayLike<Pick<File, "name" | "size">>,
  count: number
) {
  if (count > 1 || files.length > 1) return "invalid";
  if (!files.length) return "unknown";
  return uploadError(files[0]) ? "invalid" : "valid";
}
