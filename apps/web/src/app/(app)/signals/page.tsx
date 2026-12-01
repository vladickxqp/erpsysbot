import { CheckCircle2, XCircle } from "lucide-react";
import type { Metadata } from "next";
import { getFormatter, getTranslations } from "next-intl/server";
import { Badge, Panel } from "@/components/ui/panel";
import { apiGet } from "@/lib/api-server";
import type { Signal } from "@/lib/trade-types";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("signals"))("title") };
}

type Stats = Record<string, { name: string; version: string; open: number; hit_take: number; hit_stop: number; expired: number; sum_r: number }>;
const STATUS_TONE = { open: "primary", hit_take: "teal", hit_stop: "danger", expired: "neutral" } as const;

export default async function SignalsPage() {
  const [signals, stats] = await Promise.all([apiGet<Signal[]>("/api/signals?limit=100"), apiGet<Stats>("/api/signals/stats")]);
  const t = await getTranslations("signals");
  const tr = await getTranslations("regimes");
  const f = await getFormatter();
  const n = (v: string | number) => f.number(Number(v), { maximumSignificantDigits: 7 });

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h1 className="text-2xl font-semibold">{t("title")}</h1>
        <Badge tone="warn">{t("candidate")}</Badge>
      </div>

      {stats.ok && (
        <Panel title={t("forward")}>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[560px] text-sm">
              <thead className="text-left text-[11px] uppercase tracking-[0.08em] text-text-2">
                <tr>
                  <th className="pb-2" />
                  <th className="pb-2 text-right">{t("statuses.open")}</th>
                  <th className="pb-2 text-right">{t("statuses.hit_take")}</th>
                  <th className="pb-2 text-right">{t("statuses.hit_stop")}</th>
                  <th className="pb-2 text-right">{t("statuses.expired")}</th>
                  <th className="pb-2 text-right">Σ R</th>
                </tr>
              </thead>
              <tbody className="font-mono tabular">
                {Object.entries(stats.data).map(([id, s]) => (
                  <tr key={id} className="border-t border-line">
                    <td className="py-2 font-sans">
                      {s.name} <span className="text-[11px] text-text-2">v{s.version}</span>
                    </td>
                    <td className="py-2 text-right">{s.open}</td>
                    <td className="py-2 text-right text-teal">{s.hit_take}</td>
                    <td className="py-2 text-right text-danger">{s.hit_stop}</td>
                    <td className="py-2 text-right">{s.expired}</td>
                    <td className={`py-2 text-right ${s.sum_r > 0 ? "text-teal" : s.sum_r < 0 ? "text-danger" : ""}`}>
                      {f.number(s.sum_r, { maximumFractionDigits: 2 })}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      )}

      {signals.ok && signals.data.length ? (
        <ul className="space-y-3">
          {signals.data.map((s) => (
            <li key={s.id} className="rounded-md border border-line bg-surface p-4">
              <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
                <span className="font-semibold">{s.symbol}</span>
                <Badge tone={s.direction === "short" ? "danger" : "teal"}>{s.direction === "short" ? "SHORT" : "LONG"}</Badge>
                <span className="text-sm text-text-2">
                  {s.strategy} v{s.strategy_version} · {s.timeframe}
                </span>
                <Badge tone={STATUS_TONE[s.status]}>{t(`statuses.${s.status}`)}</Badge>
                <span className="ml-auto font-mono text-[12px] text-text-2 tabular">
                  {f.dateTime(new Date(s.candle_time), { dateStyle: "short", timeStyle: "short" })}
                </span>
              </div>
              <dl className="mt-3 grid grid-cols-2 gap-2 font-mono text-sm tabular sm:grid-cols-5">
                <div>
                  <dt className="font-sans text-[11px] uppercase text-text-2">{t("entry")}</dt>
                  <dd>{n(s.entry)}</dd>
                </div>
                <div>
                  <dt className="font-sans text-[11px] uppercase text-text-2">{t("stop")}</dt>
                  <dd className="text-danger">{n(s.stop)}</dd>
                </div>
                <div>
                  <dt className="font-sans text-[11px] uppercase text-text-2">{t("take")}</dt>
                  <dd className="text-teal">{n(s.take)}</dd>
                </div>
                <div>
                  <dt className="font-sans text-[11px] uppercase text-text-2">{t("rr")}</dt>
                  <dd>{s.rr_after_costs}</dd>
                </div>
                <div>
                  <dt className="font-sans text-[11px] uppercase text-text-2">4h</dt>
                  <dd className="font-sans text-[13px]">
                    {tr(s.regime)} · {Math.round(s.regime_confidence * 100)} %
                  </dd>
                </div>
              </dl>
              <details className="mt-3">
                <summary className="cursor-pointer text-[13px] text-primary">{t("why")}</summary>
                <ul className="mt-2 grid gap-1 text-[13px] sm:grid-cols-2">
                  {s.checks.map((c) => (
                    <li key={c.name} className="flex items-center gap-2">
                      {c.ok ? <CheckCircle2 className="size-3.5 text-teal" /> : <XCircle className="size-3.5 text-danger" />}
                      <span>{c.name}</span>
                      <span className="ml-auto font-mono text-[12px] text-text-2">
                        {c.value === null ? "—" : f.number(c.value, { maximumSignificantDigits: 4 })} ({c.need})
                      </span>
                    </li>
                  ))}
                </ul>
              </details>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-text-2">{t("none")}</p>
      )}
    </div>
  );
}
