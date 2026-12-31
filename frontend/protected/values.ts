export function rate(value: number | null, n: number) {
  if (!n || value == null) return "Unavailable";
  const rounded = Number(value.toFixed(1));
  return (
    (rounded !== value && (rounded === 0 || rounded === 100)
      ? value
      : rounded) + "%"
  );
}
export function utc(source: string) {
  return new Date(source).toISOString().replace("T", " ").replace("Z", " UTC");
}

export function volume(n: number) {
  const exact = n + " mm³";
  if (Math.abs(n) < 1 || String(n).length <= 12) return exact;
  const display = n.toLocaleString("en-US", { maximumSignificantDigits: 8 });
  return "≈ " + display + " mm³";
}
