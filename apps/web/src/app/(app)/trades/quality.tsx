import { getFormatter, getTranslations } from "next-intl/server";

export type Performance = {
  trades: number;
  expectancy_r: number | null;
  win_rate: number | null;
  profit_factor: number | null;
  fee_share_of_gross: number | null;
  slippage_pct_avg: number | null;
  mfe_r_avg: number | null;
  mae_r_avg: number | null;
  winners_kept_of_mfe: number | null;
  sortino: number | null;
  days_in_drawdown: number;
  longest_drawdown_days: number;
  targets: { expectancy_r: number; fee_share_of_gross: number; sortino: number; longest_drawdown_days: number };
};

/** Health of the trading on closed trades: expectancy in R, costs, excursions and time below the last high. */
export async function Quality({ data }: { data: Performance }) {
  const t = await getTranslations("performance");
  const f = await getFormatter();
  const num = (v: number | null, d = 2, sign = false) =>
    v === null ? "—" : `${sign && v > 0 ? "+" : ""}${f.number(v, { minimumFractionDigits: d, maximumFractionDigits: d })}`;
  const good = (ok: boolean | null) => (ok === null ? "" : ok ? "text-teal" : "text-warn");
  const tg = data.targets;
  const cells: { label: string; value: string; target?: string; ok: boolean | null }[] = [
    { label: t("m.trades"), value: String(data.trades), ok: null },
    {
      label: t("m.expectancy"),
      value: data.expectancy_r === null ? "—" : `${num(data.expectancy_r, 2, true)} R`,
      target: `> +${tg.expectancy_r} R`,
      ok: data.expectancy_r === null ? null : data.expectancy_r > tg.expectancy_r,
    },
    { label: t("m.pf"), value: num(data.profit_factor), ok: data.profit_factor === null ? null : data.profit_factor > 1 },
    { label: t("m.win"), value: data.win_rate === null ? "—" : `${num(data.win_rate, 0)} %`, ok: null },
    {
      label: t("m.fees"),
      value: data.fee_share_of_gross === null ? "—" : `${num(data.fee_share_of_gross, 0)} %`,
      target: `< ${tg.fee_share_of_gross} %`,
      ok: data.fee_share_of_gross === null ? null : data.fee_share_of_gross < tg.fee_share_of_gross,
    },
    { label: t("m.slip"), value: data.slippage_pct_avg === null ? "—" : `${num(data.slippage_pct_avg, 3, true)} %`, ok: null },
    { label: t("m.mfe"), value: `${num(data.mfe_r_avg, 2, true)} / ${num(data.mae_r_avg, 2, true)} R`, ok: null },
    {
      label: t("m.kept"),
      value: data.winners_kept_of_mfe === null ? "—" : `${num(data.winners_kept_of_mfe * 100, 0)} %`,
      ok: null,
    },
    {
      label: t("m.sortino"),
      value: num(data.sortino),
      target: `> ${tg.sortino}`,
      ok: data.sortino === null ? null : data.sortino > tg.sortino,
    },
    {
      label: t("m.dd"),
      value: `${num(data.days_in_drawdown, 0)} (${num(data.longest_drawdown_days, 0)})`,
      target: `≤ ${tg.longest_drawdown_days}`,
      ok: data.trades ? data.longest_drawdown_days <= tg.longest_drawdown_days : null,
    },
  ];
  return (
    <section className="card flex flex-col gap-4 p-5 sm:p-7">
      <div className="flex max-w-3xl flex-col gap-1.5">
        <h2 className="text-[20px] font-semibold tracking-[-0.01em]">{t("title")}</h2>
        <p className="text-[13px] text-text-2">{t("intro")}</p>
      </div>
      {data.trades === 0 ? (
        <p className="text-[13px] text-text-2">{t("empty")}</p>
      ) : (
        <dl className="grid grid-cols-2 gap-x-5 gap-y-4 sm:grid-cols-3 lg:grid-cols-5">
          {cells.map((c) => (
            <div key={c.label} className="flex flex-col gap-1">
              <dt className="text-[12px] text-text-2">{c.label}</dt>
              <dd className={`font-mono text-[18px] tabular ${good(c.ok)}`}>{c.value}</dd>
              {c.target && <dd className="text-[11px] text-text-2">{t("target", { v: c.target })}</dd>}
            </div>
          ))}
        </dl>
      )}
    </section>
  );
}
