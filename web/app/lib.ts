export const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export async function get<T>(path: string): Promise<T> {
  const r = await fetch(`${API}${path}`, { cache: "no-store" });
  if (!r.ok) throw new Error(`${path}: ${r.status}`);
  return (await r.json()) as T;
}

export type Journal = { name: string; description: string; available: boolean };
export type Summary = {
  name: string; kind: string; start_cash: number; equity: number | null; cash: number | null;
  as_of: string | null; total_return: number | null; max_drawdown: number;
  total_costs: number; counts: Record<string, number>; meta: Record<string, string>;
};
export type EquityRow = { ts: string; cash: number; positions_value: number; equity: number };
export type Position = {
  symbol: string; qty: number; avg_cost: number; last_fill_price: number; unrealised_pct: number | null;
};
export type Order = {
  id: number; ts: string; symbol: string; side: string; qty: number; ref_price: number;
  status: string; reason: string; source: string;
};
export type EventRow = { id: number; ts: string; kind: string; detail: unknown };
export type Risk = {
  halted: boolean; rejected_orders: number; recent_risk_events: EventRow[]; last_run_date: string | null;
};
export type StudyRow = {
  label: string; total_return: number; cagr: number; sharpe: number; max_drawdown: number;
  trades: number; costs_pct_capital: number; rejected_orders: number;
};

export const inr = (x: number | null | undefined) =>
  x == null ? "-" : "Rs " + x.toLocaleString("en-IN", { maximumFractionDigits: 0 });
export const pct = (x: number | null | undefined, d = 1) =>
  x == null ? "-" : (x * 100).toFixed(d) + "%";
export const sign = (x: number | null | undefined) => (x == null ? "" : x >= 0 ? "pos" : "neg");
