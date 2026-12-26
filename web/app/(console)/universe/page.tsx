"use client";

import { useState } from "react";
import { ErrorState, PageHeader, Panel, Pill, SearchInput, SkeletonBlock } from "@/components/ui";
import { useData } from "@/lib/api";

type U = { date: string; count: number; members: string[] };

export default function Universe() {
  const [on, setOn] = useState("");
  const [q, setQ] = useState("");
  const { data, error } = useData<U>(`/api/universe${on ? `?on=${on}` : ""}`);
  const shown = data?.members.filter((m) => m.toLowerCase().includes(q.toLowerCase()));
  return (
    <>
      <PageHeader title="Universe" purpose="Point-in-time NIFTY 50 membership. Pick a date to see who was in the index then." />
      <Panel>
        <div className="mb-4 flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-2 text-xs font-semibold text-ink-2">
            As of
            <input type="date" value={on} min="2016-01-01" onChange={(e) => setOn(e.target.value)}
              className="rounded-xl border border-line bg-surface-2 px-3 py-2 text-xs text-ink focus:border-brand" />
          </label>
          <SearchInput value={q} onChange={setQ} placeholder="Filter symbols" label="Filter symbols" />
          {data && <span className="text-xs text-ink-2">{data.count} members on {data.date}</span>}
        </div>
        {error && <ErrorState message={error} />}
        {!data && !error && <SkeletonBlock rows={4} />}
        {shown && (
          <ul className="flex flex-wrap gap-2">
            {shown.map((m) => <li key={m}><Pill>{m}</Pill></li>)}
          </ul>
        )}
      </Panel>
    </>
  );
}
