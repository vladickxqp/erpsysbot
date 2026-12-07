import type { Metadata } from "next";
import { getFormatter, getTranslations } from "next-intl/server";
import { Badge, Panel } from "@/components/ui/panel";
import { apiGet } from "@/lib/api-server";
import type { Signal } from "@/lib/trade-types";
import { SignalList } from "./signal-list";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("signals"))("title") };
}

type Stats = Record<string, { name: string; version: string; open: number; hit_take: number; hit_stop: number; expired: number; sum_r: number }>;

export default async function SignalsPage() {
  const [signals, stats] = await Promise.all([apiGet<Signal[]>("/api/signals?limit=100"), apiGet<Stats>("/api/signals/stats")]);
  const t = await getTranslations("signals");
  const f = await getFormatter();

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h1 className="text-[26px] font-semibold tracking-[-0.02em] sm:text-[30px]">{t("title")}</h1>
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

      <SignalList signals={signals.ok ? signals.data : []} />
    </div>
  );
}
