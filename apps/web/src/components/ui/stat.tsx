import type { ReactNode } from "react";

/** One figure: quiet label, large tabular value, optional note. */
export function Stat({ label, value, className = "", sub }: { label: string; value: ReactNode; className?: string; sub?: ReactNode }) {
  return (
    <div className="card min-w-0 px-4 py-3.5">
      <p className="truncate text-[12px] text-text-2">{label}</p>
      <p className={`mt-1.5 truncate font-mono text-[20px] font-medium tracking-[-0.01em] tabular ${className}`}>{value}</p>
      {sub && <p className="mt-1 truncate text-[12px] text-text-2">{sub}</p>}
    </div>
  );
}
