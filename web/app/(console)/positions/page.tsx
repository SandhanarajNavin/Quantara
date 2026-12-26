"use client";

import { useJournal } from "@/components/Shell";
import { HBars } from "@/components/charts";
import { DataTable, EmptyState, ErrorState, PageHeader, Panel, SkeletonBlock } from "@/components/ui";
import { useData, type Position } from "@/lib/api";
import { inr, pct, tone } from "@/lib/format";

export default function Positions() {
  const { journal } = useJournal();
  const { data, error } = useData<Position[]>(`/api/journals/${journal}/positions`);
  const value = (p: Position) => p.qty * p.last_fill_price;
  const total = data?.reduce((a, p) => a + value(p), 0) ?? 0;
  return (
    <>
      <PageHeader title="Positions" purpose="Open holdings rebuilt from fills. Marked at the last fill price, not a live quote." />
      {error && <ErrorState message={error} />}
      {!data && !error && <Panel><SkeletonBlock rows={6} /></Panel>}
      {data && data.length === 0 && <EmptyState title="Flat" body="No open positions in this journal." />}
      {data && data.length > 0 && (
        <div className="grid gap-4 xl:grid-cols-3">
          <Panel title={`${data.length} open positions`} note={`${inr(total)} invested`} className="xl:col-span-2">
            <DataTable rows={data} rowKey={(p) => p.symbol} columns={[
              { key: "s", header: "Symbol", priority: 1, render: (p) => <span className="font-bold">{p.symbol}</span> },
              { key: "q", header: "Qty", priority: 1, align: "right", render: (p) => p.qty },
              { key: "a", header: "Avg cost", priority: 2, align: "right", render: (p) => p.avg_cost.toFixed(2) },
              { key: "l", header: "Last fill", priority: 2, align: "right", render: (p) => p.last_fill_price.toFixed(2) },
              { key: "v", header: "Value", priority: 1, align: "right", render: (p) => inr(value(p)) },
              { key: "u", header: "Since entry", priority: 1, align: "right",
                render: (p) => <span className={`font-bold ${tone(p.unrealised_pct)}`}>{pct(p.unrealised_pct)}</span> },
            ]} />
          </Panel>
          <Panel title="Allocation by value">
            <HBars data={[...data].sort((a, b) => value(b) - value(a)).map((p) => ({ name: p.symbol, value: value(p) }))}
              format={(v) => `${(v / 1e5).toFixed(1)}L`} />
          </Panel>
        </div>
      )}
    </>
  );
}
