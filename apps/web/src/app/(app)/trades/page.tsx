import { Download } from "lucide-react";
import type { Metadata } from "next";
import { getFormatter, getTranslations } from "next-intl/server";
import { buttonClass } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/field";
import { apiGet } from "@/lib/api-server";
import type { PositionRow, StrategyInfo } from "@/lib/trade-types";
import { num, tone } from "@/lib/trade-types";
import { type Performance, Quality } from "./quality";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("history"))("title") };
}

type Props = { searchParams: Promise<Record<string, string | undefined>> };

export default async function TradesPage({ searchParams }: Props) {
  const sp = await searchParams;
  const params = new URLSearchParams();
  for (const key of ["symbol", "strategy", "start", "end"]) if (sp[key]) params.set(key, sp[key]!);
  const qs = params.toString();
  const [trades, strategies, instruments, perf] = await Promise.all([
    apiGet<PositionRow[]>(`/api/trades${qs ? `?${qs}` : ""}`),
    apiGet<StrategyInfo[]>("/api/strategies"),
    apiGet<{ symbol: string }[]>("/api/market/instruments"),
    apiGet<Performance>("/api/performance"),
  ]);
  const t = await getTranslations("history");
  const f = await getFormatter();
  const n = (v: string | null) => (v === null ? "—" : f.number(Number(v), { maximumSignificantDigits: 7 }));

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h1 className="text-2xl font-semibold">{t("title")}</h1>
        <a href={`/api/trades.csv${qs ? `?${qs}` : ""}`} className={buttonClass("secondary", "sm")} download>
          <Download className="size-4" />
          {t("csv")}
        </a>
      </div>

      {perf.ok && <Quality data={perf.data} />}

      <form className="flex flex-wrap items-end gap-2 rounded-md border border-line bg-surface p-3">
        <Select name="symbol" defaultValue={sp.symbol ?? ""} aria-label={t("pair")} className="w-40">
          <option value="">{t("pair")}: {t("all")}</option>
          {(instruments.ok ? instruments.data : []).map((i) => (
            <option key={i.symbol} value={i.symbol}>
              {i.symbol}
            </option>
          ))}
        </Select>
        <Select name="strategy" defaultValue={sp.strategy ?? ""} aria-label={t("strategy")} className="w-48">
          <option value="">{t("strategy")}: {t("all")}</option>
          {(strategies.ok ? strategies.data : []).map((s) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </Select>
        <Input type="date" name="start" defaultValue={sp.start ?? ""} aria-label={t("from")} className="w-40" />
        <Input type="date" name="end" defaultValue={sp.end ?? ""} aria-label={t("to")} className="w-40" />
        <button type="submit" className={buttonClass("primary", "md")}>
          {t("filter")}
        </button>
      </form>

      {trades.ok && trades.data.length ? (
        <div className="overflow-x-auto rounded-md border border-line bg-surface">
          <table className="w-full min-w-[900px] text-sm">
            <thead className="text-left text-[11px] uppercase tracking-[0.08em] text-text-2">
              <tr className="border-b border-line">
                <th className="px-3 py-2.5">{t("date")}</th>
                <th className="px-3 py-2.5">{t("pair")}</th>
                <th className="px-3 py-2.5">{t("strategy")}</th>
                <th className="px-3 py-2.5 text-right">{t("entry")}</th>
                <th className="px-3 py-2.5 text-right">{t("exit")}</th>
                <th className="px-3 py-2.5 text-right">{t("qty")}</th>
                <th className="px-3 py-2.5 text-right">{t("fees")}</th>
                <th className="px-3 py-2.5 text-right">{t("pnl")}</th>
                <th className="px-3 py-2.5 text-right">{t("pct")}</th>
                <th className="px-3 py-2.5">{t("reason")}</th>
              </tr>
            </thead>
            <tbody className="font-mono tabular">
              {trades.data.map((p) => (
                <tr key={p.id} className="border-b border-line last:border-0">
                  <td className="px-3 py-2">{p.closed_at ? f.dateTime(new Date(p.closed_at), { dateStyle: "short", timeStyle: "short" }) : "—"}</td>
                  <td className="px-3 py-2 font-sans font-medium">
                    {p.symbol} <span className="text-[10px] text-text-2">{p.mode}</span>
                  </td>
                  <td className="px-3 py-2 font-sans text-text-2">{p.strategy}</td>
                  <td className="px-3 py-2 text-right">{n(p.entry_price)}</td>
                  <td className="px-3 py-2 text-right">{n(p.exit_price)}</td>
                  <td className="px-3 py-2 text-right">{n(p.qty)}</td>
                  <td className="px-3 py-2 text-right">{n(p.fees)}</td>
                  <td className={`px-3 py-2 text-right ${tone(num(p.pnl))}`}>{n(p.pnl)}</td>
                  <td className={`px-3 py-2 text-right ${tone(p.pnl_pct)}`}>{p.pnl_pct === null ? "—" : f.number(p.pnl_pct, { maximumFractionDigits: 2 })}</td>
                  <td className="px-3 py-2 font-sans text-text-2">{p.exit_reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="text-sm text-text-2">{t("none")}</p>
      )}
    </div>
  );
}
