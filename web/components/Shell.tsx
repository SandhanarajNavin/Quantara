"use client";

import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Activity, BarChart3, FlaskConical, Layers, ListOrdered, ShieldCheck, Split, Wallet,
} from "lucide-react";
import { useData, type Journal } from "@/lib/api";

const NAV = [
  { href: "/", label: "Overview", icon: Activity },
  { href: "/positions", label: "Positions", icon: Wallet },
  { href: "/orders", label: "Orders", icon: ListOrdered },
  { href: "/decisions", label: "Decisions", icon: Split },
  { href: "/risk", label: "Risk", icon: ShieldCheck },
  { href: "/research", label: "Research", icon: FlaskConical },
  { href: "/universe", label: "Universe", icon: Layers },
] as const;

type Ctx = { journal: string; setJournal: (j: string) => void; journals: Journal[] };
const JournalCtx = createContext<Ctx>({ journal: "replay", setJournal: () => {}, journals: [] });
export const useJournal = () => useContext(JournalCtx);

export default function Shell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const [journal, setJournal] = useState("replay");
  const js = useData<Journal[]>("/api/journals");
  const journals = js.data ?? [];
  useEffect(() => {
    const stored = window.localStorage.getItem("quantara.journal");
    if (stored) setJournal(stored);
  }, []);
  const choose = (j: string) => { setJournal(j); window.localStorage.setItem("quantara.journal", j); };
  const replay = journal === "replay";
  const isActive = (h: string) => (h === "/" ? path === "/" : path.startsWith(h));

  return (
    <JournalCtx.Provider value={{ journal, setJournal: choose, journals }}>
      <div className="min-h-screen lg:flex">
        <aside className="bg-sidebar text-white lg:sticky lg:top-0 lg:h-screen lg:w-56 lg:shrink-0">
          <div className="flex items-center gap-2 px-4 py-3 lg:py-5">
            <BarChart3 size={18} className="text-brand" />
            <span className="text-sm font-extrabold tracking-tight">Quantara</span>
            <span className="rounded-full bg-white/10 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-white/80">Paper</span>
          </div>
          <nav aria-label="Main" className="flex flex-wrap gap-1 px-2 pb-2 lg:flex-col lg:pb-0">
            {NAV.map(({ href, label, icon: Icon }) => (
              <Link key={href} href={href} aria-current={isActive(href) ? "page" : undefined}
                className={`flex items-center gap-2 rounded-xl px-3 py-2 text-xs font-semibold transition-colors ${
                  isActive(href) ? "bg-brand text-ink" : "text-white/75 hover:bg-white/10 hover:text-white active:bg-white/15"}`}>
                <Icon size={16} />{label}
              </Link>
            ))}
          </nav>
        </aside>
        <div className="min-w-0 flex-1">
          <header className="flex flex-wrap items-center justify-between gap-3 border-b border-line bg-surface px-5 py-3">
            <div className={`flex min-w-0 items-center gap-2 text-xs ${replay ? "text-info-text" : "text-success-text"}`} role="note">
              <span className={`rounded-full px-2 py-0.5 font-bold ${replay ? "bg-info-soft" : "bg-success-soft"}`}>
                {replay ? "Replay" : "Paper"}
              </span>
              <span className="min-w-0 text-ink-2">
                {replay
                  ? "A historical backtest run through the paper engine. Not forward results."
                  : "Simulated fills on real daily data. No broker is connected."}
              </span>
            </div>
            <div role="group" aria-label="Journal" className="inline-flex rounded-xl border border-line p-0.5">
              {(journals.length ? journals : [{ name: "replay", description: "", available: true }]).map((x) => (
                <button key={x.name} disabled={!x.available} aria-pressed={journal === x.name}
                  title={x.available ? x.description : "No data yet. Run scripts/run_daily.py"}
                  onClick={() => choose(x.name)}
                  className={`rounded-[10px] px-3 py-1.5 text-xs font-semibold capitalize transition-colors disabled:cursor-not-allowed disabled:opacity-40 ${
                    journal === x.name ? "bg-ink text-white" : "text-ink-2 hover:bg-line-soft hover:text-ink active:bg-line"}`}>
                  {x.name}
                </button>
              ))}
            </div>
          </header>
          <main className="space-y-6 p-5">{children}</main>
        </div>
      </div>
    </JournalCtx.Provider>
  );
}
