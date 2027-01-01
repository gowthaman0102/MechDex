import type {
  DrawingCheckReport,
  ModelBom,
  StructuralComparisonReport,
  StructuralEvidenceRecord,
} from "./wire";

export const MAX_DRAWING_UPLOAD_BYTES = 2_000_000;

export function validateDrawingFileMeta(file: {
  name: string;
  size: number;
}): string | null {
  const clean = (file.name || "").trim();
  if (!clean) return "Select a drawing file to check.";
  if (file.size <= 0) return "Drawing file is empty.";
  if (file.size > MAX_DRAWING_UPLOAD_BYTES)
    return "Drawing file exceeds the 2 MB bounded checker limit.";
  return null;
}

export function drawingOverallLabel(
  status: DrawingCheckReport["overall_status"]
): string {
  return (
    {
      verified_match: "Verified against model",
      mismatch: "Discrepancy detected",
      incomplete: "Missing or unreadable fields",
      unsupported: "Unsupported format or policy restriction",
    }[status] ?? "Unknown"
  );
}

export function bomMassDisplay(
  massKg: number | null | undefined,
  massStatus: string
): string {
  if (massStatus !== "computed" || massKg == null || !Number.isFinite(massKg))
    return "Unknown (density missing)";
  return Number(massKg.toPrecision(8)) + " kg";
}

export function bomCostDisplay(
  totalCost: number | null | undefined,
  currency: string | null | undefined,
  costStatus: string
): string {
  if (
    costStatus !== "computed" ||
    totalCost == null ||
    !Number.isFinite(totalCost) ||
    !currency
  )
    return "Unknown (rate missing)";
  return `${currency} ${totalCost.toFixed(2)}`;
}

export function bomReconciles(bom: ModelBom): boolean {
  const sum = [...bom.groups, ...bom.unresolved_items].reduce(
    (acc, item) => acc + item.quantity,
    0
  );
  return (
    sum === bom.total_included_occurrences &&
    sum === bom.reconciled_quantity_sum
  );
}

export function comparisonStatusLabel(
  status: StructuralComparisonReport["comparison_status"]
): string {
  return (
    {
      comparable_review_required:
        "Comparable evidence · Engineering review required",
      simulation_evidence_required:
        "Simulation evidence required · Not safety verified",
      incompatible_evidence:
        "Incompatible simulation evidence · Comparison withheld",
    }[status] ?? "Unknown"
  );
}

export function distinctAlternativePairs(
  records: StructuralEvidenceRecord[],
  baselineId: string,
  candidateId: string
): boolean {
  if (!baselineId || !candidateId || baselineId === candidateId) return false;
  return (
    records.some((r) => r.id === baselineId) &&
    records.some((r) => r.id === candidateId)
  );
}
