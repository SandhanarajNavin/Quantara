"use client";

import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import type { EquityRow } from "@/lib/api";
import { day, inr, plainPct } from "@/lib/format";

const AXIS = { fontSize: 11, fill: "#64748b" } as const;

export function EquityChart({ rows, height = 280 }: { rows: EquityRow[]; height?: number }) {
  if (rows.length < 2) return <p className="text-xs text-ink-2">Not enough equity points yet.</p>;
  const data = rows.map((r) => ({ d: day(r.ts), equity: r.equity }));
  return (
    <div role="img" aria-label={`Equity from ${data[0].d} to ${data[data.length - 1].d}`}>
      <ResponsiveContainer width="100%" height={height}>
        <AreaChart data={data} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
          <defs>
            <linearGradient id="eq" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#ffd600" stopOpacity={0.35} />
              <stop offset="100%" stopColor="#ffd600" stopOpacity={0} />
            </linearGradient>
          </defs>
          <CartesianGrid stroke="#f1f5f9" vertical={false} />
          <XAxis dataKey="d" tick={AXIS} tickLine={false} axisLine={false} minTickGap={48} />
          <YAxis tick={AXIS} tickLine={false} axisLine={false} width={52} domain={["auto", "auto"]}
            tickFormatter={(v: number) => `${(v / 1e5).toFixed(1)}L`} />
          <Tooltip formatter={(v) => inr(Number(v))} labelStyle={{ fontSize: 12 }} contentStyle={{ borderRadius: 12, fontSize: 12 }} />
          <Area type="monotone" dataKey="equity" name="Equity" stroke="#141416" strokeWidth={1.8}
            fill="url(#eq)" isAnimationActive />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}

export function DrawdownChart({ rows, height = 140 }: { rows: EquityRow[]; height?: number }) {
  let peak = 0;
  const data = rows.map((r) => {
    peak = Math.max(peak, r.equity);
    return { d: day(r.ts), dd: peak ? r.equity / peak - 1 : 0 };
  });
  if (data.length < 2) return null;
  return (
    <div role="img" aria-label="Drawdown from peak equity">
      <ResponsiveContainer width="100%" height={height}>
        <AreaChart data={data} margin={{ top: 4, right: 8, left: 0, bottom: 0 }}>
          <CartesianGrid stroke="#f1f5f9" vertical={false} />
          <XAxis dataKey="d" tick={AXIS} tickLine={false} axisLine={false} minTickGap={48} />
          <YAxis tick={AXIS} tickLine={false} axisLine={false} width={52}
            tickFormatter={(v: number) => plainPct(v, 0)} />
          <Tooltip formatter={(v) => plainPct(Number(v), 1)} contentStyle={{ borderRadius: 12, fontSize: 12 }} />
          <Area type="monotone" dataKey="dd" name="Drawdown" stroke="#dc2626" strokeWidth={1.4}
            fill="#fee2e2" fillOpacity={0.7} />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}

export function HBars({ data, format, height }: {
  data: { name: string; value: number }[]; format: (v: number) => string; height?: number;
}) {
  const h = height ?? Math.max(120, data.length * 30 + 20);
  return (
    <ResponsiveContainer width="100%" height={h}>
      <BarChart data={data} layout="vertical" margin={{ top: 0, right: 16, left: 0, bottom: 0 }}>
        <CartesianGrid stroke="#f1f5f9" horizontal={false} />
        <XAxis type="number" tick={AXIS} tickLine={false} axisLine={false} tickFormatter={format} />
        <YAxis type="category" dataKey="name" tick={AXIS} tickLine={false} axisLine={false} width={112} />
        <Tooltip formatter={(v) => format(Number(v))} contentStyle={{ borderRadius: 12, fontSize: 12 }} />
        <Bar dataKey="value" radius={[0, 6, 6, 0]} isAnimationActive>
          {data.map((d) => <Cell key={d.name} fill={d.value < 0 ? "#dc2626" : "#141416"} />)}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}
