import { Activity, Bot, ShieldAlert, Wallet } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { getFormatter, getTranslations } from "next-intl/server";
import { buttonClass } from "@/components/ui/button";
import { Badge, Panel } from "@/components/ui/panel";
import { FearGreed, type Sentiment } from "@/components/fear-greed";
import { Stat } from "@/components/ui/stat";
import { apiGet } from "@/lib/api-server";
import type { Me } from "@/lib/api-types";
import { type Dashboard, num, tone } from "@/lib/trade-types";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("nav"))("home") };
}

const STATUS_TONE = { RUNNING: "teal", PAUSED: "warn", STOPPED: "neutral", STARTING: "primary", ERROR: "danger", RISK_LOCKED: "danger" } as const;

export default async function DashboardPage() {
  const [me, dash, sentiment] = await Promise.all([
    apiGet<Me>("/api/me"),
    apiGet<Dashboard>("/api/dashboard"),
    apiGet<Sentiment>("/api/market/sentiment"),
  ]);
  const t = await getTranslations("home");
  const td = await getTranslations("dash");
  const tb = await getTranslations("botPage");
  const th = await getTranslations("history");
  const ts = await getTranslations("signals");
  const f = await getFormatter();
  const d = dash.ok ? dash.data : null;
  const money = (v: string | number | null | undefined) => {
    const n = num(v);
    return n === null ? "—" : `${f.number(n, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ${d?.currency ?? ""}`;
  };
  const pct = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `${f.number(v, { maximumFractionDigits: 2 })} %`);

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="font-mono text-[12px] uppercase tracking-[0.2em] text-primary/80">VEKTOR</p>
          <h1 className="mt-1 text-2xl font-semibold sm:text-[28px]">{t("welcome", { name: me.ok ? me.data.profile.display_name : "" })}</h1>
        </div>
        {d && (
          <div className="flex items-center gap-2">
            <Badge tone={STATUS_TONE[d.status]}>{tb(`statuses.${d.status}`)}</Badge>
            <span className="text-[12px] text-text-2">{td("paper")}</span>
          </div>
        )}
      </header>

      <div className="flex items-start gap-3 rounded-md border border-warn/30 bg-warn/5 p-3 text-sm">
        <ShieldAlert className="mt-0.5 size-4 shrink-0 text-warn" aria-hidden />
        <p>{t("riskText")}</p>
      </div>

      {d && (
        <>
          <section className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
            <Stat label={td("equity")} value={money(d.equity)} />
            <Stat label={td("cash")} value={money(d.cash)} />
            <Stat label={td("return")} value={pct(d.return_pct)} className={tone(d.return_pct)} />
            <Stat label={td("today")} value={money(d.pnl_today)} className={tone(num(d.pnl_today))} />
            <Stat label={td("month")} value={money(d.pnl_month)} className={tone(num(d.pnl_month))} />
            <Stat label={td("drawdown")} value={pct(d.drawdown_pct)} className={d.drawdown_pct > 0 ? "text-warn" : ""} />
            <Stat label={td("trades")} value={d.trades} />
            <Stat label={td("winRate")} value={pct(d.win_rate)} />
            <Stat label={td("profitFactor")} value={d.profit_factor === null ? "—" : f.number(d.profit_factor, { maximumFractionDigits: 2 })} />
            <Stat label={td("avgWin")} value={money(d.avg_win)} className="text-teal" />
            <Stat label={td("avgLoss")} value={money(d.avg_loss)} className="text-danger" />
            <Stat label={td("unrealized")} value={money(d.unrealized_pnl)} className={tone(num(d.unrealized_pnl))} />
          </section>

          <div className="grid gap-4 lg:grid-cols-[1.3fr_1fr]">
            <Panel
              title={td("openPositions")}
              icon={<Wallet className="size-4 text-teal" aria-hidden />}
              action={
                <Link href="/bot" className={buttonClass("secondary", "sm")}>
                  <Bot className="size-4" aria-hidden />
                  {tb("title")}
                </Link>
              }
            >
              {d.open_positions.length ? (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[520px] text-sm">
                    <thead className="text-left text-[11px] uppercase tracking-[0.08em] text-text-2">
                      <tr>
                        <th className="pb-2 font-semibold">{th("pair")}</th>
                        <th className="pb-2 font-semibold">{th("strategy")}</th>
                        <th className="pb-2 text-right font-semibold">{ts("entry")}</th>
                        <th className="pb-2 text-right font-semibold">{ts("stop")}</th>
                        <th className="pb-2 text-right font-semibold">{ts("take")}</th>
                      </tr>
                    </thead>
                    <tbody className="font-mono tabular">
                      {d.open_positions.map((p) => (
                        <tr key={p.id} className="border-t border-line">
                          <td className="py-2 font-sans font-medium">{p.symbol}</td>
                          <td className="py-2 font-sans text-text-2">{p.strategy}</td>
                          <td className="py-2 text-right">{f.number(Number(p.entry_price), { maximumSignificantDigits: 8 })}</td>
                          <td className="py-2 text-right text-danger">{f.number(Number(p.stop), { maximumSignificantDigits: 8 })}</td>
                          <td className="py-2 text-right text-teal">{f.number(Number(p.take), { maximumSignificantDigits: 8 })}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p className="text-sm text-text-2">{td("noPositions")}</p>
              )}
            </Panel>

            <Panel title={td("activity")} icon={<Activity className="size-4 text-primary" aria-hidden />}>
              {d.events.length ? (
                <ol className="max-h-80 space-y-2 overflow-y-auto pr-1 text-[13px]">
                  {d.events.map((e, i) => (
                    <li key={i} className="flex gap-3">
                      <span className="shrink-0 font-mono text-[11px] text-text-2 tabular">
                        {f.dateTime(new Date(e.time), { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}
                      </span>
                      <span className={e.kind === "rejected" ? "text-text-2" : e.kind === "error" || e.kind === "risk" ? "text-warn" : ""}>
                        {e.message}
                      </span>
                    </li>
                  ))}
                </ol>
              ) : (
                <p className="text-sm text-text-2">{td("noActivity")}</p>
              )}
              <p className="mt-3 text-[11px] text-text-2">
                {td("lastTick", { time: d.last_tick_at ? f.relativeTime(new Date(d.last_tick_at)) : td("never") })}
              </p>
            </Panel>
          </div>
          <div className="max-w-md">
            <FearGreed data={sentiment.ok ? sentiment.data : null} />
          </div>
        </>
      )}
    </div>
  );
}
