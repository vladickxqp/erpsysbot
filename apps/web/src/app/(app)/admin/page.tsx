import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getFormatter, getTranslations } from "next-intl/server";
import { Badge, Panel } from "@/components/ui/panel";
import { Stat } from "@/components/ui/stat";
import { apiGet } from "@/lib/api-server";
import { AutoRefresh } from "./auto-refresh";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("adminPage"))("title") };
}

type System = {
  now: string;
  database: string;
  worker: { last_beat: string | null; alive: boolean; info: { jobs_done?: number } };
  queue: { due: number; oldest_due: string | null; last_24h: Record<string, Record<string, number>> };
  failures: { kind: string; status: string; error: string; at: string }[];
  market_data: { symbol: string; timeframe: string; last_candle: string | null; last_sync: string; error: string | null; fresh: boolean }[];
  users: number;
  bots_running: number;
  telegram: boolean;
  exchange: string;
  audit: { action: string; target: string | null; at: string }[];
};

const STATUSES = ["queued", "running", "done", "failed"] as const;

export default async function AdminPage() {
  const r = await apiGet<System>("/api/admin/system");
  if (!r.ok) {
    if (r.status === 403) notFound();
    throw new Error(r.code);
  }
  const s = r.data;
  const t = await getTranslations("adminPage");
  const f = await getFormatter();
  const time = (v: string | null) => (v ? f.dateTime(new Date(v), { dateStyle: "short", timeStyle: "medium" }) : "–");
  const rel = (v: string | null) => (v ? f.relativeTime(new Date(v), new Date(s.now)) : "–");

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h1 className="text-[26px] font-semibold tracking-[-0.02em] sm:text-[30px]">{t("title")}</h1>
        <AutoRefresh label={t("refresh")} />
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Panel>
          <Stat
            label={t("worker")}
            value={<Badge tone={s.worker.alive ? "teal" : "danger"}>{s.worker.alive ? t("alive") : t("dead")}</Badge>}
            sub={
              <>
                {t("lastBeat", { time: rel(s.worker.last_beat) })}
                {s.worker.info.jobs_done != null && <> · {t("jobsDone", { n: s.worker.info.jobs_done })}</>}
              </>
            }
          />
        </Panel>
        <Panel>
          <Stat label={t("queue")} value={t("due", { n: s.queue.due })} sub={s.queue.oldest_due ? t("oldest", { time: rel(s.queue.oldest_due) }) : undefined} />
        </Panel>
        <Panel>
          <Stat label={t("database")} value={<Badge tone="teal">{s.database}</Badge>} sub={`${t("exchange")}: ${s.exchange}`} />
        </Panel>
        <Panel>
          <Stat
            label={t("users")}
            value={s.users}
            sub={
              <>
                {t("botsRunning")}: {s.bots_running} · {t("telegram")}: {s.telegram ? t("configured") : t("notConfigured")}
              </>
            }
          />
        </Panel>
      </div>

      <Panel title={t("data")}>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[620px] text-sm">
            <thead className="text-left text-[11px] uppercase tracking-[0.08em] text-text-2">
              <tr>
                <th className="pb-2">{t("series")}</th>
                <th className="pb-2">{t("lastCandle")}</th>
                <th className="pb-2">{t("lastSync")}</th>
                <th className="pb-2" />
              </tr>
            </thead>
            <tbody className="font-mono tabular">
              {s.market_data.map((m) => (
                <tr key={`${m.symbol}-${m.timeframe}`} className="border-t border-line">
                  <td className="py-2">
                    {m.symbol} <span className="text-text-2">{m.timeframe}</span>
                  </td>
                  <td className="py-2">{time(m.last_candle)}</td>
                  <td className="py-2">{rel(m.last_sync)}</td>
                  <td className="py-2 text-right font-sans">
                    {m.error ? (
                      <span className="text-[12px] text-danger" title={m.error}>
                        {m.error.slice(0, 60)}
                      </span>
                    ) : (
                      <Badge tone={m.fresh ? "teal" : "warn"}>{m.fresh ? t("fresh") : t("stale")}</Badge>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>

      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title={t("jobs24")}>
          <table className="w-full text-sm">
            <thead className="text-left text-[11px] uppercase tracking-[0.08em] text-text-2">
              <tr>
                <th className="pb-2">{t("kind")}</th>
                {STATUSES.map((st) => (
                  <th key={st} className="pb-2 text-right">
                    {st}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="font-mono tabular">
              {Object.entries(s.queue.last_24h).map(([kind, c]) => (
                <tr key={kind} className="border-t border-line">
                  <td className="py-2">{kind}</td>
                  {STATUSES.map((st) => (
                    <td key={st} className={`py-2 text-right ${st === "failed" && c[st] ? "text-danger" : ""}`}>
                      {c[st] ?? 0}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
        <Panel title={t("failures")}>
          {s.failures.length === 0 ? (
            <p className="text-sm text-text-2">{t("none")}</p>
          ) : (
            <ul className="space-y-2 text-sm">
              {s.failures.map((x, i) => (
                <li key={`${x.at}-${i}`} className="border-t border-line pt-2 first:border-0 first:pt-0">
                  <div className="flex justify-between gap-3 font-mono text-[12px]">
                    <span>{x.kind}</span>
                    <span className="text-text-2">{time(x.at)}</span>
                  </div>
                  <p className="mt-1 break-words font-mono text-[12px] text-danger">{x.error}</p>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>

      <Panel title={t("audit")}>
        <ul className="space-y-1 font-mono text-[12px]">
          {s.audit.map((a, i) => (
            <li key={`${a.at}-${i}`} className="flex gap-4">
              <span className="text-text-2">{time(a.at)}</span>
              <span>{a.action}</span>
              {a.target && <span className="text-text-2">{a.target}</span>}
            </li>
          ))}
        </ul>
      </Panel>
    </div>
  );
}
