import type { ReactNode } from "react";

/** One number in the terminal grid: label on top, value in mono, optional colour. */
export function Stat({ label, value, className = "", sub }: { label: string; value: ReactNode; className?: string; sub?: ReactNode }) {
  return (
    <div className="min-w-0 rounded-sm border border-line bg-panel/50 px-3 py-2.5">
      <p className="truncate text-[11px] font-semibold uppercase tracking-[0.08em] text-text-2">{label}</p>
      <p className={`mt-1 truncate font-mono text-lg tabular ${className}`}>{value}</p>
      {sub && <p className="mt-0.5 truncate text-[11px] text-text-2">{sub}</p>}
    </div>
  );
}
