"use client";

import { Activity, Bot, Cpu, FlaskConical, Hourglass, Route } from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { api } from "@/lib/api-client";

type Chain = { done: number; total: number; current: [string, string] | null; left_min: number | null } | null;
export type WorkData = {
  now: string;
  research: Chain;
  discovery: Chain;
  running: { kind: string; seconds: number }[];
  queued: number;
  bot: { mode: string; status: string; market: string; last_tick_at: string | null; open_positions: number } | null;
  stages: { strategy: string; symbol: string; stage: "paper" | "demo"; signals: number | null; days: number | null; since: string }[];
  need: { signals: number; days: number };
  next_run: string | null;
};

const EVERY_MS = 3000;

function Bar({ value, max, tone = "bg-primary" }: { value: number; max: number; tone?: string }) {
  const pct = max ? Math.min(100, (value / max) * 100) : 0;
  return (
    <div className="h-2 overflow-hidden rounded-full bg-white/[0.07]">
      <div className={`h-full rounded-full ${tone} transition-[width] duration-700`} style={{ width: `${pct}%` }} />
    </div>
  );
}

function Card({ icon: Icon, title, children }: { icon: typeof Activity; title: string; children: React.ReactNode }) {
  return (
    <section className="card flex flex-col gap-3 p-4 sm:p-5">
      <h2 className="flex items-center gap-2 text-[14px] font-semibold">
        <Icon className="size-4 text-primary" aria-hidden />
        {title}
      </h2>
      {children}
    </section>
  );
}

