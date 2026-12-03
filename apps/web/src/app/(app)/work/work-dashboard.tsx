"use client";

import { useFormatter, useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api-client";

type BotRow = {
  name: string;
  own: boolean;
  mode: string;
  status: string;
  market: string;
  last_tick_at: string | null;
  open_positions: number;
  positions: { symbol: string; side: string; market: string; leverage: number; strategy: string; entry: string }[];
};
type Chain = { done: number; total: number; current: [string, string] | null; left_min: number | null } | null;
export type WorkData = {
  now: string;
  research: Chain;
  discovery: Chain;
  running: { kind: string; seconds: number }[];
  queued: number;
  bot: BotRow | null;
  bots?: BotRow[];
  host?: {
    cpu: number | null;
    mem_used: number | null;
    mem_total: number | null;
    disk_used: number;
    disk_total: number;
    bybit_ms: number | null;
    down_mbps: number | null;
    at: string;
  } | null;
  stages: {
    strategy: string;
    symbol: string;
    stage: "paper" | "demo";
    signals: number | null;
    days: number | null;
    since: string;
    live: { ready: boolean; checks: { trades: [number, number, boolean]; profit_factor: [number | null, number, boolean] } } | null;
  }[];
  need: { signals: number; days: number };
  live_need?: { trades: number; pf: number };
  next_run: string | null;
};

const PULL_MS = 3000;
const TICK_S = 120; // the bot looks at the market every two minutes

function prettyName(sid: string) {
  const base = sid.replace(/\.short$/, "").replace(/_/g, " ");
  const name = base.replace(/(^|\s)\w/g, (c) => c.toUpperCase());
  return { name, short: sid.endsWith(".short") };
}

/** The bot's heartbeat: the ring fills up to the next market check; the colour says whether it is trading. */
function Pulse({ status, sinceTick }: { status: string; sinceTick: number | null }) {
  const running = status === "RUNNING";
  const r = 46;
  const c = 2 * Math.PI * r;
  const part = sinceTick === null ? 0 : Math.min(1, (sinceTick % TICK_S) / TICK_S);
  return (
    <svg viewBox="0 0 108 108" className="size-[108px] shrink-0 -rotate-90" aria-hidden>
      <circle cx="54" cy="54" r={r} fill="none" stroke="rgb(255 255 255 / 0.07)" strokeWidth="6" />
      <circle
        cx="54"
        cy="54"
        r={r}
        fill="none"
        stroke={running ? "var(--color-teal)" : "var(--color-warn)"}
        strokeWidth="6"
        strokeLinecap="round"
        strokeDasharray={`${c * part} ${c}`}
        className="transition-[stroke-dasharray] duration-1000 ease-linear motion-reduce:transition-none"
      />
    </svg>
  );
}

/** One strategy on its way: the marker moves towards Demo as signals and days are collected (both are needed). */
function Lane({
  label,
  short,
  symbol,
  stage,
  signals,
  days,
  need,
  sinceText,
  live,
}: {
  label: string;
  short: boolean;
  symbol: string;
  stage: "paper" | "demo";
  signals: number;
  days: number;
  need: { signals: number; days: number };
  sinceText: string;
  live: WorkData["stages"][number]["live"];
}) {
  const t = useTranslations("work");
  const demo = stage === "demo";
  const pct = demo ? 100 : Math.round(Math.min(signals / need.signals, days / need.days) * 100);
  return (
    <li className="flex flex-col gap-2.5 py-4">
      <div className="flex items-baseline justify-between gap-3">
        <span className="text-[15px] font-medium">
          {label}
          {short && <span className="ml-1.5 text-[12px] font-semibold text-danger">short</span>}
          <span className="ml-2 font-mono text-[13px] text-text-2">{symbol.split("/")[0]}</span>
        </span>
        <span className={`text-[12px] ${demo ? "text-teal" : "text-text-2"}`}>{demo ? t("inDemo", { d: sinceText }) : `${pct} %`}</span>
      </div>
      <div className="relative h-6" role="img" aria-label={demo ? t("inDemo", { d: sinceText }) : t("laneAria", { s: signals, d: Math.floor(days) })}>
        <div className="absolute inset-x-0 top-1/2 h-px -translate-y-1/2 bg-line" />
        <div
          className={`absolute left-0 top-1/2 h-[3px] -translate-y-1/2 rounded-full ${demo ? "bg-teal" : "bg-primary"} transition-[width] duration-700`}
          style={{ width: `${pct}%` }}
        />
        <span className="absolute left-0 top-1/2 size-2.5 -translate-y-1/2 rounded-full bg-primary" />
        <span
          className={`absolute top-1/2 size-4 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 ${demo ? "border-teal bg-teal" : "border-primary bg-bg"} transition-[left] duration-700`}
          style={{ left: `${Math.max(2, Math.min(98, pct))}%` }}
        />
        <span className={`absolute right-0 top-1/2 size-3 -translate-y-1/2 rotate-45 border-2 ${demo ? "border-teal bg-teal" : "border-line-strong"}`} />
      </div>
      {demo && live && (
        <p className="text-[12px] text-text-2">
          {live.ready
            ? t("liveReady")
            : t("liveNeed", {
                n: live.checks.trades[0],
                nmin: live.checks.trades[1],
                pf: live.checks.profit_factor[0] ?? "—",
                pfmin: live.checks.profit_factor[1],
              })}
        </p>
      )}
      {!demo && (
        <div className="flex justify-between text-[12px] text-text-2">
          <span>
            {t("signals")} <span className="font-mono text-text">{signals}</span>/{need.signals}
          </span>
          <span>
            {t("days")} <span className="font-mono text-text">{Math.floor(days)}</span>/{need.days}
          </span>
        </div>
      )}
    </li>
  );
}

export function WorkDashboard({ initial }: { initial: WorkData }) {
  const t = useTranslations("work");
  const f = useFormatter();
  const [d, setD] = useState(initial);
  const [fresh, setFresh] = useState(true);
  // the server's clock, advanced every second locally so the countdowns move between pulls
  const [skew, setSkew] = useState(() => Date.parse(initial.now) - Date.now());
  const [clock, setClock] = useState(() => Date.now());

  useEffect(() => {
    let alive = true;
    const pull = async () => {
      if (document.visibilityState !== "visible") return;
      try {
        const next = await api<WorkData>("/admin/live");
        if (!alive) return;
        setD(next);
        setSkew(Date.parse(next.now) - Date.now());
        setFresh(true);
      } catch {
        if (alive) setFresh(false);
      }
    };
    const puller = setInterval(pull, PULL_MS);
    const ticker = setInterval(() => setClock(Date.now()), 1000);
    return () => {
      alive = false;
      clearInterval(puller);
      clearInterval(ticker);
    };
  }, []);

  const now = clock + skew;
  const sinceTick = d.bot?.last_tick_at ? Math.max(0, (now - Date.parse(d.bot.last_tick_at)) / 1000) : null;
  const nextTick = sinceTick === null ? null : Math.max(0, Math.ceil(TICK_S - (sinceTick % TICK_S)));
  const untilRun = d.next_run ? Math.max(0, Date.parse(d.next_run) - now) : null;
  const work = d.research ?? d.discovery;
  const workTitle = d.research ? t("research") : t("discovery");
  const stages = useMemo(
    () => [...d.stages].sort((a, b) => (a.stage === b.stage ? 0 : a.stage === "demo" ? -1 : 1)),
    [d.stages],
  );
  const when = (iso: string) => f.dateTime(new Date(iso), { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });

  return (
    <div className="mx-auto flex max-w-2xl flex-col gap-8">
      {/* the bot, at a glance */}
      {d.bot && (
        <section className="flex items-center gap-5">
          <div className="relative">
            <Pulse status={d.bot.status} sinceTick={sinceTick} />
            <div className="absolute inset-0 flex flex-col items-center justify-center">
              <span className="font-mono text-[22px] font-medium leading-none tabular">{nextTick ?? "—"}</span>
              <span className="mt-1 text-[10px] text-text-2">{t("seconds")}</span>
            </div>
          </div>
          <div className="flex min-w-0 flex-col gap-1.5">
            <h1 className="text-[24px] font-semibold leading-tight tracking-[-0.02em]">
              {d.bot.status === "RUNNING" ? t("botOn") : t("botOff", { s: d.bot.status })}
            </h1>
            <p className="text-[14px] text-text-2">
              {t("botLine", { market: d.bot.market === "perp" ? t("futures") : t("spot"), n: d.bot.open_positions })}
            </p>
            <p className="flex items-center gap-2 text-[12px] text-text-2">
              <span className={`size-1.5 rounded-full ${fresh ? "bg-teal motion-safe:animate-pulse" : "bg-warn"}`} />
              {fresh ? t("liveOn") : t("liveLost")}
            </p>
          </div>
        </section>
      )}

      {/* on the way to Demo: the part that decides when strategies trade */}
      <section className="flex flex-col">
        <div className="flex items-baseline justify-between gap-3 border-b border-line pb-3">
          <h2 className="text-[17px] font-semibold">{t("pipeline")}</h2>
          <span className="text-[12px] text-text-2">{t("rule", { s: d.need.signals, d: d.need.days })}</span>
        </div>
        {stages.length === 0 ? (
          <p className="py-4 text-[14px] text-text-2">{t("nothing")}</p>
        ) : (
          <ul className="divide-y divide-line/60">
            {stages.map((s) => {
              const n = prettyName(s.strategy);
              return (
                <Lane
                  key={`${s.strategy}-${s.symbol}`}
                  label={n.name}
                  short={n.short}
                  symbol={s.symbol}
                  stage={s.stage}
                  signals={s.signals ?? 0}
                  days={s.days ?? 0}
                  need={d.need}
                  sinceText={when(s.since)}
                  live={s.live}
                />
              );
            })}
          </ul>
        )}
      </section>

      {/* every account's bot with its open positions */}
      {d.bots && d.bots.length > 0 && (
        <section className="flex flex-col">
          <h2 className="border-b border-line pb-3 text-[17px] font-semibold">{t("accounts")}</h2>
          <ul className="divide-y divide-line/60">
            {d.bots.map((b) => (
              <li key={`${b.name}-${b.mode}`} className="flex flex-col gap-1.5 py-3">
                <div className="flex items-center justify-between gap-3 text-[14px]">
                  <span className="font-medium">
                    {b.name}
                    {b.own && <span className="ml-2 text-[12px] text-text-2">{t("you")}</span>}
                  </span>
                  <span className={`text-[12px] font-semibold ${b.status === "RUNNING" ? "text-teal" : "text-warn"}`}>
                    {b.mode.toUpperCase()} · {b.status}
                  </span>
                </div>
                {b.positions.length === 0 ? (
                  <p className="text-[12px] text-text-2">{t("noPositions")}</p>
                ) : (
                  b.positions.map((p, i) => (
                    <p key={i} className="flex items-center justify-between gap-3 text-[13px]">
                      <span>
                        <span className={p.side === "short" ? "font-semibold text-danger" : "font-semibold text-teal"}>
                          {p.side === "short" ? "SHORT" : "LONG"}
                        </span>{" "}
                        <span className="font-mono">{p.symbol.split("/")[0]}</span>{" "}
                        <span className="text-text-2">{prettyName(p.strategy).name}</span>
                      </span>
                      <span className="font-mono text-text-2">
                        {p.market === "perp" ? `${p.leverage}x · ` : ""}
                        {Number(p.entry)}
                      </span>
                    </p>
                  ))
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      {/* the machine that runs everything */}
      {d.host && (
        <section className="flex flex-col gap-3">
          <h2 className="border-b border-line pb-3 text-[17px] font-semibold">{t("host")}</h2>
          {(
            [
              ["cpu", d.host.cpu, 100, d.host.cpu === null ? "—" : `${d.host.cpu} %`],
              ["memory", d.host.mem_used, d.host.mem_total ?? 1, d.host.mem_used === null ? "—" : `${d.host.mem_used} / ${d.host.mem_total} GB`],
              ["disk", d.host.disk_used, d.host.disk_total, `${d.host.disk_used} / ${d.host.disk_total} GB`],
            ] as const
          ).map(([key, value, max, text]) => {
            const pct = value === null ? 0 : Math.min(100, (Number(value) / Number(max || 1)) * 100);
            return (
              <div key={key} className="flex flex-col gap-1">
                <div className="flex justify-between text-[13px]">
                  <span className="text-text-2">{t(`hostMetrics.${key}`)}</span>
                  <span className="font-mono tabular">{text}</span>
                </div>
                <div className="h-[3px] overflow-hidden rounded-full bg-white/[0.07]">
                  <div className={`h-full rounded-full ${pct > 85 ? "bg-danger" : pct > 65 ? "bg-warn" : "bg-teal"} transition-[width] duration-700`} style={{ width: `${pct}%` }} />
                </div>
              </div>
            );
          })}
          <div className="grid grid-cols-2 gap-3 pt-1 text-[13px]">
            <div className="flex flex-col">
              <span className="text-text-2">{t("hostMetrics.bybit")}</span>
              <span className={`font-mono text-[18px] tabular ${d.host.bybit_ms === null ? "text-danger" : d.host.bybit_ms > 800 ? "text-warn" : ""}`}>
                {d.host.bybit_ms === null ? t("hostMetrics.down") : `${d.host.bybit_ms} ms`}
              </span>
            </div>
            <div className="flex flex-col">
              <span className="text-text-2">{t("hostMetrics.speed")}</span>
              <span className="font-mono text-[18px] tabular">{d.host.down_mbps === null ? "—" : `${d.host.down_mbps} Mbit/s`}</span>
            </div>
          </div>
        </section>
      )}

      {/* what is being computed */}
      <section className="flex flex-col gap-3">
        <h2 className="border-b border-line pb-3 text-[17px] font-semibold">{t("computing")}</h2>
        {work ? (
          <div className="flex flex-col gap-2">
            <div className="flex items-baseline justify-between gap-3">
              <span className="text-[14px]">{workTitle}</span>
              <span className="font-mono text-[14px] tabular">
                {work.done}
                <span className="text-text-2"> / {work.total}</span>
              </span>
            </div>
            <div className="h-[3px] overflow-hidden rounded-full bg-white/[0.07]">
              <div className="h-full rounded-full bg-primary transition-[width] duration-700" style={{ width: `${(work.done / Math.max(1, work.total)) * 100}%` }} />
            </div>
            <p className="text-[13px] text-text-2">
              {work.current && (
                <>
                  {prettyName(work.current[1]).name}
                  {prettyName(work.current[1]).short ? " short" : ""} {work.current[0].split("/")[0]}
                </>
              )}
              {work.left_min !== null && <> · {t("left", { m: work.left_min })}</>}
            </p>
          </div>
        ) : (
          <p className="text-[14px] text-text-2">
            {untilRun !== null
              ? t("idleUntil", {
                  d: Math.floor(untilRun / 86_400_000),
                  h: Math.floor((untilRun % 86_400_000) / 3_600_000),
                  when: when(d.next_run!),
                })
              : t("idle")}
          </p>
        )}
        {d.running.length > 0 && (
          <ul className="flex flex-col gap-1.5 pt-1 text-[13px]">
            {d.running.map((j, i) => (
              <li key={`${j.kind}-${i}`} className="flex items-center justify-between gap-3">
                <span className="flex items-center gap-2 text-text-2">
                  <span className="size-1.5 rounded-full bg-primary motion-safe:animate-pulse" />
                  {t.has(`kinds.${j.kind}`) ? t(`kinds.${j.kind}`) : j.kind}
                </span>
                <span className="font-mono text-text-2 tabular">{j.seconds} s</span>
              </li>
            ))}
          </ul>
        )}
        {d.queued > 0 && <p className="text-[12px] text-text-2">{t("queued", { n: d.queued })}</p>}
      </section>
    </div>
  );
}
