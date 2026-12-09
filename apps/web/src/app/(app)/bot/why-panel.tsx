"use client";

import { useFormatter, useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { CoinIcon } from "@/components/ui/coin-icon";
import { Panel } from "@/components/ui/panel";
import { api } from "@/lib/api-client";
import { forShort } from "@/lib/checks";

type Row = {
  strategy: string;
  symbol: string;
  side: "long" | "short";
  last_signal: { time: string; status: string; result_r: number | null } | null;
  checks: { name: string; ok: boolean }[];
  met: number;
};
type Why = { status: string; status_reason: string | null; open_positions: number; max_open_positions: number; rows: Row[] };

/** Why the bot is not trading right now: blockers of the whole bot, then every combination with its last
 *  signal and the entry conditions that are met at this hour. */
export function WhyPanel({ names }: { names: Record<string, string> }) {
  const t = useTranslations("botPage.why");
  const tc = useTranslations("overview");
  const f = useFormatter();
  const [data, setData] = useState<Why | null>(null);
  const [open, setOpen] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    const load = () => api<Why>("/bot/why").then((d) => alive && setData(d)).catch(() => undefined);
    load();
    const id = setInterval(load, 120_000);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, []);

  const blockers: string[] = [];
  if (data && data.status !== "RUNNING") blockers.push(t("notRunning", { status: data.status }));
  if (data && data.open_positions >= data.max_open_positions) blockers.push(t("full", { n: data.open_positions }));
  const label = (name: string, side: string) => {
    const n = side === "short" ? forShort(name) : name;
    return side === "long" && tc.has(`checks.${name}`) ? tc(`checks.${name}`) : n;
  };

  return (
    <Panel title={t("title")}>
      {data === null ? (
        <p className="text-sm text-text-2">…</p>
      ) : (
        <div className="flex flex-col gap-3">
          {blockers.map((b) => (
            <p key={b} className="rounded-2xl border border-warn/30 bg-warn/10 px-4 py-3 text-[13px] text-warn">
              {b}
            </p>
          ))}
          {data.rows.length === 0 && <p className="text-sm text-text-2">{t("none")}</p>}
          <ul className="flex flex-col divide-y divide-line/60">
            {data.rows.map((r) => {
              const key = `${r.strategy}|${r.symbol}`;
              const total = r.checks.length;
              const ls = r.last_signal;
              return (
                <li key={key} className="py-3">
                  <button
                    type="button"
                    className="flex w-full items-center gap-3 text-left"
                    onClick={() => setOpen(open === key ? null : key)}
                    aria-expanded={open === key}
                  >
                    <CoinIcon symbol={r.symbol} size={26} />
                    <span className="flex min-w-0 flex-1 flex-col">
                      <span className="flex flex-wrap items-center gap-2 text-[14px] font-medium">
                        {r.symbol.replace("/USDT", "")}
                        <span
                          className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${r.side === "short" ? "bg-danger/12 text-danger" : "bg-teal/12 text-teal"}`}
                        >
                          {r.side === "short" ? "Short" : "Long"}
                        </span>
                        <span className="truncate text-[12px] font-normal text-text-2">{names[r.strategy] ?? r.strategy}</span>
                      </span>
                      <span className="text-[12px] text-text-2">
                        {ls
                          ? t("lastSignal", {
                              time: f.relativeTime(new Date(ls.time)),
                              result: t.has(`statuses.${ls.status}`) ? t(`statuses.${ls.status}`) : ls.status,
                            })
                          : t("noSignal")}
                      </span>
                    </span>
                    <span className="flex shrink-0 flex-col items-end gap-1.5">
                      <span className={`font-mono text-[13px] tabular ${total && r.met === total ? "text-teal" : "text-text-2"}`}>
                        {total ? `${r.met}/${total}` : "—"}
                      </span>
                      <span className="flex w-20 gap-0.5" aria-hidden>
                        {r.checks.map((c, i) => (
                          <span key={i} className={`h-1.5 flex-1 rounded-full ${c.ok ? "bg-teal" : "bg-white/[0.08]"}`} />
                        ))}
                      </span>
                    </span>
                  </button>
                  {open === key && (
                    <ul className="mt-3 grid gap-x-6 gap-y-1.5 pl-[38px] text-[13px] sm:grid-cols-2">
                      {r.checks.map((c, i) => (
                        <li key={i} className={`flex items-center gap-2 ${c.ok ? "text-text" : "text-text-2"}`}>
                          <span className={`text-[12px] ${c.ok ? "text-teal" : "text-danger/80"}`}>{c.ok ? "✓" : "✕"}</span>
                          {label(c.name, r.side)}
                        </li>
                      ))}
                    </ul>
                  )}
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </Panel>
  );
}
