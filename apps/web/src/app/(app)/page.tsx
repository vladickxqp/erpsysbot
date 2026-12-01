import { ArrowUpRight, CircleAlert, CirclePause, CircleStop, Play, Search, ShieldCheck, SlidersHorizontal, TrendingUp, Zap } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { getFormatter, getTranslations } from "next-intl/server";
import type { Sentiment } from "@/components/fear-greed";
import { apiGet } from "@/lib/api-server";
import type { BotEvent, Dashboard, MarketRow, PositionRow } from "@/lib/trade-types";
import { num } from "@/lib/trade-types";
import { LiveRefresh } from "@/components/live-refresh";
import { EmergencyButton } from "./emergency-button";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("nav"))("home") };
}

type Overview = Omit<Dashboard, "open_positions"> & {
  risk: Record<string, string | number>;
  strategies: string[];
  symbols: string[];
  consecutive_losses: number;
  equity_curve: [string, string][];
  day_loss_pct: number;
  week_loss_pct?: number;
  capital_floor: string;
  health: {
    worker_beat: string | null;
    data_candle: string | null;
    data_error: string | null;
    exchange: { connected: boolean; verified_at: string | null; error: string | null } | null;
    telegram: { configured: boolean; linked: boolean };
  };
  readiness: { symbol: string; strategy: string; checks: { name: string; ok: boolean }[] }[];
  open_positions: (PositionRow & { price: string | null; stop_on_exchange: boolean; take_on_exchange: boolean })[];
};

const STALE_MINUTES = 35;

/** Server component: rendered once per request, so the request time is the reference for "x minutes ago". */
function requestTime() {
  return Date.now();
}

/** Plain-language state of the bot: what it is doing right now. */
function botState(d: Overview, now: number) {
  const stale = d.last_tick_at ? (now - Date.parse(d.last_tick_at)) / 60000 > STALE_MINUTES : true;
  if (d.status === "RUNNING" && stale) return { key: "silent", tone: "warn", Icon: CircleAlert } as const;
  if (d.status === "RUNNING" && d.open_positions.length) return { key: "inPosition", tone: "primary", Icon: TrendingUp } as const;
  if (d.status === "RUNNING") return { key: "waiting", tone: "blue", Icon: Search } as const;
  if (d.status === "PAUSED") return { key: "paused", tone: "warn", Icon: CirclePause } as const;
  if (d.status === "RISK_LOCKED") return { key: "locked", tone: "danger", Icon: ShieldCheck } as const;
  if (d.status === "ERROR") return { key: "error", tone: "danger", Icon: CircleAlert } as const;
  return { key: "stopped", tone: "neutral", Icon: CircleStop } as const;
}

const TONE = {
  blue: "bg-blue/12 text-blue",
  primary: "bg-primary/12 text-primary",
  warn: "bg-warn/12 text-warn",
  danger: "bg-danger/12 text-danger",
  neutral: "bg-white/[0.06] text-text-2",
  teal: "bg-teal/12 text-teal",
} as const;

const EVENT_STYLE: Record<string, { tone: keyof typeof TONE; Icon: typeof Play }> = {
  entry: { tone: "primary", Icon: TrendingUp },
  exit: { tone: "teal", Icon: ArrowUpRight },
  risk: { tone: "warn", Icon: ShieldCheck },
  error: { tone: "danger", Icon: CircleAlert },
  status: { tone: "teal", Icon: Play },
  settings: { tone: "neutral", Icon: SlidersHorizontal },
  rejected: { tone: "neutral", Icon: Zap },
};

