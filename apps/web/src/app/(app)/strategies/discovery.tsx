import { getFormatter, getTranslations } from "next-intl/server";

type Numbers = { trades: number | null; net_profit: number | null; profit_factor: number | null };
export type Experiment = {
  id: string;
  created_at: string;
  strategy: string;
  strategy_name: string;
  symbol: string;
  params: Record<string, number>;
  status: string;
  reasons: string[];
  unseen_tested: boolean;
  score: number | null;
  base_score: number | null;
  in_sample: Numbers;
  out_of_sample: Numbers | null;
};
export type DiscoveryData = { counts: Record<string, number>; rows: Experiment[]; limits: { targets: number; variants: number } };

const TONE: Record<string, string> = {
  CANDIDATE: "text-teal",
  WATCH: "text-warn",
  REJECT: "text-danger",
  REJECTED_IN_SAMPLE: "text-text-2",
  ERROR: "text-danger",
};

/** The search for better settings: every tried variant with its verdict, rejected ones included. */
export async function Discovery({ data }: { data: DiscoveryData }) {
  const t = await getTranslations("research.discovery");
  const f = await getFormatter();
  const pf = (n: Numbers | null) =>
    n?.profit_factor == null ? "—" : `${f.number(n.profit_factor, { maximumFractionDigits: 2 })} · ${n.trades}`;
  const total = Object.values(data.counts).reduce((a, b) => a + b, 0);
  return (
    <section className="card flex flex-col gap-4 p-6 sm:p-7">
      <div className="flex max-w-3xl flex-col gap-1.5">
        <h2 className="text-[20px] font-semibold tracking-[-0.01em]">{t("title")}</h2>
        <p className="text-[13px] text-text-2">{t("intro", data.limits)}</p>
      </div>
      {total === 0 ? (
        <p className="text-[13px] text-text-2">{t("empty")}</p>
      ) : (
        <>
          <p className="flex flex-wrap gap-x-5 gap-y-1 text-[13px]">
            <span className="text-text-2">{t("total", { n: total })}</span>
            {Object.entries(data.counts).map(([status, n]) => (
              <span key={status} className={TONE[status] ?? ""}>
                {t.has(`status.${status}`) ? t(`status.${status}`) : status}: <span className="font-mono">{n}</span>
              </span>
            ))}
          </p>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-[13px]">
              <thead className="text-left text-[11px] uppercase tracking-[0.08em] text-text-2">
                <tr>
                  <th className="pb-2">{t("cols.combo")}</th>
                  <th className="pb-2">{t("cols.params")}</th>
                  <th className="pb-2 text-right">{t("cols.inSample")}</th>
                  <th className="pb-2 text-right">{t("cols.unseen")}</th>
                  <th className="pb-2 text-right">{t("cols.score")}</th>
                  <th className="pb-2 pl-4">{t("cols.verdict")}</th>
                </tr>
              </thead>
              <tbody>
                {data.rows.map((e) => (
                  <tr key={e.id} className="border-t border-line/60 align-top">
                    <td className="py-2 pr-3">
                      {e.strategy_name} <span className="font-mono text-text-2">{e.symbol.split("/")[0]}</span>
                    </td>
                    <td className="py-2 pr-3 font-mono text-[12px] text-text-2">
                      {Object.entries(e.params)
                        .map(([k, v]) => `${k}=${v}`)
                        .join(" ")}
                    </td>
                    <td className="py-2 text-right font-mono tabular">{pf(e.in_sample)}</td>
                    <td className="py-2 text-right font-mono tabular">{e.unseen_tested ? pf(e.out_of_sample) : "—"}</td>
                    <td className="py-2 text-right font-mono tabular">
                      {e.score == null ? "—" : `${Math.round(e.score)}${e.base_score == null ? "" : ` / ${Math.round(e.base_score)}`}`}
                    </td>
                    <td className="py-2 pl-4">
                      <span className={`font-medium ${TONE[e.status] ?? ""}`}>
                        {t.has(`status.${e.status}`) ? t(`status.${e.status}`) : e.status}
                      </span>
                      {e.reasons.length > 0 && (
                        <span className="block text-[12px] text-text-2">
                          {e.reasons.map((r) => (t.has(`reason.${r}`) ? t(`reason.${r}`) : r)).join(", ")}
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}
