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

export function lengthNumber(n: number): string {
  if (!Number.isFinite(n)) return "Unavailable";
  if (n === 0) return "0";
  const abs = Math.abs(n);
  if (abs < 0.001) return String(Number(n.toPrecision(4)));
  const rounded = Number(n.toFixed(3));
  return String(rounded === 0 ? Number(n.toPrecision(4)) : rounded);
}

export function lengthMm(n: unknown): string {
  return typeof n === "number" && Number.isFinite(n)
    ? `${lengthNumber(n)} mm`
    : "Unavailable";
}

export function signedMm(n: unknown): string {
  if (typeof n !== "number" || !Number.isFinite(n)) return "Unavailable";
  if (n === 0) return "0 mm";
  return `${n > 0 ? "+" : "-"}${lengthNumber(Math.abs(n))} mm`;
}

export function intervalMm(
  pair: readonly [number, number] | null | undefined
): string {
  if (
    !pair ||
    pair.length !== 2 ||
    !Number.isFinite(pair[0]) ||
    !Number.isFinite(pair[1])
  ) {
    return "Unavailable";
  }
  const [a, b] = pair;
  const fa = lengthNumber(a);
  const fb = lengthNumber(b);
  if (a !== b && fa === fb) return `${a} – ${b} mm`;
  return `${fa} – ${fb} mm`;
}

export function gapSummaryMm(n: unknown): string {
  if (typeof n !== "number" || !Number.isFinite(n)) return "Unavailable";
  if (n === 0) return "0 mm";
  if (Math.abs(n) < 0.001) return `${Number(n.toPrecision(4))} mm`;
  return `${Number(n.toPrecision(8))} mm`;
}
