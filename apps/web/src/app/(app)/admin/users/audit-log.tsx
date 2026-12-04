"use client";

import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";
import { matches, SearchBox } from "@/components/ui/search";

export type AuditRow = { at: string; action: string; user: string | null; target: string | null };

/** What happened to which account, newest first: sign-ins, password changes and the admin's own actions. */
export function AuditLog({ rows }: { rows: AuditRow[] }) {
  const t = useTranslations("users.audit");
  const f = useFormatter();
  const [q, setQ] = useState("");
  const name = (a: string) => (t.has(`actions.${a}`) ? t(`actions.${a}`) : a);
  const shown = rows.filter((r) => matches(q, r.user, r.target, name(r.action)));
  return (
    <section className="flex flex-col gap-3 rounded-2xl border border-line bg-surface p-4 sm:p-5">
      <h2 className="text-[17px] font-semibold">{t("title")}</h2>
      <SearchBox value={q} onChange={setQ} placeholder={t("search")} />
      <ul className="flex max-h-[480px] flex-col divide-y divide-line/60 overflow-y-auto text-[13px]">
        {shown.map((r, i) => (
          <li key={i} className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 py-2">
            <span className="w-28 shrink-0 font-mono text-[12px] text-text-2">
              {f.dateTime(new Date(r.at), { dateStyle: "short", timeStyle: "short" })}
            </span>
            <span className={r.action.startsWith("admin_") ? "font-medium text-warn" : ""}>{name(r.action)}</span>
            <span className="min-w-0 truncate text-text-2">
              {r.user ?? "—"}
              {r.target && r.target !== r.user ? ` → ${r.target}` : ""}
            </span>
          </li>
        ))}
        {shown.length === 0 && <li className="py-6 text-center text-text-2">{t("nothing")}</li>}
      </ul>
    </section>
  );
}
