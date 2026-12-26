"use client";

import { CheckCircle2, OctagonAlert } from "lucide-react";
import { useJournal } from "@/components/Shell";
import { DataTable, EmptyState, ErrorState, Kpi, PageHeader, Panel, Pill, SkeletonBlock } from "@/components/ui";
import { useData, type Limits, type Risk } from "@/lib/api";
import { when } from "@/lib/format";

const LABELS: Record<string, string> = {
  stop_loss_pct: "Stop loss", take_profit_pct: "Take profit", max_position_pct: "Max position size",
  max_open_positions: "Max open positions", max_gross_exposure_pct: "Max gross exposure",
  allow_short: "Short selling", daily_loss_limit_pct: "Daily loss halt",
  daily_profit_target_pct: "Daily profit halt", max_orders_per_day: "Max orders per day",
  session_open: "Session open", entry_cutoff: "Entry cutoff", square_off: "Square off",
};

const fmt = (k: string, v: unknown) => {
  if (v === null || v === undefined) return "off";
  if (typeof v === "boolean") return v ? "allowed" : "not allowed";
  if (typeof v === "number" && k.endsWith("_pct")) return `${(v * 100).toFixed(1)}%`;
  return String(v);
};

export default function RiskPage() {
  const { journal } = useJournal();
  const r = useData<Risk>(`/api/journals/${journal}/risk`);
  const swing = useData<Limits>("/api/limits/swing");
  const intra = useData<Limits>("/api/limits/default");
  const keys = Object.keys(LABELS);
  return (
    <>
      <PageHeader title="Risk" purpose="Halt state and the limits the engine enforces. Checks are deterministic and fail closed." />
      {r.error && <ErrorState message={r.error} />}
      <div className="grid gap-4 sm:grid-cols-3">
        {r.data ? (
          <>
            <div className="rounded-2xl border border-line bg-surface p-5 shadow-2xs">
              <div className="text-[11px] font-bold uppercase tracking-wider text-ink-2">Trading halt</div>
              <div className={`mt-1 flex items-center gap-2 text-2xl font-black ${r.data.halted ? "text-danger-text" : "text-success-text"}`}>
                {r.data.halted ? <OctagonAlert size={22} /> : <CheckCircle2 size={22} />}
                {r.data.halted ? "Halted" : "Clear"}
              </div>
            </div>
            <Kpi label="Orders refused" value={String(r.data.rejected_orders)} hint="By risk or cash checks" />
            <Kpi label="Last run" value={r.data.last_run_date ?? "n/a"} />
          </>
        ) : <SkeletonBlock rows={2} />}
      </div>
      <Panel title="Limits in force" note="Swing profile drives the daily pipeline. Intraday profile drives the hourly study.">
        {swing.data && intra.data ? (
          <DataTable rows={keys} rowKey={(k) => k} columns={[
            { key: "l", header: "Limit", priority: 1, render: (k) => LABELS[k] },
            { key: "s", header: "Swing", priority: 1, align: "right", render: (k) => fmt(k, swing.data?.[k]) },
            { key: "i", header: "Intraday", priority: 1, align: "right", render: (k) => fmt(k, intra.data?.[k]) },
          ]} />
        ) : <SkeletonBlock rows={6} />}
      </Panel>
      <Panel title="Recent exits and halts">
        {!r.data ? <SkeletonBlock rows={3} /> : r.data.recent_risk_events.length === 0 ? (
          <EmptyState title="Nothing triggered" body="No stops, targets or halts have fired in this journal." />
        ) : (
          <DataTable rows={r.data.recent_risk_events} rowKey={(e) => e.id} columns={[
            { key: "k", header: "Kind", priority: 1, render: (e) => <Pill kind={e.kind === "exit" ? "warning" : "danger"}>{e.kind}</Pill> },
            { key: "t", header: "Time", priority: 1, render: (e) => <span className="num">{when(e.ts)}</span> },
            { key: "d", header: "Detail", priority: 2, render: (e) => (typeof e.detail === "string" ? e.detail : JSON.stringify(e.detail)) },
          ]} />
        )}
      </Panel>
    </>
  );
}
