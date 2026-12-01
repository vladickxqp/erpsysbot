import { getFormatter, getTranslations } from "next-intl/server";

export type Decision = {
  time: string;
  strategy: string;
  symbol: string;
  from: string;
  to: string;
  reasons: string[];
  evidence: { score?: number; evaluation?: string | null; forward_signals?: number; forward_avg_r?: number | null };
};

const TONE: Record<string, string> = { demo: "text-teal", paper: "text-primary", paused: "text-warn", none: "text-text-2" };

/** The journal of the automatic strategy management: every change with its reasons. */
export async function Journal({ rows, names }: { rows: Decision[]; names: Record<string, string> }) {
  const t = await getTranslations("research.journal");
  const f = await getFormatter();
  return (
    <section className="card flex flex-col gap-4 p-6 sm:p-7">
      <div className="flex max-w-3xl flex-col gap-1.5">
        <h2 className="text-[20px] font-semibold tracking-[-0.01em]">{t("title")}</h2>
        <p className="text-[13px] text-text-2">{t("intro")}</p>
      </div>
      {rows.length === 0 ? (
        <p className="text-[13px] text-text-2">{t("empty")}</p>
      ) : (
        <ol className="flex flex-col divide-y divide-line/60">
          {rows.map((d) => (
            <li key={`${d.time}-${d.strategy}-${d.symbol}`} className="flex flex-wrap items-baseline gap-x-4 gap-y-1 py-2.5 text-[13px]">
              <time className="w-32 shrink-0 font-mono text-[12px] text-text-2" dateTime={d.time}>
                {f.dateTime(new Date(d.time), { dateStyle: "short", timeStyle: "short" })}
              </time>
              <span className="font-medium">
                {names[d.strategy] ?? d.strategy} <span className="font-mono text-text-2">{d.symbol.split("/")[0]}</span>
              </span>
              <span>
                <span className="text-text-2">{t(`stage.${d.from}`)}</span> → <span className={`font-medium ${TONE[d.to] ?? ""}`}>{t(`stage.${d.to}`)}</span>
              </span>
              <span className="text-text-2">{d.reasons.map((r) => (t.has(`reason.${r}`) ? t(`reason.${r}`) : r)).join(", ")}</span>
              {d.evidence.score != null && <span className="font-mono text-[12px] text-text-2">{Math.round(d.evidence.score)}/100</span>}
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
