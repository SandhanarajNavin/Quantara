import type { EquityRow } from "./lib";

export default function EquityChart({ rows }: { rows: EquityRow[] }) {
  if (rows.length < 2) return <p className="muted">Not enough equity points yet.</p>;
  const W = 1000, H = 260, P = { l: 56, r: 12, t: 10, b: 24 };
  const ys = rows.map((r) => r.equity);
  const lo = Math.min(...ys), hi = Math.max(...ys);
  const span = hi - lo || 1;
  const x = (i: number) => P.l + (i / (rows.length - 1)) * (W - P.l - P.r);
  const y = (v: number) => P.t + (1 - (v - lo) / span) * (H - P.t - P.b);
  const path = rows.map((r, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(r.equity).toFixed(1)}`).join("");
  const ticks = [lo, lo + span / 2, hi];
  const first = rows[0].ts.slice(0, 10), last = rows[rows.length - 1].ts.slice(0, 10);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label={`Equity curve from ${first} to ${last}`}>
      {ticks.map((t) => (
        <g key={t}>
          <line x1={P.l} x2={W - P.r} y1={y(t)} y2={y(t)} stroke="#262d37" />
          <text x={P.l - 6} y={y(t) + 4} textAnchor="end" fill="#8b95a3" fontSize="11">
            {(t / 1e5).toFixed(2)}L
          </text>
        </g>
      ))}
      <path d={path} fill="none" stroke="#6aa5ff" strokeWidth="1.6" />
      <text x={P.l} y={H - 6} fill="#8b95a3" fontSize="11">{first}</text>
      <text x={W - P.r} y={H - 6} textAnchor="end" fill="#8b95a3" fontSize="11">{last}</text>
    </svg>
  );
}
