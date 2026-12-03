import { getTranslations } from "next-intl/server";

export type Expectations = {
  combos: {
    strategy_id: string;
    symbol: string;
    tested_trades: number;
    win_rate: number;
    payoff: number;
    expected_r: number;
    own_trades: number;
    own_wins: number;
    own_r: number;
  }[];
  portfolio: {
    win_rate: number;
    expected_r: number;
    own_trades: number;
    own_wins: number;
    own_r: number;
    streak: number;
    streak_in_20: number;
    below_after_10: number;
    below_after_30: number;
  } | null;
};

const r = (v: number) => `${v > 0 ? "+" : ""}${v.toFixed(2)} R`;

/** Tested numbers of the traded combinations next to the bot's own closed trades. */
export async function ExpectationsPanel({ data, names }: { data: Expectations; names: Record<string, string> }) {
  const t = await getTranslations("botPage.expect");
  const p = data.portfolio;
  if (!p) return null;
  return (
    <section className="flex flex-col gap-4 rounded-2xl border border-line bg-surface p-4 sm:p-5">
      <h2 className="text-[17px] font-semibold">{t("title")}</h2>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {(
          [
            ["winRate", `${p.win_rate} %`],
            ["perTrade", r(p.expected_r)],
            ["streak", `${p.streak_in_20} %`],
            ["behind", `${p.below_after_10} % · ${p.below_after_30} %`],
          ] as const
        ).map(([key, value]) => (
          <div key={key} className="flex flex-col gap-0.5">
            <span className="text-[12px] text-text-2">{t(`k.${key}`, { n: p.streak })}</span>
            <span className="font-mono text-[18px] tabular">{value}</span>
          </div>
        ))}
      </div>
      <p className="text-[13px] text-text-2">
        {t("own", { n: p.own_trades, wins: p.own_wins, r: r(p.own_r) })}
      </p>
      <div className="-mx-4 overflow-x-auto px-4 sm:mx-0 sm:px-0">
        <table className="w-full min-w-[520px] text-[13px]">
          <thead className="text-left text-text-2">
            <tr>
              <th className="py-1.5 font-normal">{t("c.combo")}</th>
              <th className="py-1.5 text-right font-normal">{t("c.winRate")}</th>
              <th className="py-1.5 text-right font-normal">{t("c.payoff")}</th>
              <th className="py-1.5 text-right font-normal">{t("c.perTrade")}</th>
              <th className="py-1.5 text-right font-normal">{t("c.own")}</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line/60">
            {data.combos.map((c) => (
              <tr key={`${c.strategy_id}|${c.symbol}`}>
                <td className="py-2">
                  {names[c.strategy_id] ?? c.strategy_id} <span className="text-text-2">{c.symbol.replace("/USDT", "")}</span>
                </td>
                <td className="py-2 text-right font-mono tabular">{c.win_rate} %</td>
                <td className="py-2 text-right font-mono tabular">{c.payoff.toFixed(1)} : 1</td>
                <td className={`py-2 text-right font-mono tabular ${c.expected_r > 0 ? "text-teal" : "text-danger"}`}>
                  {r(c.expected_r)}
                </td>
                <td className="py-2 text-right font-mono tabular">
                  {c.own_trades ? `${c.own_wins}/${c.own_trades} · ${r(c.own_r)}` : "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
