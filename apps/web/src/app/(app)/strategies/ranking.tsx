import { getFormatter, getTranslations } from "next-intl/server";
import { ResearchRun } from "./research-run";

type Metrics = { trades: number; net_profit: number; profit_factor: number | null; max_drawdown_pct: number; win_rate: number | null } | null;
export type RankingRow = {
  strategy: string;
  symbol: string;
  score: number;
  status: "PASS" | "WATCH" | "REJECT" | "ERROR";
  deployed: string | null;
  in_sample: Metrics;
  out_of_sample: Metrics;
  by_regime: Record<string, { trades: number; net_profit: number }>;
  quality: { reasons: string[]; significance: number | null } | null;
  stress?: { costs_x2: { net_profit: number; survives: boolean } } | null;
  walk_forward?: { positive: number; of: number } | null;
  stage: "none" | "paper" | "demo" | "paused";
};
export type Ranking = { running: boolean; evaluated_at: string | null; rows: RankingRow[] };

const STATUS = {
  PASS: "bg-teal/10 text-teal",
  WATCH: "bg-warn/10 text-warn",
  REJECT: "bg-danger/10 text-danger",
  ERROR: "bg-white/[0.06] text-text-2",
} as const;

/** Every strategy on every pair, measured the same way: Quality Score, verdict and the numbers behind it. */
export async function RankingTable({ data, names, isAdmin }: { data: Ranking; names: Record<string, string>; isAdmin: boolean }) {
  const t = await getTranslations("research");
  const tr = await getTranslations("regimes");
  const f = await getFormatter();
  const num = (v: number | null | undefined, d = 2) => (v == null ? "—" : f.number(v, { minimumFractionDigits: d, maximumFractionDigits: d }));
  const signed = (v: number | null | undefined) => (v == null ? "—" : `${v > 0 ? "+" : v < 0 ? "−" : ""}${num(Math.abs(v))}`);
  const bestRegime = (r: RankingRow) => {
    const top = Object.entries(r.by_regime).filter(([, v]) => v.trades >= 5).sort((a, b) => b[1].net_profit - a[1].net_profit)[0];
    return top && top[1].net_profit > 0 ? (tr.has(top[0]) ? tr(top[0]) : top[0]) : "—";
  };
  return (
    <section className="card flex flex-col gap-5 p-6 sm:p-7">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex max-w-3xl flex-col gap-1.5">
          <h2 className="text-[20px] font-semibold tracking-[-0.01em]">{t("title")}</h2>
          <p className="text-[13px] text-text-2">{t("intro")}</p>
          <p className="text-[12px] text-text-2">
            {data.evaluated_at ? t("evaluated", { time: f.dateTime(new Date(data.evaluated_at), { dateStyle: "medium", timeStyle: "short" }) }) : t("never")}
            {data.running ? ` · ${t("running")}` : ""}
          </p>
        </div>
        {isAdmin && <ResearchRun running={data.running} />}
      </div>
      {data.rows.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[920px] text-[13px]">
            <thead>
              <tr className="border-b border-line text-left text-[12px] text-text-2">
                <th className="py-2 pr-3 font-medium">{t("col.strategy")}</th>
                <th className="py-2 pr-3 font-medium">{t("col.score")}</th>
                <th className="py-2 pr-3 font-medium">{t("col.status")}</th>
                <th className="py-2 pr-3 text-right font-medium">{t("col.oos")}</th>
                <th className="py-2 pr-3 text-right font-medium">{t("col.is")}</th>
                <th className="py-2 pr-3 text-right font-medium">{t("col.dd")}</th>
                <th className="py-2 pr-3 text-right font-medium">{t("col.stress")}</th>
                <th className="py-2 pr-3 text-right font-medium">{t("col.wf")}</th>
                <th className="py-2 pr-3 font-medium">{t("col.regime")}</th>
                <th className="py-2 font-medium">{t("col.why")}</th>
              </tr>
            </thead>
            <tbody>
              {data.rows.map((r) => (
                <tr key={`${r.strategy}-${r.symbol}`} className="border-b border-line/60 align-top last:border-0">
                  <td className="py-2.5 pr-3">
                    <span className="font-medium">{names[r.strategy] ?? r.strategy}</span>
                    <span className="ml-2 font-mono text-text-2">{r.symbol.split("/")[0]}</span>
                    {r.deployed && <span className="ml-2 rounded-full bg-primary/10 px-2 py-0.5 text-[11px] font-medium uppercase text-primary">{r.deployed}</span>}
                  </td>
                  <td className="py-2.5 pr-3">
                    <div className="flex items-center gap-2">
                      <span className="w-7 font-mono">{num(r.score, 0)}</span>
                      <span className="h-1.5 w-20 overflow-hidden rounded-full bg-white/[0.07]" aria-hidden>
                        <span className={`block h-full rounded-full ${r.score >= 60 ? "bg-teal" : r.score >= 40 ? "bg-primary" : "bg-danger"}`} style={{ width: `${r.score}%` }} />
                      </span>
                    </div>
                  </td>
                  <td className="py-2.5 pr-3">
                    <span className={`rounded-full px-2.5 py-0.5 text-[12px] font-medium ${STATUS[r.status]}`}>{t(`status.${r.status}`)}</span>
                    {r.stage !== "none" && <span className="mt-1 block text-[11px] text-text-2">{t(`stage.${r.stage}`)}</span>}
                  </td>
                  <td className="py-2.5 pr-3 text-right font-mono">
                    {r.out_of_sample ? `${signed(r.out_of_sample.net_profit)} · PF ${num(r.out_of_sample.profit_factor)} · ${r.out_of_sample.trades}` : "—"}
                  </td>
                  <td className="py-2.5 pr-3 text-right font-mono text-text-2">
                    {r.in_sample ? `${signed(r.in_sample.net_profit)} · PF ${num(r.in_sample.profit_factor)} · ${r.in_sample.trades}` : "—"}
                  </td>
                  <td className="py-2.5 pr-3 text-right font-mono">{r.out_of_sample ? `${num(r.out_of_sample.max_drawdown_pct, 1)} %` : "—"}</td>
                  <td className={`py-2.5 pr-3 text-right font-mono ${r.stress ? (r.stress.costs_x2.survives ? "text-teal" : "text-danger") : ""}`}>
                    {r.stress ? signed(r.stress.costs_x2.net_profit) : "—"}
                  </td>
                  <td className="py-2.5 pr-3 text-right font-mono">{r.walk_forward ? `${r.walk_forward.positive}/${r.walk_forward.of}` : "—"}</td>
                  <td className="py-2.5 pr-3 text-text-2">{bestRegime(r)}</td>
                  <td className="py-2.5 text-text-2">
                    {(r.quality?.reasons ?? []).map((x) => (t.has(`reason.${x}`) ? t(`reason.${x}`) : x)).join(", ") || (r.status === "PASS" ? t("reason.none") : "—")}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="text-[12px] text-text-2">{t("legend")}</p>
    </section>
  );
}
