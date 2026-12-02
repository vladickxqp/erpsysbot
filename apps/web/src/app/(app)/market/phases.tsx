import { getFormatter, getTranslations } from "next-intl/server";

export type Phase = {
  symbol: string;
  state: string | null;
  since: string | null;
  history: { strategy: string; status: string; trades: number; net_profit: number; profit_factor: number | null }[];
};

const TREND_TONE: Record<string, string> = {
  bullish: "text-teal",
  bearish: "text-danger",
  sideways: "text-warn",
  uncertain: "text-text-2",
};

/** Market phase of every pair now, and which strategies earned money in this kind of trend before. */
export async function Phases({ rows, names }: { rows: Phase[]; names: Record<string, string> }) {
  const t = await getTranslations("phases");
  const tr = await getTranslations("regimes");
  const f = await getFormatter();
  const signed = (v: number) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${f.number(Math.abs(v), { maximumFractionDigits: 2 })}`;
  return (
    <section className="card flex flex-col gap-4 p-5 sm:p-7">
      <div className="flex max-w-3xl flex-col gap-1.5">
        <h2 className="text-[20px] font-semibold tracking-[-0.01em]">{t("title")}</h2>
        <p className="text-[13px] text-text-2">{t("intro")}</p>
      </div>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {rows.map((r) => {
          const [trend, vol] = (r.state ?? "uncertain/normal").split("/");
          return (
            <article key={r.symbol} className="flex flex-col gap-3 rounded-2xl border border-line bg-bg-2 p-4">
              <div className="flex items-baseline justify-between gap-2">
                <span className="font-mono font-semibold">{r.symbol.split("/")[0]}</span>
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
    </section>
  );
}
