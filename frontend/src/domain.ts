export type Point = [number, number, number];
export type Part = {
  id?: string;
  v: Point[];
  f: Point[];
  size: Point;
  volume: number;
  source_unit: string;
};
export type Pair = {
  id?: string;
  a: number;
  b: number;
  status: "clear" | "clash" | "clearance" | "contact";
  gap: number;
  deficit: number;
  overlap: number;
  points: Point[];
  severity: string;
};
export type Header = {
  id: string;
  model_id: string;
  parent_id: string | null;
  number: number;
  project: string;
  model: string;
  created: string;
  filename: string;
  rule_version: number;
  minimum: number;
};
export type Result = Partial<Header> & {
  minimum: number;
  parts: Part[];
  pairs: Pair[];
  elapsed_ms: number;
  digest: string;
  engine: string;
  run_id?: string;
};
export type Catalog = { items: Header[]; persistent: boolean };
export type Comparison = {
  baseline: string;
  target: string;
  previous_minimum: number;
  unmatched_before: string[];
  rows: {
    after: string;
    change: string;
    previous_gap?: number;
    delta?: number;
    previous_status?: Pair["status"];
  }[];
};
export const fmt = (n: number) => String(Number(n.toPrecision(7)));
export const rev = (n: number) => "R" + String(n).padStart(2, "0");
export const labels = {
  clash: "Hard clash",
  clearance: "Below minimum",
  clear: "Meets minimum",
  contact: "Contact",
};
export async function api<T>(url: string, body?: FormData): Promise<T> {
  const r = await fetch(url, body ? { method: "POST", body } : undefined);
  if (!r.ok) {
    const e = await r.json().catch(() => ({}));
    throw Error(
      typeof e.detail === "string"
        ? e.detail
        : "Check the file, names and minimum gap.",
    );
  }
  return r.json();
}
