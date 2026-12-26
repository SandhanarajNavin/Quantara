"use client";

import { useEffect, useState } from "react";

export const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export async function get<T>(path: string): Promise<T> {
  const r = await fetch(`${API}${path}`, { cache: "no-store" });
  if (!r.ok) throw new Error(`${r.status} on ${path}`);
  return (await r.json()) as T;
}

export type Journal = { name: string; description: string; available: boolean };
export type Summary = {
  name: string; kind: string; start_cash: number; equity: number | null; cash: number | null;
  as_of: string | null; total_return: number | null; max_drawdown: number; total_costs: number;
  counts: Record<string, number>; meta: Record<string, string>;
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
export type Limits = Record<string, string | number | boolean | null | Record<string, unknown>>;
export type StudyRow = {
  label: string; total_return: number; cagr: number; sharpe: number; max_drawdown: number;
  trades: number; costs_pct_capital: number; rejected_orders: number;
};

export type Query<T> = { data: T | null; error: string | null; loading: boolean };

export function useData<T>(path: string | null): Query<T> {
  const [state, setState] = useState<Query<T>>({ data: null, error: null, loading: path !== null });
  useEffect(() => {
    if (!path) return;
    let live = true;
    setState({ data: null, error: null, loading: true });
    get<T>(path)
      .then((d) => live && setState({ data: d, error: null, loading: false }))
      .catch((e: Error) => live && setState({ data: null, error: e.message, loading: false }));
    return () => { live = false; };
  }, [path]);
  return state;
}
