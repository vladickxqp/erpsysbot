import { ChevronDown } from "lucide-react";
import { getFormatter, getTranslations } from "next-intl/server";
import { CoinIcon } from "@/components/ui/coin-icon";

export type Phase = {
  symbol: string;
  state: string | null;
  since: string | null;
  history: { strategy: string; status: string; trades: number; net_profit: number; profit_factor: number | null }[];
};

const TREND_DOT: Record<string, string> = {
  bullish: "bg-teal",
  bearish: "bg-danger",
  sideways: "bg-warn",
  uncertain: "bg-text-2",
};

const TREND_TONE: Record<string, string> = {
  bullish: "text-teal",
  bearish: "text-danger",
  sideways: "text-warn",
  uncertain: "text-text-2",
};

/** Market phase of every pair now, and which strategies earned money in this kind of trend before.
 *  Folded by default: the closed bar already shows each coin's trend as a coloured dot. */
export async function Phases({ rows, names }: { rows: Phase[]; names: Record<string, string> }) {
  const t = await getTranslations("phases");
  const tr = await getTranslations("regimes");
  const f = await getFormatter();
  const signed = (v: number) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${f.number(Math.abs(v), { maximumFractionDigits: 2 })}`;
  return (
    <details className="card group">
      <summary className="flex cursor-pointer list-none flex-wrap items-center gap-x-4 gap-y-2 p-5 sm:px-7 [&::-webkit-details-marker]:hidden">
        <h2 className="text-[17px] font-semibold tracking-[-0.01em]">{t("title")}</h2>
        <ul className="flex flex-1 flex-wrap gap-x-3 gap-y-1 text-[12px] text-text-2">
          {rows.map((r) => {
            const trend = (r.state ?? "uncertain").split("/")[0];
            return (
              <li key={r.symbol} className="flex items-center gap-1.5">
                <span className={`size-2 rounded-full ${TREND_DOT[trend] ?? "bg-text-2"}`} aria-hidden />
                <span className="font-mono">{r.symbol.split("/")[0]}</span>
                <span className="sr-only">{tr.has(`trend.${trend}`) ? tr(`trend.${trend}`) : trend}</span>
              </li>
            );
          })}
        </ul>
        <ChevronDown className="size-4 shrink-0 text-text-2 transition-transform group-open:rotate-180" aria-hidden />
      </summary>
      <div className="flex flex-col gap-4 px-5 pb-5 sm:px-7 sm:pb-7">
      <p className="max-w-3xl text-[13px] text-text-2">{t("intro")}</p>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {rows.map((r) => {
          const [trend, vol] = (r.state ?? "uncertain/normal").split("/");
          return (
            <article key={r.symbol} className="flex flex-col gap-3 rounded-2xl border border-line bg-bg-2 p-4">
              <div className="flex items-baseline justify-between gap-2">
                <span className="flex items-center gap-2 font-mono font-semibold">
                  <CoinIcon symbol={r.symbol} size={22} />
                  {r.symbol.split("/")[0]}
                </span>
                {r.since && (
                  <span className="text-[11px] text-text-2">
                    {t("since", { date: f.dateTime(new Date(r.since), { dateStyle: "short", timeStyle: "short" }) })}
                  </span>
                )}
              </div>
              <p className="text-[14px]">
                <span className={`font-semibold ${TREND_TONE[trend] ?? ""}`}>{tr.has(`trend.${trend}`) ? tr(`trend.${trend}`) : trend}</span>
                <span className="text-text-2"> · {tr.has(`vol.${vol}`) ? tr(`vol.${vol}`) : vol}</span>
              </p>
              {r.history.length > 0 ? (
                <ul className="flex flex-col gap-1 text-[12px]">
                  <li className="text-text-2">{t("history")}</li>
                  {r.history.map((h) => (
                    <li key={h.strategy} className="flex justify-between gap-2">
                      <span className="truncate">{names[h.strategy] ?? h.strategy}</span>
                      <span className={`shrink-0 font-mono ${h.net_profit > 0 ? "text-teal" : "text-danger"}`}>
                        {signed(h.net_profit)} · {h.trades}
                      </span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-[12px] text-text-2">{t("noHistory")}</p>
              )}
            </article>
          );
        })}
      </div>
      <p className="text-[12px] text-text-2">{t("legend")}</p>
      </div>
    </details>
  );
}
