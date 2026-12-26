import type { ReactNode } from "react";
import { AlertTriangle, Inbox } from "lucide-react";

export function PageHeader({ title, purpose, actions }: { title: string; purpose: string; actions?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-3">
      <div className="min-w-0">
        <h1 className="text-2xl font-extrabold tracking-tight text-ink">{title}</h1>
        <p className="mt-1 text-xs text-ink-2">{purpose}</p>
      </div>
      {actions}
    </div>
  );
}

export function Panel({ title, note, children, className = "" }: {
  title?: string; note?: string; children: ReactNode; className?: string;
}) {
  return (
    <section className={`min-w-0 rounded-2xl border border-line bg-surface p-5 shadow-2xs ${className}`}>
      {title && (
        <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-sm font-extrabold text-ink">{title}</h2>
          {note && <span className="text-xs text-ink-2">{note}</span>}
        </div>
      )}
      {children}
    </section>
  );
}

export function Kpi({ label, value, valueClass = "", hint }: {
  label: string; value: string; valueClass?: string; hint?: string;
}) {
  return (
    <div className="min-w-0 rounded-2xl border border-line bg-surface p-5 shadow-2xs">
      <div className="text-[11px] font-bold uppercase tracking-wider text-ink-2">{label}</div>
      <div className={`num mt-1 truncate text-2xl font-black ${valueClass}`}>{value}</div>
      {hint && <div className="mt-1 text-xs text-ink-2">{hint}</div>}
    </div>
  );
}

const PILL = {
  success: "bg-success-soft text-success-text",
  warning: "bg-warning-soft text-warning-text",
  danger: "bg-danger-soft text-danger-text",
  info: "bg-info-soft text-info-text",
  neutral: "bg-line-soft text-ink-2",
} as const;

export function Pill({ kind = "neutral", children }: { kind?: keyof typeof PILL; children: ReactNode }) {
  return <span className={`inline-block rounded-full px-2 py-0.5 text-[11px] font-bold ${PILL[kind]}`}>{children}</span>;
}

export function statusKind(s: string): keyof typeof PILL {
  const v = s.toUpperCase();
  if (v === "FILLED") return "success";
  if (v === "PARTIAL") return "info";
  if (v.startsWith("REJECT")) return "danger";
  return "neutral";
}

export function Skeleton({ className = "h-5 w-full" }: { className?: string }) {
  return <div className={`skeleton ${className}`} aria-hidden="true" />;
}

export function SkeletonBlock({ rows = 5 }: { rows?: number }) {
  return (
    <div className="space-y-3" role="status" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => <Skeleton key={i} className="h-6 w-full" />)}
    </div>
  );
}

export function ErrorState({ message }: { message: string }) {
  return (
    <div role="alert" className="flex items-start gap-3 rounded-xl border border-danger/30 bg-danger-soft p-4 text-xs text-danger-text">
      <AlertTriangle size={16} className="mt-0.5 shrink-0" />
      <div>
        <div className="font-bold">Could not load data</div>
        <div>{message}. Check that the API is running on port 8000.</div>
      </div>
    </div>
  );
}

export function EmptyState({ title, body }: { title: string; body?: string }) {
  return (
    <div className="flex flex-col items-center gap-2 rounded-xl border border-dashed border-line p-8 text-center">
      <Inbox size={20} className="text-ink-2" />
      <div className="text-sm font-bold">{title}</div>
      {body && <div className="max-w-sm text-xs text-ink-2">{body}</div>}
    </div>
  );
}

export type Column<T> = {
  key: string; header: string; priority: 1 | 2 | 3; align?: "left" | "right";
  render: (row: T) => ReactNode;
};

const SHOW = { 1: "", 2: "hidden md:table-cell", 3: "hidden xl:table-cell" } as const;

/** Table from md up, a card list below it. Priority 2 shows from 768px, priority 3 from 1280px. */
export function DataTable<T>({ rows, columns, rowKey }: {
  rows: T[]; columns: Column<T>[]; rowKey: (r: T) => string | number;
}) {
  const [lead, ...rest] = columns;
  return (
    <>
      <table className="hidden w-full md:table">
        <thead>
          <tr className="border-b border-line">
            {columns.map((c) => (
              <th key={c.key} scope="col"
                className={`py-2 pr-3 text-[11px] font-bold uppercase tracking-wider text-ink-2 ${SHOW[c.priority]} ${c.align === "right" ? "text-right" : "text-left"}`}>
                {c.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={rowKey(r)} className="border-b border-line-soft text-xs hover:bg-surface-2">
              {columns.map((c) => (
                <td key={c.key} className={`max-w-[18rem] truncate py-2 pr-3 ${SHOW[c.priority]} ${c.align === "right" ? "num text-right" : "text-left"}`}>
                  {c.render(r)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <ul className="space-y-2 md:hidden">
        {rows.map((r) => (
          <li key={rowKey(r)} className="rounded-xl border border-line-soft p-3 text-xs">
            <div className="font-bold">{lead.render(r)}</div>
            <dl className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1">
              {rest.filter((c) => c.priority < 3).map((c) => (
                <div key={c.key} className="min-w-0">
                  <dt className="text-[11px] text-ink-2">{c.header}</dt>
                  <dd className="num truncate">{c.render(r)}</dd>
                </div>
              ))}
            </dl>
          </li>
        ))}
      </ul>
    </>
  );
}

export function Segmented<T extends string>({ value, options, onChange, label }: {
  value: T; options: { id: T; label: string }[]; onChange: (v: T) => void; label: string;
}) {
  return (
    <div role="group" aria-label={label} className="inline-flex rounded-xl border border-line bg-surface p-0.5">
      {options.map((o) => (
        <button key={o.id} aria-pressed={value === o.id} onClick={() => onChange(o.id)}
          className={`rounded-[10px] px-3 py-1.5 text-xs font-semibold transition-colors ${
            value === o.id ? "bg-ink text-white" : "text-ink-2 hover:bg-line-soft hover:text-ink active:bg-line"}`}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function SearchInput({ value, onChange, placeholder, label }: {
  value: string; onChange: (v: string) => void; placeholder: string; label: string;
}) {
  return (
    <input type="search" value={value} aria-label={label} placeholder={placeholder}
      onChange={(e) => onChange(e.target.value)}
      className="w-full rounded-xl border border-line bg-surface-2 px-3 py-2 text-xs placeholder:text-ink-2 focus:border-brand focus-visible:outline-brand sm:w-64" />
  );
}
