import { Download, History } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { getFormatter, getTranslations } from "next-intl/server";
import { buttonClass } from "@/components/ui/button";
import { CoinIcon } from "@/components/ui/coin-icon";
import { Input, Select } from "@/components/ui/field";
import { apiGet } from "@/lib/api-server";
import type { PositionRow, StrategyInfo } from "@/lib/trade-types";
import { num, tone } from "@/lib/trade-types";
import { type Performance, Quality } from "./quality";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("history"))("title") };
}

type Props = { searchParams: Promise<Record<string, string | undefined>> };

function SideBadge({ side }: { side?: "long" | "short" }) {
  const short = side === "short";
  return (
    <span className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${short ? "bg-danger/12 text-danger" : "bg-teal/12 text-teal"}`}>
      {short ? "Short" : "Long"}
    </span>
  );
}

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
  const rows = trades.ok ? trades.data : [];
  const names = Object.fromEntries(
    (strategies.ok ? strategies.data : []).flatMap((s) => [[s.id, s.name], [`${s.id}.short`, `${s.name} · Short`]]),
  );
  const strategyName = (id: string) => names[id] ?? id;
  const rOf = (p: PositionRow) => {
    const pnl = num(p.pnl);
    const risk = num(p.initial_risk);
    return pnl === null || !risk ? null : pnl / risk;
  };
  const signed = (v: number | null) =>
    v === null ? "—" : `${v > 0 ? "+" : v < 0 ? "−" : "±"}${f.number(Math.abs(v), { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  const net = rows.reduce((a, p) => a + (num(p.pnl) ?? 0), 0);
  const wins = rows.filter((p) => (num(p.pnl) ?? 0) > 0).length;
  const sumR = rows.reduce((a, p) => a + (rOf(p) ?? 0), 0);
  const reason = (code: string | null) =>
    code === null ? "—" : t.has(`reasons.${code}`) ? t(`reasons.${code}`) : code.replaceAll("_", " ");
  const when = (iso: string | null) => (iso ? f.dateTime(new Date(iso), { dateStyle: "short", timeStyle: "short" }) : "—");

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h1 className="text-[26px] font-semibold tracking-[-0.02em] sm:text-[30px]">{t("title")}</h1>
        <a href={`/api/trades.csv${qs ? `?${qs}` : ""}`} className={buttonClass("secondary", "sm")} download>
          <Download className="size-4" />
          {t("csv")}
        </a>
      </div>

      {perf.ok && <Quality data={perf.data} />}

      <form className="flex flex-wrap items-end gap-2 card p-3">
        <Select name="symbol" defaultValue={sp.symbol ?? ""} aria-label={t("pair")} className="w-full sm:w-40">
          <option value="">{t("pair")}: {t("all")}</option>
          {(instruments.ok ? instruments.data : []).map((i) => (
            <option key={i.symbol} value={i.symbol}>
              {i.symbol}
            </option>
          ))}
        </Select>
        <Select name="strategy" defaultValue={sp.strategy ?? ""} aria-label={t("strategy")} className="w-full sm:w-48">
          <option value="">{t("strategy")}: {t("all")}</option>
          {(strategies.ok ? strategies.data : []).map((s) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </Select>
        <Input type="date" name="start" defaultValue={sp.start ?? ""} aria-label={t("from")} className="w-full sm:w-40" />
        <Input type="date" name="end" defaultValue={sp.end ?? ""} aria-label={t("to")} className="w-full sm:w-40" />
        <button type="submit" className={buttonClass("primary", "md")}>
          {t("filter")}
        </button>
      </form>

      {rows.length ? (
        <>
          <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div className="card flex flex-col gap-1 px-4 py-3">
              <dt className="text-[12px] text-text-2">{t("count")}</dt>
              <dd className="font-mono text-[18px] tabular">{rows.length}</dd>
            </div>
            <div className="card flex flex-col gap-1 px-4 py-3">
              <dt className="text-[12px] text-text-2">{t("net")}</dt>
              <dd className={`font-mono text-[18px] tabular ${tone(net)}`}>{signed(net)}</dd>
            </div>
            <div className="card flex flex-col gap-1 px-4 py-3">
              <dt className="text-[12px] text-text-2">{t("winsLosses")}</dt>
              <dd className="font-mono text-[18px] tabular">
                <span className="text-teal">{wins}</span>
                <span className="text-text-2"> / </span>
                <span className="text-danger">{rows.length - wins}</span>
              </dd>
            </div>
            <div className="card flex flex-col gap-1 px-4 py-3">
              <dt className="text-[12px] text-text-2">{t("sumR")}</dt>
              <dd className={`font-mono text-[18px] tabular ${tone(sumR)}`}>{signed(sumR)} R</dd>
            </div>
          </dl>

          <ul className="flex flex-col gap-3 md:hidden">
            {rows.map((p) => (
              <li key={p.id} className="card flex flex-col gap-3 p-4">
                <div className="flex items-center gap-3">
                  <CoinIcon symbol={p.symbol} />
                  <div className="flex min-w-0 flex-1 flex-col">
                    <span className="flex flex-wrap items-center gap-2 font-medium">
                      {p.symbol.replace("/USDT", "")}
                      <SideBadge side={p.side} />
                      <span className="text-[11px] text-text-2">{p.mode}</span>
                    </span>
                    <span className="truncate text-[12px] text-text-2">{strategyName(p.strategy)}</span>
                  </div>
                  <div className="flex flex-col items-end">
                    <span className={`font-mono text-[16px] tabular ${tone(num(p.pnl))}`}>{signed(num(p.pnl))}</span>
                    <span className={`font-mono text-[12px] tabular ${tone(rOf(p))}`}>{rOf(p) === null ? "—" : `${signed(rOf(p))} R`}</span>
                  </div>
                </div>
                <div className="flex flex-wrap justify-between gap-x-4 gap-y-1 text-[12px] text-text-2">
                  <span className="font-mono tabular">
                    {n(p.entry_price)} → {n(p.exit_price)}
                  </span>
                  <span>{reason(p.exit_reason)}</span>
                  <span className="font-mono tabular">{when(p.closed_at)}</span>
                </div>
              </li>
            ))}
          </ul>

          <div className="card hidden overflow-x-auto md:block">
            <table className="w-full text-sm">
              <thead className="text-left text-[12px] text-text-2">
                <tr className="border-b border-line">
                  <th className="px-3 py-2.5 font-medium">{t("date")}</th>
                  <th className="px-3 py-2.5 font-medium">{t("pair")}</th>
                  <th className="px-3 py-2.5 font-medium">{t("strategy")}</th>
                  <th className="px-3 py-2.5 text-right font-medium">{t("entry")}</th>
                  <th className="px-3 py-2.5 text-right font-medium">{t("exit")}</th>
                  <th className="hidden px-3 py-2.5 text-right font-medium lg:table-cell">{t("fees")}</th>
                  <th className="px-3 py-2.5 text-right font-medium">{t("pnl")}</th>
                  <th className="px-3 py-2.5 text-right font-medium">R</th>
                  <th className="px-3 py-2.5 font-medium">{t("reason")}</th>
                </tr>
              </thead>
              <tbody className="font-mono tabular">
                {rows.map((p) => (
                  <tr key={p.id} className="border-b border-line/70 last:border-0 hover:bg-white/[0.02]">
                    <td className="whitespace-nowrap px-3 py-2.5 text-text-2">{when(p.closed_at)}</td>
                    <td className="px-3 py-2.5 font-sans">
                      <span className="flex items-center gap-2 whitespace-nowrap font-medium">
                        <CoinIcon symbol={p.symbol} size={22} />
                        {p.symbol.replace("/USDT", "")}
                        <SideBadge side={p.side} />
                        <span className="text-[11px] font-normal text-text-2">{p.mode}</span>
                      </span>
                    </td>
                    <td className="px-3 py-2.5 font-sans text-text-2">{strategyName(p.strategy)}</td>
                    <td className="px-3 py-2.5 text-right">{n(p.entry_price)}</td>
                    <td className="px-3 py-2.5 text-right">{n(p.exit_price)}</td>
                    <td className="hidden px-3 py-2.5 text-right text-text-2 lg:table-cell">{n(p.fees)}</td>
                    <td className={`px-3 py-2.5 text-right ${tone(num(p.pnl))}`}>{signed(num(p.pnl))}</td>
                    <td className={`px-3 py-2.5 text-right ${tone(rOf(p))}`}>{rOf(p) === null ? "—" : signed(rOf(p))}</td>
                    <td className="px-3 py-2.5 font-sans text-text-2">{reason(p.exit_reason)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      ) : (
        <div className="card flex flex-col items-center gap-2 px-6 py-12 text-center">
          <History className="size-6 text-text-2" aria-hidden />
          <p className="text-[15px] font-medium">{t("none")}</p>
          {qs && (
            <Link href="/trades" className="text-[13px] text-primary hover:underline">
              {t("resetFilter")}
            </Link>
          )}
        </div>
      )}
    </div>
  );
}
