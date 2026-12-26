"use client";

import { useMemo, useState } from "react";
import { useJournal } from "@/components/Shell";
import {
  DataTable, EmptyState, ErrorState, PageHeader, Panel, Pill, SearchInput, Segmented, SkeletonBlock, statusKind,
} from "@/components/ui";
import { useData, type Order } from "@/lib/api";
import { when } from "@/lib/format";

type Filter = "all" | "filled" | "rejected";

export default function Orders() {
  const { journal } = useJournal();
  const { data, error } = useData<Order[]>(`/api/journals/${journal}/orders?limit=500`);
  const [q, setQ] = useState("");
  const [f, setF] = useState<Filter>("all");
  const rows = useMemo(() => (data ?? []).filter((o) => {
    if (f === "filled" && !["FILLED", "PARTIAL"].includes(o.status.toUpperCase())) return false;
    if (f === "rejected" && !o.status.toUpperCase().startsWith("REJECT")) return false;
    return !q || o.symbol.toLowerCase().includes(q.toLowerCase());
  }), [data, q, f]);

  return (
    <>
      <PageHeader title="Orders" purpose="Every order the paper account sent, newest first, with the reason when one was refused." />
      <Panel>
        <div className="mb-4 flex flex-wrap items-center gap-3">
          <SearchInput value={q} onChange={setQ} placeholder="Search symbol" label="Search orders by symbol" />
          <Segmented<Filter> label="Status" value={f} onChange={setF}
            options={[{ id: "all", label: "All" }, { id: "filled", label: "Filled" }, { id: "rejected", label: "Rejected" }]} />
          {data && <span className="text-xs text-ink-2">{rows.length} of {data.length}</span>}
        </div>
        {error && <ErrorState message={error} />}
        {!data && !error && <SkeletonBlock rows={8} />}
        {data && rows.length === 0 && <EmptyState title="No orders match" body="Change the search or the status filter." />}
        {data && rows.length > 0 && (
          <DataTable rows={rows} rowKey={(o) => o.id} columns={[
            { key: "sym", header: "Symbol", priority: 1, render: (o) => <span className="font-bold">{o.symbol}</span> },
            { key: "side", header: "Side", priority: 1, render: (o) => o.side },
            { key: "qty", header: "Qty", priority: 1, align: "right", render: (o) => o.qty },
            { key: "px", header: "Ref price", priority: 2, align: "right", render: (o) => o.ref_price.toFixed(2) },
            { key: "st", header: "Status", priority: 1, render: (o) => <Pill kind={statusKind(o.status)}>{o.status}</Pill> },
            { key: "ts", header: "Time", priority: 2, render: (o) => <span className="num">{when(o.ts)}</span> },
            { key: "why", header: "Reason", priority: 3, render: (o) => o.reason || "none" },
            { key: "src", header: "Source", priority: 3, render: (o) => o.source },
          ]} />
        )}
      </Panel>
    </>
  );
}
