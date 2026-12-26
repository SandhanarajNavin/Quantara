"use client";

import { useEffect, useState } from "react";
import EquityChart from "./EquityChart";
import {
  get, inr, pct, sign,
  type EquityRow, type EventRow, type Journal, type Order, type Position, type Risk,
  type StudyRow, type Summary,
} from "./lib";

const TABS = ["Overview", "Positions", "Orders", "Decisions", "Risk", "Studies", "Universe"] as const;
type Tab = (typeof TABS)[number];

function useData<T>(path: string | null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!path) return;
    let live = true;
    setData(null); setError(null);
    get<T>(path).then((d) => live && setData(d)).catch((e: Error) => live && setError(e.message));
    return () => { live = false; };
  }, [path]);
  return { data, error };
}

function Card({ k, v, cls }: { k: string; v: string; cls?: string }) {
  return <div className="card"><div className="k">{k}</div><div className={`v ${cls ?? ""}`}>{v}</div></div>;
}

function Status({ error, loading }: { error: string | null; loading: boolean }) {
  if (error) return <p className="err" role="alert">Could not load: {error}. Is the API running on port 8000?</p>;
  return loading ? <p className="muted">Loading...</p> : null;
}

function Overview({ j }: { j: string }) {
  const s = useData<Summary>(`/api/journals/${j}/summary`);
  const e = useData<EquityRow[]>(`/api/journals/${j}/equity`);
  return (
    <>
      <Status error={s.error ?? e.error} loading={!s.data || !e.data} />
      {s.data && (
        <div className="grid">
          <Card k="Equity" v={inr(s.data.equity)} />
          <Card k="Total return" v={pct(s.data.total_return, 2)} cls={sign(s.data.total_return)} />
          <Card k="Max drawdown" v={pct(s.data.max_drawdown, 1)} cls="neg" />
          <Card k="Costs paid" v={inr(s.data.total_costs)} />
          <Card k="Fills" v={String(s.data.counts.fills)} />
          <Card k="As of" v={s.data.as_of?.slice(0, 10) ?? "-"} />
        </div>
      )}
      <div className="panel"><h2>Equity</h2>{e.data && <EquityChart rows={e.data} />}</div>
    </>
  );
}

function Positions({ j }: { j: string }) {
  const { data, error } = useData<Position[]>(`/api/journals/${j}/positions`);
  return (
    <div className="panel"><h2>Open positions</h2>
      <Status error={error} loading={!data} />
      {data && (data.length === 0 ? <p className="muted">Flat. No open positions.</p> : (
        <div className="scroll"><table>
          <thead><tr><th>Symbol</th><th>Qty</th><th>Avg cost</th><th>Last fill</th><th>Since entry</th></tr></thead>
          <tbody>{data.map((p) => (
            <tr key={p.symbol}><td>{p.symbol}</td><td>{p.qty}</td>
              <td>{p.avg_cost.toFixed(2)}</td><td>{p.last_fill_price.toFixed(2)}</td>
              <td className={sign(p.unrealised_pct)}>{pct(p.unrealised_pct)}</td></tr>
          ))}</tbody>
        </table></div>
      ))}
      <p className="muted">Marked at the last fill price, not a live quote.</p>
    </div>
  );
}

function Orders({ j }: { j: string }) {
  const { data, error } = useData<Order[]>(`/api/journals/${j}/orders?limit=200`);
  return (
    <div className="panel"><h2>Recent orders</h2>
      <Status error={error} loading={!data} />
      {data && (
        <div className="scroll"><table>
          <thead><tr><th>Time</th><th>Symbol</th><th>Side</th><th>Qty</th><th>Ref price</th>
            <th className="l">Status</th><th className="l">Reason</th><th className="l">Source</th></tr></thead>
          <tbody>{data.map((o) => (
            <tr key={o.id}><td>{o.ts.slice(0, 16).replace("T", " ")}</td><td>{o.symbol}</td>
              <td>{o.side}</td><td>{o.qty}</td><td>{o.ref_price.toFixed(2)}</td>
              <td className="l"><span className={`tag ${o.status}`}>{o.status}</span></td>
              <td className="l muted">{o.reason}</td><td className="l muted">{o.source}</td></tr>
          ))}</tbody>
        </table></div>
      )}
    </div>
  );
}

function Decisions({ j }: { j: string }) {
  const { data, error } = useData<EventRow[]>(`/api/journals/${j}/events?limit=100`);
  const rows = data?.filter((r) => ["decision", "rebalance", "veto"].includes(r.kind));
  return (
    <div className="panel"><h2>Decisions, rebalances and vetoes</h2>
      <Status error={error} loading={!data} />
      {rows && rows.length === 0 && <p className="muted">No decisions recorded.</p>}
      {rows?.map((r) => (
        <div key={r.id} style={{ marginBottom: 12 }}>
          <span className={`tag ${r.kind}`}>{r.kind}</span> <span className="muted">{r.ts.slice(0, 16).replace("T", " ")}</span>
          <pre>{JSON.stringify(r.detail, null, 1)}</pre>
        </div>
      ))}
      <p className="muted">Agents can only veto a trade the model already chose. They never create or size one.</p>
    </div>
  );
}