/** What the system is doing right now, refreshed every few seconds (admin; also opened from Telegram). */
export function WorkDashboard({ initial }: { initial: WorkData }) {
  const t = useTranslations("work");
  const f = useFormatter();
  const [d, setD] = useState(initial);
  const [fresh, setFresh] = useState(true);

  useEffect(() => {
    let alive = true;
    const pull = async () => {
      if (document.visibilityState !== "visible") return;
      try {
        const next = await api<WorkData>("/admin/live");
        if (alive) {
          setD(next);
          setFresh(true);
        }
      } catch {
        if (alive) setFresh(false);
      }
    };
    const timer = setInterval(pull, EVERY_MS);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, []);

  const name = (sid: string) => {
    const base = sid.replace(/\.short$/, "");
    const pretty = base.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
    return sid.endsWith(".short") ? `${pretty} · Short` : pretty;
  };
  const time = (iso: string) => f.dateTime(new Date(iso), { dateStyle: "short", timeStyle: "short" });
  const tickAgo = d.bot?.last_tick_at ? Math.max(0, Math.round((Date.parse(d.now) - Date.parse(d.bot.last_tick_at)) / 1000)) : null;

  const chain = (c: Chain, title: string, icon: typeof Activity) =>
    c && (
      <Card icon={icon} title={title}>
        <div className="flex items-baseline justify-between gap-2">
          <span className="font-mono text-[26px] font-medium tabular">
            {c.done}
            <span className="text-text-2">/{c.total}</span>
          </span>
          {c.left_min !== null && <span className="text-[13px] text-text-2">{t("left", { m: c.left_min })}</span>}
        </div>
        <Bar value={c.done} max={c.total} />
        {c.current && (
          <p className="text-[13px] text-text-2">
            {t("now")}: <span className="text-text">{name(c.current[1])}</span>{" "}
            <span className="font-mono">{c.current[0].split("/")[0]}</span>
          </p>
        )}
      </Card>
    );

  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-[26px] font-semibold tracking-[-0.02em]">{t("title")}</h1>
        <span className="inline-flex items-center gap-2 text-[12px] text-text-2">
          <span className={`size-2 rounded-full ${fresh ? "animate-pulse bg-teal" : "bg-warn"}`} />
          {t("live")} · {f.dateTime(new Date(d.now), { hour: "2-digit", minute: "2-digit", second: "2-digit" })}
        </span>
      </header>

      <div className="grid gap-4 md:grid-cols-2">
        {chain(d.research, t("research"), FlaskConical)}
        {chain(d.discovery, t("discovery"), Route)}
        {!d.research && !d.discovery && (
          <Card icon={FlaskConical} title={t("research")}>
            <p className="text-[13px] text-text-2">{t("idle")}</p>
          </Card>
        )}

        <Card icon={Cpu} title={t("running")}>
          {d.running.length === 0 ? (
            <p className="text-[13px] text-text-2">—</p>
          ) : (
            <ul className="flex flex-col gap-1.5 text-[13px]">
              {d.running.map((j, i) => (
                <li key={`${j.kind}-${i}`} className="flex items-center justify-between gap-2">
                  <span className="flex items-center gap-2">
                    <span className="size-1.5 animate-pulse rounded-full bg-primary" />
                    {t.has(`kinds.${j.kind}`) ? t(`kinds.${j.kind}`) : j.kind}
                  </span>
                  <span className="font-mono text-text-2">{j.seconds} s</span>
                </li>
              ))}
            </ul>
          )}
          <p className="text-[12px] text-text-2">{t("queued", { n: d.queued })}</p>
        </Card>

        {d.bot && (
          <Card icon={Bot} title={t("bot")}>
            <p className="flex flex-wrap items-center gap-2 text-[14px]">
              <span className={`rounded-full px-2.5 py-0.5 text-[12px] font-semibold ${d.bot.status === "RUNNING" ? "bg-teal/12 text-teal" : "bg-warn/12 text-warn"}`}>
                {d.bot.status}
              </span>
              <span className="text-text-2">
                {d.bot.mode.toUpperCase()} · {d.bot.market === "perp" ? "Futures" : "Spot"}
              </span>
            </p>
            <p className="text-[13px] text-text-2">{tickAgo !== null ? t("tick", { s: tickAgo }) : "—"}</p>
            <p className="text-[13px] text-text-2">{t("positions", { n: d.bot.open_positions })}</p>
          </Card>
        )}
      </div>

      <Card icon={Hourglass} title={t("pipeline")}>
        {d.stages.length === 0 ? (
          <p className="text-[13px] text-text-2">{t("nothing")}</p>
        ) : (
          <ul className="flex flex-col divide-y divide-line/60">
            {d.stages.map((s) => (
              <li key={`${s.strategy}-${s.symbol}`} className="flex flex-col gap-2 py-3">
                <div className="flex items-center justify-between gap-2 text-[14px]">
                  <span>
                    {name(s.strategy)} <span className="font-mono text-text-2">{s.symbol.split("/")[0]}</span>
                  </span>
                  <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold uppercase ${s.stage === "demo" ? "bg-teal/12 text-teal" : "bg-primary/12 text-primary"}`}>
                    {s.stage}
                  </span>
                </div>
                {s.stage === "paper" ? (
                  <div className="grid grid-cols-2 gap-3 text-[12px] text-text-2">
                    <div className="flex flex-col gap-1">
                      <span>
                        {t("signals")} <span className="font-mono text-text">{s.signals ?? 0}/{d.need.signals}</span>
                      </span>
                      <Bar value={s.signals ?? 0} max={d.need.signals} />
                    </div>
                    <div className="flex flex-col gap-1">
                      <span>
                        {t("days")} <span className="font-mono text-text">{Math.floor(s.days ?? 0)}/{d.need.days}</span>
                      </span>
                      <Bar value={s.days ?? 0} max={d.need.days} tone="bg-teal" />
                    </div>
                  </div>
                ) : (
                  <p className="text-[12px] text-text-2">{t("inDemo", { d: time(s.since) })}</p>
                )}
              </li>
            ))}
          </ul>
        )}
      </Card>

      {d.next_run && (
        <p className="text-[13px] text-text-2">
          {t("next")}: <span className="font-mono text-text">{time(d.next_run)}</span>
        </p>
      )}
    </div>
  );
}
