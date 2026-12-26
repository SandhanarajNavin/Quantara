"use client";

import { HBars } from "@/components/charts";
import { DataTable, ErrorState, PageHeader, Panel, SkeletonBlock } from "@/components/ui";
import { useData, type StudyRow } from "@/lib/api";
import { plainPct, pct, tone } from "@/lib/format";

export default function Research() {
  const { data, error } = useData<{ results: StudyRow[] }>("/api/runs/intraday_study");
  return (
    <>
      <PageHeader title="Research" purpose="Saved study results. Hourly intraday breakout, 2024-02 to 2026-12, point-in-time NIFTY 50, after costs." />
      {error && <ErrorState message={error} />}
      {!data && !error && <Panel><SkeletonBlock rows={6} /></Panel>}
      {data && (
        <>
          <Panel title="Total return by variant">
            <HBars data={data.results.map((r) => ({ name: r.label.split(",")[0], value: r.total_return }))}
              format={(v) => plainPct(v, 0)} />
          </Panel>
          <Panel title="Study detail">
            <DataTable rows={data.results} rowKey={(r) => r.label} columns={[
              { key: "l", header: "Variant", priority: 1, render: (r) => <span className="font-bold">{r.label}</span> },
              { key: "r", header: "Return", priority: 1, align: "right", render: (r) => <span className={`font-bold ${tone(r.total_return)}`}>{pct(r.total_return)}</span> },
              { key: "c", header: "CAGR", priority: 2, align: "right", render: (r) => pct(r.cagr) },
              { key: "s", header: "Sharpe", priority: 2, align: "right", render: (r) => r.sharpe.toFixed(2) },
              { key: "d", header: "Max DD", priority: 1, align: "right", render: (r) => plainPct(r.max_drawdown) },
              { key: "t", header: "Trades", priority: 2, align: "right", render: (r) => r.trades },
              { key: "k", header: "Costs / capital", priority: 3, align: "right", render: (r) => plainPct(r.costs_pct_capital) },
            ]} />
          </Panel>
          <Panel title="Reading this">
            <p className="max-w-prose text-xs leading-relaxed text-ink-2">
              The breakout rule is no better than random entries, and trading costs consume the small gross result.
              No tradable intraday edge was found. Cost rates are unverified placeholders.
            </p>
          </Panel>
        </>
      )}
    </>
  );
}
