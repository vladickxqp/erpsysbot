import type { ReactNode } from "react";

export function Panel({ title, icon, action, className = "", children }: {
  title?: string;
  icon?: ReactNode;
  action?: ReactNode;
  className?: string;
  children: ReactNode;
}) {
  return (
    <section className={`card ${className}`}>
      {title && (
        <header className="flex flex-wrap items-center justify-between gap-3 px-5 pt-5 sm:px-6 sm:pt-6">
          <h2 className="flex items-center gap-2.5 text-[16px] font-semibold tracking-[-0.01em] text-text">
            {icon}
            {title}
          </h2>
          {action}
        </header>
      )}
      <div className="p-5 sm:p-6">{children}</div>
    </section>
  );
}

const TONES = {
  neutral: "bg-white/[0.05] text-text-2",
  primary: "bg-primary/10 text-primary",
  teal: "bg-teal/10 text-teal",
  violet: "bg-violet/12 text-violet",
  warn: "bg-warn/10 text-warn",
  danger: "bg-danger/10 text-danger",
} as const;

export function Badge({ tone = "neutral", children }: { tone?: keyof typeof TONES; children: ReactNode }) {
  return (
    <span className={`inline-flex h-7 items-center gap-1.5 whitespace-nowrap rounded-full px-3 text-[12px] font-medium ${TONES[tone]}`}>
      {children}
    </span>
  );
}
