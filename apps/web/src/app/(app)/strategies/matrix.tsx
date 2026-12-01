import { getTranslations } from "next-intl/server";
import type { RankingRow } from "./ranking";

const CELL = {
  PASS: "bg-teal/15 text-teal",
  WATCH: "bg-warn/15 text-warn",
  REJECT: "bg-danger/10 text-danger/80",
  ERROR: "bg-white/[0.04] text-text-2",
} as const;

/** Strategy × coin at a glance: score and verdict of the latest evaluation, and where the bot trades. */
export async function Matrix({ rows, names }: { rows: RankingRow[]; names: Record<string, string> }) {
  const t = await getTranslations("research");
  const coins = [...new Set(rows.map((r) => r.symbol))].sort();
  const strategies = [...new Set(rows.map((r) => r.strategy))];
  const cell = new Map(rows.map((r) => [`${r.strategy}|${r.symbol}`, r]));
  const best = (symbol: string) =>
    rows.filter((r) => r.symbol === symbol && r.status !== "ERROR").sort((a, b) => b.score - a.score)[0];
  return (
    <section className="card flex flex-col gap-4 p-6 sm:p-7">
      <div className="flex max-w-3xl flex-col gap-1.5">
        <h2 className="text-[20px] font-semibold tracking-[-0.01em]">{t("matrix.title")}</h2>
        <p className="text-[13px] text-text-2">{t("matrix.intro")}</p>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[560px] text-[13px]">
          <thead>
            <tr className="text-left text-[12px] text-text-2">
              <th className="pb-2 pr-3 font-medium" />
              {coins.map((c) => (
                <th key={c} className="pb-2 text-center font-mono font-medium">
                  {c.split("/")[0]}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {strategies.map((s) => (
              <tr key={s} className="border-t border-line/60">
                <td className="py-1.5 pr-3 font-medium">{names[s] ?? s}</td>
                {coins.map((c) => {
                  const r = cell.get(`${s}|${c}`);
                  return (
                    <td key={c} className="p-1 text-center">
                      {r ? (
                        <span
                          className={`block rounded-sm px-2 py-1.5 font-mono ${CELL[r.status]} ${r.stage === "demo" || r.stage === "paper" ? "ring-1 ring-primary" : ""}`}
                          title={`${t(`status.${r.status}`)}${r.stage !== "none" ? ` · ${t(`stage.${r.stage}`)}` : ""}`}
                        >
                          {Math.round(r.score)}
                          {r.stage === "demo" ? " ●" : r.stage === "paper" ? " ○" : ""}
                        </span>
                      ) : (
                        "—"
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
            <tr className="border-t border-line">
              <td className="py-2 pr-3 text-[12px] text-text-2">{t("matrix.best")}</td>
              {coins.map((c) => {
                const b = best(c);
                return (
                  <td key={c} className="py-2 text-center text-[12px] text-text-2">
                    {b && b.status === "PASS" ? (names[b.strategy] ?? b.strategy) : t("matrix.nothing")}
                  </td>
                );
              })}
            </tr>
          </tbody>
        </table>
      </div>
      <p className="text-[12px] text-text-2">{t("matrix.legend")}</p>
    </section>
  );
}
