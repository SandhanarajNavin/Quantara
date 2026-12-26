"use client";

import { ArrowDownRight, ArrowUpRight } from "lucide-react";
import { useJournal } from "@/components/Shell";
import { DrawdownChart, EquityChart } from "@/components/charts";
import { ErrorState, Kpi, PageHeader, Panel, Pill, Skeleton, SkeletonBlock } from "@/components/ui";
import { useData, type EquityRow, type EventRow, type Summary } from "@/lib/api";
import { day, inr, pct, plainPct, targetsOf, tone } from "@/lib/format";

export default function Overview() {
  const { journal } = useJournal();
  const s = useData<Summary>(`/api/journals/${journal}/summary`);
  const e = useData<EquityRow[]>(`/api/journals/${journal}/equity`);
  const d = useData<EventRow[]>(`/api/journals/${journal}/events?kind=decision&limit=1`);
  const err = s.error ?? e.error;
  const up = (s.data?.total_return ?? 0) >= 0;
  const targets = d.data?.[0] ? targetsOf(d.data[0].detail) : null;

  return (
    <>
      <PageHeader title="Overview" purpose="Account value, drawdown and the latest model decision for the selected journal." />
      {err && <ErrorState message={err} />}
      <div className="grid gap-4 lg:grid-cols-3">
        <section className="rounded-2xl border border-line bg-surface p-6 shadow-2xs lg:col-span-2">
          <div className="text-[11px] font-bold uppercase tracking-wider text-ink-2">Account equity</div>
          {s.data ? (
            <>
              <div className="num mt-2 whitespace-nowrap text-4xl font-black tracking-tight sm:text-6xl">{inr(s.data.equity)}</div>
              <div className="mt-3 flex flex-wrap items-center gap-2 text-xs">
                <span className={`inline-flex items-center gap-1 font-bold ${tone(s.data.total_return)}`}>
                  {up ? <ArrowUpRight size={14} /> : <ArrowDownRight size={14} />}
                  {pct(s.data.total_return, 2)} since start
                </span>
                <span className="text-ink-2">from {inr(s.data.start_cash)}, as of {s.data.as_of ? day(s.data.as_of) : "n/a"}</span>
              </div>
            </>
          ) : <div className="mt-3 space-y-3"><Skeleton className="h-14 w-72" /><Skeleton className="h-4 w-56" /></div>}
          <div className="mt-6">{e.data ? <EquityChart rows={e.data} height={300} /> : <SkeletonBlock rows={6} />}</div>
        </section>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3 lg:grid-cols-1">
          {s.data ? (
            <>
              <Kpi label="Max drawdown" value={plainPct(s.data.max_drawdown, 1)} valueClass="text-danger-text" />
              <Kpi label="Costs paid" value={inr(s.data.total_costs)} hint="Brokerage, taxes and slippage" />
              <Kpi label="Fills" value={String(s.data.counts.fills)} hint={`${s.data.counts.orders} orders sent`} />
            </>
          ) : <><Skeleton className="h-24" /><Skeleton className="h-24" /><Skeleton className="h-24" /></>}
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title="Drawdown from peak">
          {e.data ? <DrawdownChart rows={e.data} /> : <SkeletonBlock rows={3} />}
        </Panel>
        <Panel title="Latest model decision" note={d.data?.[0] ? day(d.data[0].ts) : undefined}>
          {!d.data ? <SkeletonBlock rows={3} /> : !targets ? (
            <p className="text-xs text-ink-2">No decision recorded yet.</p>
          ) : (
            <ul className="flex flex-wrap gap-2">
              {Object.entries(targets).map(([sym, w]) => (
                <li key={sym}><Pill kind="neutral">{sym} {plainPct(w, 0)}</Pill></li>
              ))}
            </ul>
          )}
        </Panel>
      </div>
    </>
  );
}