function RiskView({ j }: { j: string }) {
  const { data, error } = useData<Risk>(`/api/journals/${j}/risk`);
  return (
    <div className="panel"><h2>Risk state</h2>
      <Status error={error} loading={!data} />
      {data && (<>
        <div className="grid">
          <Card k="Halted" v={data.halted ? "YES" : "No"} cls={data.halted ? "neg" : "pos"} />
          <Card k="Rejected orders" v={String(data.rejected_orders)} />
          <Card k="Last run" v={data.last_run_date ?? "-"} />
        </div>
        <h2 style={{ marginTop: 16 }}>Recent exits and halts</h2>
        {data.recent_risk_events.length === 0 ? <p className="muted">None.</p> : (
          <table><thead><tr><th>Time</th><th className="l">Kind</th><th className="l">Detail</th></tr></thead>
            <tbody>{data.recent_risk_events.map((r) => (
              <tr key={r.id}><td>{r.ts.slice(0, 16).replace("T", " ")}</td><td className="l">{r.kind}</td>
                <td className="l muted">{typeof r.detail === "string" ? r.detail : JSON.stringify(r.detail)}</td></tr>
            ))}</tbody></table>
        )}
      </>)}
    </div>
  );
}

function Studies() {
  const { data, error } = useData<{ results: StudyRow[] }>("/api/runs/intraday_study");
  return (
    <div className="panel"><h2>Hourly intraday study (2024-02 to 2026-12, point-in-time NIFTY 50)</h2>
      <Status error={error} loading={!data} />
      {data && (
        <div className="scroll"><table>
          <thead><tr><th className="l">Variant</th><th>Return</th><th>CAGR</th><th>Sharpe</th><th>Max DD</th>
            <th>Trades</th><th>Costs / capital</th></tr></thead>
          <tbody>{data.results.map((r) => (
            <tr key={r.label}><td className="l">{r.label}</td>
              <td className={sign(r.total_return)}>{pct(r.total_return)}</td><td>{pct(r.cagr)}</td>
              <td>{r.sharpe.toFixed(2)}</td><td className="neg">{pct(r.max_drawdown)}</td>
              <td>{r.trades}</td><td>{pct(r.costs_pct_capital)}</td></tr>
          ))}</tbody>
        </table></div>
      )}
      <p className="muted">Verdict: the breakout rule is no better than random entries, and costs consume the gross result. No tradable intraday edge was found.</p>
    </div>
  );
}

function Universe() {
  const { data, error } = useData<{ date: string; count: number; members: string[] }>("/api/universe");
  return (
    <div className="panel"><h2>NIFTY 50 members today</h2>
      <Status error={error} loading={!data} />
      {data && <p>{data.count} symbols as of {data.date}: <span className="muted">{data.members.join(", ")}</span></p>}
    </div>
  );
}

export default function Page() {
  const [tab, setTab] = useState<Tab>("Overview");
  const [journal, setJournal] = useState("replay");
  const js = useData<Journal[]>("/api/journals");
  const cav = useData<string[]>("/api/caveats");
  const meta = useData<Summary>(`/api/journals/${journal}/summary`);
  const isReplay = journal === "replay";
  return (
    <main className="wrap">
      <header>
        <h1>Quantara <span className="muted">NSE paper-trading console</span></h1>
        <div className="sel" role="group" aria-label="Journal">
          {(js.data ?? [{ name: "replay", description: "", available: true }]).map((x) => (
            <button key={x.name} aria-pressed={journal === x.name} disabled={!x.available}
              title={x.available ? x.description : "No data yet. Run scripts/run_daily.py"}
              onClick={() => setJournal(x.name)}>{x.name}</button>
          ))}
        </div>
      </header>
      <div className={`banner ${isReplay ? "replay" : ""}`} role="note">
        {isReplay
          ? "REPLAY: a historical backtest run through the paper engine. These are not forward paper-trading results."
          : "PAPER: simulated fills against real daily data. No broker is connected and no real orders can be placed."}
      </div>
      {meta.error && <p className="err" role="alert">API unreachable: {meta.error}</p>}
      <nav className="tabs" role="tablist">
        {TABS.map((t) => (
          <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)}>{t}</button>
        ))}
      </nav>
      {tab === "Overview" && <Overview j={journal} />}
      {tab === "Positions" && <Positions j={journal} />}
      {tab === "Orders" && <Orders j={journal} />}
      {tab === "Decisions" && <Decisions j={journal} />}
      {tab === "Risk" && <RiskView j={journal} />}
      {tab === "Studies" && <Studies />}
      {tab === "Universe" && <Universe />}
      <div className="panel"><h2>Read before trusting any number</h2>
        <ul className="caveats">{cav.data?.map((c) => <li key={c}>{c}</li>)}</ul>
      </div>
    </main>
  );
}
