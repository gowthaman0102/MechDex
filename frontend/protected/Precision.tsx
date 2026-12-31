import { volume } from "./values";
export function Precision({
  value,
  label,
  expanded = false,
}: {
  value: number;
  label: string;
  expanded?: boolean;
}) {
  if (!volume(value).startsWith("≈")) return null;
  return (
    <details className="precision" open={expanded}>
      <summary>Exact {label}</summary>
      <span>{value} mm³</span>
    </details>
  );
}
