"use client";

import { useJournal } from "@/components/Shell";
import { EmptyState, ErrorState, PageHeader, Panel, Pill, SkeletonBlock } from "@/components/ui";
import { useData, type EventRow } from "@/lib/api";
import { isWeights, plainPct, targetsOf, when } from "@/lib/format";

const KINDS = ["decision", "rebalance", "veto", "exit"];

function Detail({ detail }: { detail: unknown }) {
  const weights = targetsOf(detail);
  if (weights) {
    const extra = isWeights(detail) ? null : (detail as Record<string, unknown>);
    return (
      <>
        <ul className="mt-2 flex flex-wrap gap-2">
          {Object.entries(weights).map(([k, v]) => <li key={k}><Pill>{k} {plainPct(v, 0)}</Pill></li>)}
        </ul>
        {extra && (
          <p className="mt-2 text-xs text-ink-2">
            {Object.entries(extra).filter(([k]) => k !== "targets").map(([k, v]) => `${k.replace("_", " ")}: ${String(v)}`).join(", ")}
          </p>
        )}
      </>
    );
  }
  return (
    <pre className="mt-2 whitespace-pre-wrap break-words rounded-xl bg-surface-2 p-3 text-[11px] text-ink-2">
      {typeof detail === "string" ? detail : JSON.stringify(detail, null, 1)}
    </pre>
  );
}

export default function Decisions() {
  const { journal } = useJournal();
  const { data, error } = useData<EventRow[]>(`/api/journals/${journal}/events?limit=300`);
  const rows = data?.filter((r) => KINDS.includes(r.kind));
  return (
    <>
      <PageHeader title="Decisions" purpose="What the model chose, what was rebalanced, and anything an agent vetoed. Agents can only veto, never add or size a trade." />
      {error && <ErrorState message={error} />}
      {!data && !error && <Panel><SkeletonBlock rows={6} /></Panel>}
      {rows && rows.length === 0 && <EmptyState title="No decisions yet" body="Decisions appear after the first month-end run." />}
      {rows && rows.length > 0 && (
        <ol className="space-y-3">
          {rows.map((r) => (
            <li key={r.id}>
              <Panel>
                <div className="flex flex-wrap items-center gap-2">
                  <Pill kind={r.kind === "veto" ? "warning" : r.kind === "exit" ? "danger" : r.kind === "decision" ? "info" : "neutral"}>
                    {r.kind}
                  </Pill>
                  <span className="num text-xs text-ink-2">{when(r.ts)}</span>
                </div>
                <Detail detail={r.detail} />
              </Panel>
            </li>
          ))}
        </ol>
      )}
    </>
  );
}