function curvePath(points: number[], w: number, h: number) {
  const lo = Math.min(...points);
  const hi = Math.max(...points);
  const span = hi - lo || 1;
  const xy = points.map((v, i) => [(i / (points.length - 1)) * w, h - 6 - ((v - lo) / span) * (h - 12)]);
  const line = xy.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`).join(" ");
  return { line, area: `${line} L${w} ${h} L0 ${h} Z` };
}

function gauge(value: number) {
  // semicircle from 180° (0) to 0° (100), centre (46, 50), radius 38
  const a = Math.PI * (1 - value / 100);
  return { x: 46 + 38 * Math.cos(a), y: 50 - 38 * Math.sin(a) };
}

function fgColor(v: number) {
  if (v < 25) return "#F87171";
  if (v < 45) return "#F5B454";
  if (v <= 55) return "#9BA1A6";
  return "#4ADE9B";
}

export default async function DashboardPage() {
  const [dash, sentiment, market] = await Promise.all([
    apiGet<Overview>("/api/dashboard"),
    apiGet<Sentiment>("/api/market/sentiment"),
    apiGet<MarketRow[]>("/api/market/overview"),
  ]);
  const t = await getTranslations("overview");
  const tr = await getTranslations("regimes");
  const regimeText = (r?: { label: string; volatility?: string }) => {
    if (!r) return "—";
    const vol = r.volatility === "expansion" || r.volatility === "compression" ? ` · ${tr(`vol.${r.volatility}`)}` : "";
    return `${tr(r.label)}${vol}`;
  };
  const f = await getFormatter();
  if (!dash.ok) throw new Error(dash.code);
  const d = dash.data;
  const now = requestTime();
  const cur = d.currency;
  const money = (v: string | number | null | undefined, digits = 2) => {
    const n = num(v);
    return n === null ? "—" : f.number(n, { minimumFractionDigits: digits, maximumFractionDigits: digits });
  };
  const signed = (v: string | number | null | undefined) => {
    const n = num(v) ?? 0;
    return `${n > 0 ? "+" : n < 0 ? "−" : "±"}${f.number(Math.abs(n), { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  };
  const toneOf = (v: string | number | null | undefined) => {
    const n = num(v) ?? 0;
    return n > 0 ? "text-teal" : n < 0 ? "text-danger" : "text-text";
  };
  const state = botState(d, now);
  const symbol = d.symbols[0];
  const row = market.ok ? (market.data.find((r) => r.symbol === symbol) ?? market.data[0]) : undefined;
  const fg = sentiment.ok ? sentiment.data.fear_greed.latest : null;
  const curve = [num(d.initial_balance) ?? 0, ...d.equity_curve.map(([, v]) => Number(v))];
  const path = curve.length > 2 ? curvePath(curve, 600, 120) : null;
  const risk = d.risk;
  const limits = [
    { key: "dayLoss", used: d.day_loss_pct, max: Number(risk.daily_loss_limit) * 100, unit: "%" },
    { key: "weekLoss", used: d.week_loss_pct ?? 0, max: Number(risk.weekly_loss_limit ?? 0.04) * 100, unit: "%" },
    { key: "drawdown", used: d.drawdown_pct, max: Number(risk.max_drawdown) * 100, unit: "%" },
    { key: "lossStreak", used: d.consecutive_losses, max: Number(risk.max_consecutive_losses), unit: "" },
  ];
  const floor = num(d.capital_floor) ?? 0;
  const equityNow = num(d.equity) ?? 0;
  const initial = num(d.initial_balance) ?? 0;
  const floorShare = initial > floor ? Math.min(100, Math.max(0, ((initial - equityNow) / (initial - floor)) * 100)) : 0;
  const riskAmount = (num(d.equity) ?? 0) * Number(risk.risk_per_trade);
  const strategyName = (id: string) => t.has(`strategyNames.${id}`) ? t(`strategyNames.${id}`) : id;
  const minutesAgo = (iso: string | null) => (iso ? Math.max(0, Math.round((now - Date.parse(iso)) / 60000)) : null);
  const ago = (iso: string | null) => (iso ? f.relativeTime(new Date(iso), new Date(now)) : t("never"));
  const hb = minutesAgo(d.health.worker_beat);
  const candle = minutesAgo(d.health.data_candle);
  const health: { key: string; ok: boolean | null; text: string }[] = [
    { key: "server", ok: hb !== null && hb <= 3, text: hb !== null && hb <= 3 ? t("healthOk.server") : ago(d.health.worker_beat) },
    {
      key: "data",
      ok: d.health.data_error ? false : candle !== null && candle <= 45,
      text: d.health.data_error ? t("healthBad.data") : candle !== null ? t("healthData", { time: ago(d.health.data_candle) }) : t("never"),
    },
    d.health.exchange
      ? { key: "exchange", ok: d.health.exchange.connected, text: d.health.exchange.connected ? t("healthOk.exchange") : t("healthBad.exchange") }
      : { key: "exchange", ok: true, text: t("healthPaper") },
    {
      key: "telegram",
      ok: d.health.telegram.linked ? true : d.health.telegram.configured ? null : false,
      text: d.health.telegram.linked ? t("healthOk.telegram") : d.health.telegram.configured ? t("healthTgLink") : t("healthBad.telegram"),
    },
  ];
  const checkName = (name: string) => (t.has(`checks.${name}`) ? t(`checks.${name}`) : name);

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div className="flex flex-col gap-1.5">
          <span className="text-[13px] text-text-2">{f.dateTime(new Date(now), { weekday: "long", day: "numeric", month: "long" })}</span>
          <h1 className="text-[30px] font-semibold tracking-[-0.02em]">{t("title")}</h1>
        </div>
        <LiveRefresh seconds={15} />
      </header>

      <section aria-label={t("healthTitle")} className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {health.map((h) => (
          <div key={h.key} className="card flex items-center gap-3 px-4 py-3">
            <span className={`size-2.5 shrink-0 rounded-full ${h.ok === true ? "bg-teal" : h.ok === false ? "bg-danger" : "bg-warn"}`} />
            <div className="flex min-w-0 flex-col">
              <span className="text-[12px] text-text-2">{t(`health.${h.key}`)}</span>
              <span className="truncate text-[13px] font-medium">{h.text}</span>
            </div>
          </div>
        ))}
      </section>

      <section className="grid gap-4 lg:grid-cols-3">
        <article className="card flex flex-col gap-5 p-6 sm:p-7 lg:col-span-2">
          <div className="flex flex-wrap items-start justify-between gap-5">
            <div className="flex flex-col gap-2.5">
              <span className="text-[13px] text-text-2">{t("capital")}</span>
              <div className="flex items-baseline gap-2.5">
                <span className="font-mono text-[44px] font-medium leading-none tracking-[-0.03em] tabular sm:text-[52px]">{money(d.equity)}</span>
                <span className="text-lg text-text-2">{cur}</span>
              </div>
            </div>
            <dl className="flex gap-7">
              <div className="flex flex-col gap-1.5">
                <dt className="text-[12px] text-text-2">{t("today")}</dt>
                <dd className={`font-mono text-[17px] tabular ${toneOf(d.pnl_today)}`}>{signed(d.pnl_today)}</dd>
              </div>
              <div className="flex flex-col gap-1.5">
                <dt className="text-[12px] text-text-2">{t("total")}</dt>
                <dd className={`font-mono text-[17px] tabular ${toneOf(d.return_pct)}`}>
                  {d.return_pct > 0 ? "+" : ""}
                  {f.number(d.return_pct, { maximumFractionDigits: 2 })} %
                </dd>
              </div>
              <div className="flex flex-col gap-1.5">
                <dt className="text-[12px] text-text-2">{t("trades")}</dt>
                <dd className="font-mono text-[17px] tabular">{d.trades}</dd>
              </div>
            </dl>
          </div>
          <div className="relative h-[120px] overflow-hidden rounded-[14px] bg-[repeating-linear-gradient(0deg,rgb(255_255_255/0.035)_0_1px,transparent_1px_30px)]">
            {path ? (
              <svg viewBox="0 0 600 120" preserveAspectRatio="none" className="size-full" role="img" aria-label={t("curve")}>
                <defs>
                  <linearGradient id="eq-fill" x1="0" x2="0" y1="0" y2="1">
                    <stop offset="0" stopColor="#E2B866" stopOpacity="0.28" />
                    <stop offset="1" stopColor="#E2B866" stopOpacity="0" />
                  </linearGradient>
                </defs>
                <path d={path.area} fill="url(#eq-fill)" />
                <path d={path.line} fill="none" stroke="#E2B866" strokeWidth="2" vectorEffect="non-scaling-stroke" />
              </svg>
            ) : (
              <div className="flex size-full items-center justify-center">
                <div className="absolute inset-x-0 top-1/2 border-t-[1.5px] border-dashed border-primary/45" />
                <span className="relative rounded-full bg-surface px-3 py-1.5 text-[12px] text-text-2">{t("curveEmpty")}</span>
              </div>
            )}
          </div>
        </article>

        <article className="card flex flex-col gap-4 p-6 sm:p-7">
          <span className="text-[13px] text-text-2">{t("marketNow")}</span>
          {fg ? (
            <div className="flex items-center gap-4">
              <svg width="92" height="56" viewBox="0 0 92 56" role="img" aria-label={t("fearGreedAria", { value: fg.value })}>
                <path d="M8 50 A38 38 0 0 1 84 50" fill="none" stroke="rgb(255 255 255 / 0.08)" strokeWidth="8" strokeLinecap="round" />
                <path
                  d={`M8 50 A38 38 0 0 1 ${gauge(fg.value).x.toFixed(1)} ${gauge(fg.value).y.toFixed(1)}`}
                  fill="none"
                  stroke={fgColor(fg.value)}
                  strokeWidth="8"
                  strokeLinecap="round"
                />
                <circle cx={gauge(fg.value).x} cy={gauge(fg.value).y} r="5" fill="#ECEDEE" />
              </svg>
              <div className="flex flex-col gap-1">
                <span className="font-mono text-[30px] font-medium leading-none tabular">{fg.value}</span>
                <span className="text-[13px]" style={{ color: fgColor(fg.value) }}>
                  {t.has(`fg.${fg.label}`) ? t(`fg.${fg.label}`) : fg.label}
                </span>
              </div>
            </div>
          ) : (
            <p className="text-sm text-text-2">{t("noSentiment")}</p>
          )}
          <div className="h-px bg-line" />
          {row ? (
            <Link href="/market" className="group flex flex-col gap-2.5">
              <div className="flex items-baseline justify-between">
                <span className="text-[15px] font-medium">{row.symbol.replace("/", " / ")}</span>
                <span className="font-mono text-[18px] tabular">{row.ticker ? f.number(row.ticker.last, { maximumSignificantDigits: 7 }) : "—"}</span>
              </div>
              <div className="flex justify-between gap-3 text-[13px] text-text-2">
                <span>{regimeText(row.h1.regime)}</span>
                {row.ticker?.change_pct != null && (
                  <span className={row.ticker.change_pct >= 0 ? "text-teal" : "text-danger"}>
                    {row.ticker.change_pct >= 0 ? "+" : ""}
                    {f.number(row.ticker.change_pct, { maximumFractionDigits: 2 })} % · 24 ч
                  </span>
                )}
              </div>
            </Link>
          ) : (
            <p className="text-sm text-text-2">{t("noMarket")}</p>
          )}
        </article>
      </section>

      {d.open_positions.map((p) => {
        const stop = Number(p.stop);
        const take = Number(p.take);
        const entry = Number(p.entry_price);
        const price = p.price ? Number(p.price) : entry;
        const qty = Number(p.qty);
        const pnl = (price - entry) * qty - Number(p.fees);
        const pos = Math.min(100, Math.max(0, ((price - stop) / (take - stop)) * 100));
        const entryAt = Math.min(100, Math.max(0, ((entry - stop) / (take - stop)) * 100));
        const r = (price - entry) / (entry - stop || 1);
        return (
          <article key={p.id} className="card flex flex-col gap-7 border-primary/25 p-6 sm:p-8">
            <div className="flex flex-wrap items-start justify-between gap-5">
              <div className="flex items-center gap-4">
                <div className="flex size-[52px] items-center justify-center rounded-2xl bg-primary/12 text-[13px] font-bold text-primary">
                  {p.symbol.split("/")[0]}
                </div>
                <div className="flex flex-col gap-1">
                  <span className="text-[19px] font-semibold">{t("positionTitle", { symbol: p.symbol.replace("/", " / ") })}</span>
                  <span className="text-[13px] text-text-2">
                    {strategyName(p.strategy)} · {t("openedAgo", { time: f.relativeTime(new Date(p.opened_at), new Date(now)) })}
                  </span>
                </div>
              </div>
              <div className="flex flex-col items-end gap-1">
                <span className="text-[13px] text-text-2">{t("resultNow")}</span>
                <span className={`font-mono text-[32px] font-medium leading-none tabular ${toneOf(pnl)}`}>
                  {signed(pnl)} {cur}
                </span>
                <span className={`font-mono text-[13px] tabular ${toneOf(pnl)}`}>
                  {r >= 0 ? "+" : "−"}
                  {f.number(Math.abs(r), { maximumFractionDigits: 1 })} R
                </span>
              </div>
            </div>
            <div className="flex flex-col gap-4">
              <div
                className="relative h-3.5 rounded-full"
                style={{
                  background: `linear-gradient(90deg, rgb(248 113 113 / 0.55) 0%, rgb(248 113 113 / 0.15) ${entryAt}%, rgb(74 222 155 / 0.15) ${entryAt}%, rgb(74 222 155 / 0.55) 100%)`,
                }}
                role="img"
                aria-label={t("ladderAria", { price: money(price, 4) })}
              >
                <div className="absolute -top-1.5 h-[26px] w-0.5 bg-text" style={{ left: `${entryAt}%` }} />
                <div
                  className="absolute -top-2 size-[30px] -translate-x-1/2 rounded-full border-2 border-primary bg-bg shadow-[0_0_0_6px_rgb(226_184_102/0.15)]"
                  style={{ left: `${pos}%` }}
                />
              </div>
              <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">
                <div className="flex flex-col gap-1">
                  <dt className="text-[12px] text-danger">{t("stop")}{p.stop_on_exchange ? ` · ${t("onExchange")}` : ""}</dt>
                  <dd className="font-mono text-[18px] tabular">{money(stop, 4)}</dd>
                  <dd className="text-[12px] text-text-2">−{money(p.initial_risk)} {cur}</dd>
                </div>
                <div className="flex flex-col gap-1">
                  <dt className="text-[12px] text-text-2">{t("entry")}</dt>
                  <dd className="font-mono text-[18px] tabular">{money(entry, 4)}</dd>
                  <dd className="text-[12px] text-text-2">{f.number(qty, { maximumSignificantDigits: 6 })} {p.symbol.split("/")[0]}</dd>
                </div>
                <div className="flex flex-col gap-1">
                  <dt className="text-[12px] text-primary">{t("priceNow")}</dt>
                  <dd className="font-mono text-[18px] tabular">{p.price ? money(price, 4) : "—"}</dd>
                </div>
                <div className="flex flex-col gap-1 sm:items-end">
                  <dt className="text-[12px] text-teal">{t("target")}{p.take_on_exchange ? ` · ${t("onExchange")}` : ""}</dt>
                  <dd className="font-mono text-[18px] tabular">{money(take, 4)}</dd>
                  <dd className="text-[12px] text-text-2">+{money((take - entry) * qty)} {cur}</dd>
                </div>
              </dl>
            </div>
            {(p.stop_on_exchange || d.mode === "paper") && (
              <p className="flex items-center gap-2.5 border-t border-line pt-5 text-[14px] text-text-2">
                <ShieldCheck className="size-[18px] shrink-0 text-teal" aria-hidden />
                {d.mode === "paper" ? t("protectedPaper") : t("protectedExchange")}
              </p>
            )}
          </article>
        );
      })}

      <section className="grid gap-4 lg:grid-cols-3">
        <article className="card flex flex-col gap-5 p-6 sm:p-7 lg:col-span-2">
          <div className="flex items-center justify-between gap-3">
            <h2 className="text-[17px] font-semibold">{t("botTitle")}</h2>
            <Link href="/bot" className="text-[13px] text-primary hover:text-[#f0cd8a]">
              {t("configure")}
            </Link>
          </div>
          <div className="flex flex-wrap items-center gap-4 rounded-2xl border border-line bg-bg-2 p-5">
            <div className={`flex size-12 shrink-0 items-center justify-center rounded-[14px] ${TONE[state.tone]}`}>
              <state.Icon className="size-[22px]" aria-hidden />
            </div>
            <div className="flex min-w-0 flex-1 flex-col gap-1">
              <span className="text-[18px] font-semibold">{t(`state.${state.key}`)}</span>
              <span className="text-[14px] text-text-2">
                {state.key === "waiting" && d.strategies.length === 1 && t.has(`stateHint.${d.strategies[0]}`)
                  ? t(`stateHint.${d.strategies[0]}`, { symbol: symbol?.split("/")[0] ?? "" })
                  : d.status_reason ?? t(`stateHint.${state.key}`)}
              </span>
            </div>
            <span className="whitespace-nowrap text-[12px] text-text-2">
              {d.last_tick_at ? t("lastCheck", { time: f.relativeTime(new Date(d.last_tick_at), new Date(now)) }) : t("neverChecked")}
            </span>
          </div>
          <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            <div className="flex flex-col gap-1.5">
              <dt className="text-[12px] text-text-2">{t("strategy")}</dt>
              <dd className="text-[14px] font-medium">{d.strategies.length === 1 ? strategyName(d.strategies[0]) : t("strategiesCount", { n: d.strategies.length })}</dd>
            </div>
            <div className="flex flex-col gap-1.5">
              <dt className="text-[12px] text-text-2">{t("pairs")}</dt>
              <dd className="text-[14px] font-medium">{d.symbols.length <= 2 ? d.symbols.join(", ") : t("pairsCount", { n: d.symbols.length })}</dd>
            </div>
            <div className="flex flex-col gap-1.5">
              <dt className="text-[12px] text-text-2">{t("riskPerTrade")}</dt>
              <dd className="font-mono text-[14px] tabular">
                {f.number(Number(risk.risk_per_trade) * 100, { maximumFractionDigits: 2 })} % ≈ {money(riskAmount)}
              </dd>
            </div>
            <div className="flex flex-col gap-1.5">
              <dt className="text-[12px] text-text-2">{t("positions")}</dt>
              <dd className="font-mono text-[14px] tabular">{t("positionsOf", { n: d.open_positions.length, max: Number(risk.max_open_positions) })}</dd>
            </div>
          </dl>
        </article>

        <article className="card flex flex-col gap-5 p-6 sm:p-7">
          <h2 className="flex items-center gap-2.5 text-[17px] font-semibold">
            <ShieldCheck className="size-[18px] text-teal" aria-hidden />
            {t("protection")}
          </h2>
          {limits.map((l) => {
            const share = l.max > 0 ? Math.min(100, (l.used / l.max) * 100) : 0;
            const color = share >= 80 ? "bg-danger" : share >= 50 ? "bg-warn" : "bg-teal";
            return (
              <div key={l.key} className="flex flex-col gap-2">
                <div className="flex justify-between text-[13px]">
                  <span className="text-text-2">{t(`limits.${l.key}`)}</span>
                  <span className="font-mono tabular">
                    {f.number(l.used, { maximumFractionDigits: 2 })} / {f.number(l.max, { maximumFractionDigits: 2 })}
                    {l.unit && ` ${l.unit}`}
                  </span>
                </div>
                <div className="h-1.5 rounded-full bg-white/[0.06]">
                  <div className={`h-1.5 rounded-full ${color}`} style={{ width: `${Math.max(2, share)}%` }} />
                </div>
              </div>
            );
          })}
          <div className="flex flex-col gap-2">
            <div className="flex justify-between text-[13px]">
              <span className="text-text-2">{t("floor")}</span>
              <span className="font-mono tabular">{money(floor)} {cur}</span>
            </div>
            <div className="h-1.5 rounded-full bg-white/[0.06]">
              <div
                className={`h-1.5 rounded-full ${floorShare >= 80 ? "bg-danger" : floorShare >= 50 ? "bg-warn" : "bg-teal"}`}
                style={{ width: `${Math.max(2, floorShare)}%` }}
              />
            </div>
          </div>
          <div className="mt-auto">
            <EmergencyButton disabled={d.status === "STOPPED" && !d.open_positions.length} />
          </div>
        </article>
      </section>

      <section className="grid gap-4 lg:grid-cols-3">
        <article className="card flex flex-col gap-4 p-6 sm:p-7 lg:col-span-2">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-[17px] font-semibold">{t("readinessTitle")}</h2>
            <span className="text-[12px] text-text-2">{t("readinessNote")}</span>
          </div>
          {d.readiness.length ? (
            d.readiness.map((r) => {
              const met = r.checks.filter((c) => c.ok).length;
              return (
                <div key={`${r.symbol}-${r.strategy}`} className="flex flex-col gap-3 rounded-2xl border border-line bg-bg-2 p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-[14px] font-medium">
                      {r.symbol.replace("/", " / ")} · {strategyName(r.strategy)}
                    </span>
                    <span className={`font-mono text-[13px] tabular ${met === r.checks.length ? "text-teal" : "text-text-2"}`}>
                      {t("conditionsMet", { met, total: r.checks.length })}
                    </span>
                  </div>
                  <div className="flex gap-1" aria-hidden>
                    {r.checks.map((c, i) => (
                      <span key={i} className={`h-1.5 flex-1 rounded-full ${c.ok ? "bg-teal" : "bg-white/[0.08]"}`} />
                    ))}
                  </div>
                  <ul className="grid gap-x-6 gap-y-1.5 text-[13px] sm:grid-cols-2">
                    {r.checks.map((c, i) => (
                      <li key={i} className={`flex items-center gap-2 ${c.ok ? "text-text" : "text-text-2"}`}>
                        <span className={`text-[12px] ${c.ok ? "text-teal" : "text-danger/80"}`} aria-label={c.ok ? t("yes") : t("no")}>
                          {c.ok ? "✓" : "✕"}
                        </span>
                        {checkName(c.name)}
                      </li>
                    ))}
                  </ul>
                </div>
              );
            })
          ) : (
            <p className="text-sm text-text-2">{t("readinessNone")}</p>
          )}
        </article>

        <article className="card flex flex-col gap-3 p-6 sm:p-7">
          <div className="flex items-center justify-between gap-3">
            <h2 className="text-[17px] font-semibold">{t("watchlist")}</h2>
            <Link href="/market" className="text-[13px] text-primary hover:text-[#f0cd8a]">
              {t("openMarket")}
            </Link>
          </div>
          <ul className="flex flex-col">
            {(market.ok ? market.data : []).map((m) => (
              <li key={m.symbol} className="flex items-center justify-between gap-3 border-b border-line/70 py-3 last:border-0">
                <div className="flex min-w-0 flex-col">
                  <span className="text-[14px] font-medium">{m.symbol.split("/")[0]}</span>
                  <span className="truncate text-[12px] text-text-2">{regimeText(m.h1.regime)}</span>
                </div>
                <div className="flex flex-col items-end">
                  <span className="font-mono text-[14px] tabular">{m.ticker ? f.number(m.ticker.last, { maximumSignificantDigits: 6 }) : "—"}</span>
                  {m.ticker?.change_pct != null && (
                    <span className={`font-mono text-[12px] tabular ${m.ticker.change_pct >= 0 ? "text-teal" : "text-danger"}`}>
                      {m.ticker.change_pct >= 0 ? "+" : ""}
                      {f.number(m.ticker.change_pct, { maximumFractionDigits: 2 })} %
                    </span>
                  )}
                </div>
              </li>
            ))}
          </ul>
          {fg && (
            <p className="mt-auto text-[12px] text-text-2">
              {t("fearGreedShort", { value: fg.value })} · {t.has(`fg.${fg.label}`) ? t(`fg.${fg.label}`) : fg.label}
            </p>
          )}
        </article>
      </section>

      <section className="card flex flex-col gap-4 p-6 sm:p-7">
        <div className="flex items-center justify-between gap-3">
          <h2 className="text-[17px] font-semibold">{t("events")}</h2>
          <Link href="/trades" className="text-[13px] text-primary hover:text-[#f0cd8a]">
            {t("allHistory")}
          </Link>
        </div>
        {d.events.length ? (
          <ol className="flex flex-col">
            {d.events.slice(0, 8).map((e: BotEvent, i) => {
              const s = EVENT_STYLE[e.kind] ?? EVENT_STYLE.settings;
              return (
                <li key={i} className="flex items-center gap-4 border-b border-line/70 py-3.5 last:border-0">
                  <span className={`flex size-[34px] shrink-0 items-center justify-center rounded-[10px] ${TONE[s.tone]}`}>
                    <s.Icon className="size-4" aria-hidden />
                  </span>
                  <span className={`min-w-0 flex-1 text-[14px] ${e.kind === "rejected" ? "text-text-2" : ""}`}>{e.message}</span>
                  <span className="shrink-0 font-mono text-[12px] text-text-2 tabular">
                    {f.dateTime(new Date(e.time), { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}
                  </span>
                </li>
              );
            })}
          </ol>
        ) : (
          <p className="text-sm text-text-2">{t("noEvents")}</p>
        )}
      </section>

      <p className="px-1 text-[12px] leading-relaxed text-text-2/80">{t("disclaimer")}</p>
    </div>
  );
}
