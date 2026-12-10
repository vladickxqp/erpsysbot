import { getFormatter, getTranslations } from "next-intl/server";

export type Family = {
  strategy: string;
  coins: number;
  coins_oos_positive: number;
  oos_trades: number;
  in_sample_net: number;
  oos_net: number;
  oos_net_slippage_x2: number;
  oos_profit_factor: number | null;
  significance: number | null;
  robust: boolean;
  proven?: boolean;
  passes: number;
};

/** Every strategy side judged on all coins together: shows whether a good combination stands on a strategy
 *  that earns across the market, or stands alone (and may simply be luck among hundreds of tests). */
export async function Families({ rows, names }: { rows: Family[]; names: Record<string, string> }) {
  const t = await getTranslations("research.families");
  const f = await getFormatter();
  const signed = (v: number) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${f.number(Math.abs(v), { maximumFractionDigits: 1 })}`;
  const tone = (v: number) => (v > 0 ? "text-teal" : v < 0 ? "text-danger" : "text-text-2");
  return (
    <section className="card flex flex-col gap-4 p-6 sm:p-7">
      <div className="flex max-w-3xl flex-col gap-1.5">
        <h2 className="text-[20px] font-semibold tracking-[-0.01em]">{t("title")}</h2>
        <p className="text-[13px] text-text-2">{t("intro")}</p>
      </div>
      <div className="-mx-2 overflow-x-auto">
        <table className="w-full min-w-[640px] text-[13px]">
          <thead className="text-left text-[12px] text-text-2">
            <tr className="border-b border-line">
              <th className="px-2 py-2 font-medium">{t("strategy")}</th>
              <th className="px-2 py-2 text-right font-medium">{t("coins")}</th>
              <th className="px-2 py-2 text-right font-medium">{t("trades")}</th>
              <th className="px-2 py-2 text-right font-medium">{t("inSample")}</th>
              <th className="px-2 py-2 text-right font-medium">{t("unseen")}</th>
              <th className="px-2 py-2 text-right font-medium">{t("stress")}</th>
              <th className="px-2 py-2 text-right font-medium">PF</th>
              <th className="px-2 py-2 text-right font-medium">{t("significance")}</th>
              <th className="px-2 py-2 font-medium">{t("verdict")}</th>
            </tr>
          </thead>
          <tbody className="font-mono tabular">
            {rows.map((r) => (
              <tr key={r.strategy} className="border-b border-line/60 last:border-0">
                <td className="px-2 py-2.5 font-sans font-medium">{names[r.strategy] ?? r.strategy}</td>
                <td className="px-2 py-2.5 text-right">
                  {r.coins_oos_positive}/{r.coins}
                </td>
                <td className="px-2 py-2.5 text-right text-text-2">{r.oos_trades}</td>
                <td className={`px-2 py-2.5 text-right ${tone(r.in_sample_net)}`}>{signed(r.in_sample_net)}</td>
                <td className={`px-2 py-2.5 text-right ${tone(r.oos_net)}`}>{signed(r.oos_net)}</td>
                <td className={`px-2 py-2.5 text-right ${tone(r.oos_net_slippage_x2)}`}>{signed(r.oos_net_slippage_x2)}</td>
                <td className="px-2 py-2.5 text-right">{r.oos_profit_factor === null ? "—" : f.number(r.oos_profit_factor, { maximumFractionDigits: 2 })}</td>
                <td className="px-2 py-2.5 text-right">
                  {r.significance === null ? "—" : `${f.number(r.significance * 100, { maximumFractionDigits: 0 })} %`}
                </td>
                <td className="px-2 py-2.5 font-sans">
                  <span
                    className={`rounded-full px-2.5 py-1 text-[12px] ${r.proven ? "bg-primary/15 text-primary" : r.robust ? "bg-teal/12 text-teal" : "bg-white/[0.06] text-text-2"}`}
                  >
                    {t(r.proven ? "proven" : r.robust ? "robust" : "unproven")}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="max-w-3xl text-[12px] text-text-2">{t("legend")}</p>
    </section>
  );
}
