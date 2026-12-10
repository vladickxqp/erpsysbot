import { CircleCheck, CircleMinus, CircleX, FlaskConical } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { getFormatter, getTranslations } from "next-intl/server";
import { apiGet } from "@/lib/api-server";
import type { Me } from "@/lib/api-types";
import type { StrategyInfo } from "@/lib/trade-types";
import { Discovery, type DiscoveryData } from "./discovery";
import { Families, type Family } from "./families";
import { type Decision, Journal } from "./journal";
import { Matrix } from "./matrix";
import { type Ranking, RankingTable } from "./ranking";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("strategiesPage"))("title") };
}

type Stats = Record<string, { open: number; hit_take: number; hit_stop: number; expired: number; sum_r: number }>;

const VERDICT = {
  candidate: { cls: "bg-teal/10 text-teal", Icon: CircleCheck },
  insufficient: { cls: "bg-warn/10 text-warn", Icon: CircleMinus },
  rejected: { cls: "bg-danger/10 text-danger", Icon: CircleX },
  untested: { cls: "bg-white/[0.06] text-text-2", Icon: CircleMinus },
} as const;

const ORDER = ["candidate", "insufficient", "rejected", "untested"];

export default async function StrategiesPage() {
  const [strategies, stats, bot, ranking, me, decisions, discovery, families] = await Promise.all([
    apiGet<StrategyInfo[]>("/api/strategies"),
    apiGet<Stats>("/api/signals/stats"),
    apiGet<{ strategies: string[] }>("/api/bot"),
    apiGet<Ranking>("/api/research/ranking"),
    apiGet<Me>("/api/me"),
    apiGet<Decision[]>("/api/research/decisions"),
    apiGet<DiscoveryData>("/api/research/discovery"),
    apiGet<Family[]>("/api/research/families"),
  ]);
  const t = await getTranslations("strategiesPage");
  const tr = await getTranslations("regimes");
  const f = await getFormatter();
  const list = (strategies.ok ? strategies.data : []).sort(
    (a, b) => ORDER.indexOf(a.assessment?.verdict ?? "untested") - ORDER.indexOf(b.assessment?.verdict ?? "untested"),
  );
  const active = new Set(bot.ok ? bot.data.strategies : []);
  // research ids of short sides end in ".short"
  const names = Object.fromEntries(list.flatMap((s) => [[s.id, s.name], [`${s.id}.short`, `${s.name} · Short`]]));
  const signed = (v: number) => `${v > 0 ? "+" : v < 0 ? "−" : "±"}${f.number(Math.abs(v), { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

  return (
    <div className="space-y-5">
      <header className="flex flex-col gap-2">
        <h1 className="text-[26px] font-semibold tracking-[-0.02em] sm:text-[30px]">{t("title")}</h1>
        <p className="max-w-3xl text-[14px] text-text-2">{t("bar")}</p>
      </header>

      {ranking.ok && ranking.data.rows.length > 0 && (
        <Matrix rows={ranking.data.rows} names={names} />
      )}
      {ranking.ok && (
        <RankingTable
          data={ranking.data}
          names={names}
          isAdmin={me.ok && me.data.is_admin}
        />
      )}
      {families.ok && families.data.length > 0 && <Families rows={families.data} names={names} />}
      {decisions.ok && <Journal rows={decisions.data} names={names} />}
      {discovery.ok && <Discovery data={discovery.data} />}

      {list.map((s) => {
        const a = s.assessment;
        const verdict = (a?.verdict ?? "untested") as keyof typeof VERDICT;
        const V = VERDICT[verdict];
        const live = stats.ok ? stats.data[s.id] : undefined;
        const resolved = live ? live.hit_take + live.hit_stop + live.expired : 0;
        return (
          <article key={s.id} className={`card flex flex-col gap-6 p-6 sm:p-7 ${verdict === "candidate" ? "border-teal/25" : ""}`}>
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div className="flex flex-col gap-1.5">
                <div className="flex flex-wrap items-center gap-2.5">
                  <h2 className="text-[20px] font-semibold tracking-[-0.01em]">{s.name}</h2>
                  <span className="text-[12px] text-text-2">v{s.version}</span>
                  {active.has(s.id) && <span className="rounded-full bg-primary/10 px-2.5 py-0.5 text-[12px] font-medium text-primary">{t("inBot")}</span>}
                </div>
                <p className="max-w-2xl text-[14px] text-text-2">{t.has(`idea.${s.id}`) ? t(`idea.${s.id}`) : s.description}</p>
              </div>
              <span className={`inline-flex h-8 items-center gap-2 rounded-full px-3.5 text-[13px] font-medium ${V.cls}`}>
                <V.Icon className="size-4" aria-hidden />
                {t(`verdict.${verdict}`)}
              </span>
            </div>

            <div className="grid gap-4 lg:grid-cols-[1.1fr_1fr]">
              <div className="flex flex-col gap-4">
                {a?.scores && (
                  <dl className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-4">
                    {Object.entries(a.scores).map(([k, v]) => (
                      <div key={k} className="flex flex-col gap-2">
                        <dt className="text-[12px] text-text-2">{t(`score.${k}`)}</dt>
                        <dd className="flex gap-1" aria-label={`${v} / 5`}>
                          {[0, 1, 2, 3, 4].map((i) => (
                            <span key={i} className={`h-1.5 flex-1 rounded-full ${i < v ? (v >= 4 ? "bg-teal" : v >= 2 ? "bg-primary" : "bg-danger") : "bg-white/[0.07]"}`} />
                          ))}
                        </dd>
                      </div>
                    ))}
                  </dl>
                )}
                <div className="grid gap-3 sm:grid-cols-2">
                  <div className="rounded-2xl border border-line bg-bg-2 p-4">
                    <p className="mb-2 text-[12px] font-medium text-teal">{t("pros")}</p>
                    <ul className="flex list-disc flex-col gap-1.5 pl-4 text-[13px]">
                      {(t.raw(`prosList.${s.id}`) as string[]).map((x) => (
                        <li key={x}>{x}</li>
                      ))}
                    </ul>
                  </div>
                  <div className="rounded-2xl border border-line bg-bg-2 p-4">
                    <p className="mb-2 text-[12px] font-medium text-danger">{t("cons")}</p>
                    <ul className="flex list-disc flex-col gap-1.5 pl-4 text-[13px]">
                      {(t.raw(`consList.${s.id}`) as string[]).map((x) => (
                        <li key={x}>{x}</li>
                      ))}
                    </ul>
                  </div>
                </div>
                <p className="text-[12px] text-text-2">
                  {t("bestIn")}: {s.regimes.map((r) => tr(r)).join(", ")} · {s.timeframes.join(" / ")}
                </p>
              </div>

              <div className="flex flex-col gap-3">
                {a?.all_pairs && (
                  <div className="rounded-2xl border border-line p-4">
                    <p className="mb-3 text-[12px] text-text-2">{t("allPairs")}</p>
                    <dl className="grid grid-cols-2 gap-3">
                      {(["in_sample", "out_of_sample"] as const).map((k) => (
                        <div key={k} className="flex flex-col gap-1">
                          <dt className="text-[12px] text-text-2">{t(k)}</dt>
                          <dd className={`font-mono text-[18px] tabular ${a.all_pairs![k].net >= 0 ? "text-teal" : "text-danger"}`}>
                            {signed(a.all_pairs![k].net)} USDT
                          </dd>
                          <dd className="text-[12px] text-text-2">{t("tradesN", { n: a.all_pairs![k].trades })}</dd>
                        </div>
                      ))}
                    </dl>
                  </div>
                )}
                {a?.best && (
                  <div className="rounded-2xl border border-teal/25 bg-teal/[0.04] p-4">
                    <p className="mb-3 text-[12px] text-teal">{t("bestPair", { symbol: a.best.symbol })}</p>
                    <dl className="grid grid-cols-2 gap-3">
                      {(["in_sample", "out_of_sample"] as const).map((k) => (
                        <div key={k} className="flex flex-col gap-1">
                          <dt className="text-[12px] text-text-2">{t(k)}</dt>
                          <dd className="font-mono text-[18px] text-teal tabular">{signed(a.best![k].net)} USDT</dd>
                          <dd className="text-[12px] text-text-2">
                            {t("tradesN", { n: a.best![k].trades })} · PF {f.number(a.best![k].profit_factor, { maximumFractionDigits: 2 })}
                          </dd>
                        </div>
                      ))}
                    </dl>
                    <p className="mt-3 text-[12px] text-text-2">
                      {t("robust", { positive: a.best.robustness.positive, variants: a.best.robustness.variants })}
                    </p>
                  </div>
                )}
                <div className="rounded-2xl border border-line p-4">
                  <p className="mb-2 text-[12px] text-text-2">{t("forward")}</p>
                  {resolved || live?.open ? (
                    <p className="text-[13px]">
                      {t("forwardStats", { take: live!.hit_take, stop: live!.hit_stop, expired: live!.expired, open: live!.open })} ·{" "}
                      <span className={`font-mono tabular ${live!.sum_r >= 0 ? "text-teal" : "text-danger"}`}>
                        {live!.sum_r >= 0 ? "+" : ""}
                        {f.number(live!.sum_r, { maximumFractionDigits: 1 })} R
                      </span>
                    </p>
                  ) : (
                    <p className="text-[13px] text-text-2">{t("forwardNone")}</p>
                  )}
                </div>
                <Link href="/backtest" className="inline-flex items-center gap-2 self-start text-[13px] text-primary hover:text-[#f0cd8a]">
                  <FlaskConical className="size-4" aria-hidden />
                  {t("runBacktest")}
                </Link>
              </div>
            </div>
          </article>
        );
      })}
      <p className="px-1 text-[12px] text-text-2/80">{t("source")}</p>
    </div>
  );
}
