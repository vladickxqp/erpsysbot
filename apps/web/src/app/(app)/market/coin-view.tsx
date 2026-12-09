"use client";

import { ArrowLeft, Star } from "lucide-react";
import Link from "next/link";
import { useFormatter, useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { CoinIcon } from "@/components/ui/coin-icon";
import { Badge, Panel } from "@/components/ui/panel";
import { api } from "@/lib/api-client";
import type { FrameAnalysis, MarketRow } from "@/lib/trade-types";
import { AnalystReport } from "./analyst-report";
import { CandleChart, type CandleRow, type ChartTrade } from "./candle-chart";
import { REGIME_TONE } from "./market-view";
import { PriceAlerts } from "./price-alerts";

const TIMEFRAMES = ["15m", "1h", "4h", "1d"] as const;
type Candles = { candles: CandleRow[]; source: string | null; last_sync_at: string | null };
type Ticker = { symbol: string; last: number | null; change_pct: number | null; quote_volume: number | null };

/** One coin on its own page: price, the chart with the bot's trades, the computed analysis, alerts. */
export function CoinView({ symbol, initial }: { symbol: string; initial: MarketRow | null }) {
  const t = useTranslations("market");
  const tr = useTranslations("regimes");
  const f = useFormatter();
  const [row, setRow] = useState(initial);
  const [ticker, setTicker] = useState<Ticker | null>(
    initial?.ticker ? { symbol, last: initial.ticker.last, change_pct: initial.ticker.change_pct, quote_volume: initial.ticker.quote_volume ?? null } : null,
  );
  const [tf, setTf] = useState<(typeof TIMEFRAMES)[number]>("1h");
  const [loaded, setLoaded] = useState<(Candles & { tf: string }) | null>(null);
  const [trades, setTrades] = useState<ChartTrade[]>([]);
  const [fav, setFav] = useState(false);
  const base = symbol.split("/")[0];

  useEffect(() => {
    let alive = true;
    const load = () => {
      api<{ rows: Ticker[] }>("/market/tickers")
        .then((r) => alive && setTicker(r.rows.find((x) => x.symbol === symbol) ?? null))
        .catch(() => undefined);
      api<MarketRow[]>("/market/overview")
        .then((r) => alive && setRow(r.find((x) => x.symbol === symbol) ?? null))
        .catch(() => undefined);
    };
    load();
    api<string[]>("/me/favorites").then((r) => alive && setFav(r.includes(symbol))).catch(() => undefined);
    api<ChartTrade[]>(`/trades?symbol=${encodeURIComponent(symbol)}&with_open=true`)
      .then((r) => alive && setTrades(r.slice(0, 50)))
      .catch(() => undefined);
    const id = setInterval(load, 30_000);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, [symbol]);

  useEffect(() => {
    let alive = true;
    api<Candles>(`/market/candles?symbol=${encodeURIComponent(symbol)}&tf=${tf}&limit=300`)
      .then((c) => alive && setLoaded({ ...c, tf }))
      .catch(() => alive && setLoaded({ candles: [], source: null, last_sync_at: null, tf }));
    return () => {
      alive = false;
    };
  }, [symbol, tf]);

  const toggleFav = () => {
    const on = !fav;
    setFav(on);
    api(on ? "/me/favorites" : `/me/favorites?symbol=${encodeURIComponent(symbol)}`, {
      method: on ? "POST" : "DELETE",
      body: on ? { symbol } : undefined,
    }).catch(() => setFav(!on));
  };

  const candles = loaded && loaded.tf === tf ? loaded : null; // null while the chosen timeframe loads
  const price = (v: number | null | undefined) => (v == null ? "—" : f.number(v, { maximumSignificantDigits: 7 }));
  const a: FrameAnalysis | undefined = row ? (tf === "4h" || tf === "1d" ? row.h4 : row.h1) : undefined;
  const chg = ticker?.change_pct ?? null;
  const regime = row?.h4.regime;
  const tiles = [
    { label: `${t("rsi")} ${tf === "4h" || tf === "1d" ? "4h" : "1h"}`, value: a?.rsi14 == null ? "—" : f.number(a.rsi14, { maximumFractionDigits: 1 }) },
    { label: t("atr"), value: a?.atr_pct == null ? "—" : `${f.number(a.atr_pct, { maximumFractionDigits: 2 })} %` },
    { label: t("adx"), value: a?.adx == null ? "—" : f.number(a.adx, { maximumFractionDigits: 1 }) },
    { label: t("volume"), value: ticker?.quote_volume ? f.number(ticker.quote_volume, { notation: "compact", maximumFractionDigits: 1 }) : "—" },
  ];

  return (
    <div className="flex flex-col gap-5">
      <Link href="/market" className="inline-flex w-fit items-center gap-1.5 text-[13px] text-text-2 hover:text-text">
        <ArrowLeft className="size-4" aria-hidden />
        {t("title")}
      </Link>

      <section className="card flex flex-wrap items-center gap-5 p-5 sm:p-7">
        <CoinIcon symbol={symbol} size={52} />
        <div className="flex min-w-0 flex-1 flex-col gap-1.5">
          <h1 className="flex flex-wrap items-baseline gap-2 text-[28px] font-semibold leading-none tracking-[-0.02em]">
            {base}
            <span className="text-[16px] font-normal text-text-2">/ USDT</span>
          </h1>
          <div className="flex flex-wrap items-center gap-2">
            {regime ? <Badge tone={REGIME_TONE[regime.label] ?? "neutral"}>{tr(regime.label)}</Badge> : <Badge>{t("notTrackedShort")}</Badge>}
            <button
              type="button"
              onClick={toggleFav}
              aria-pressed={fav}
              aria-label={t("favorite")}
              className={`inline-flex h-7 items-center gap-1.5 rounded-full px-3 text-[12px] ${fav ? "bg-primary/15 text-primary" : "bg-white/[0.05] text-text-2 hover:text-text"}`}
            >
              <Star className="size-3.5" fill={fav ? "currentColor" : "none"} aria-hidden />
              {t("favorite")}
            </button>
          </div>
        </div>
        <div className="flex flex-col items-end gap-1.5">
          <span className="font-mono text-[34px] font-medium leading-none tracking-[-0.02em] tabular sm:text-[40px]">{price(ticker?.last)}</span>
          {chg !== null && (
            <span className={`rounded-full px-2.5 py-0.5 font-mono text-[13px] tabular ${chg >= 0 ? "bg-teal/12 text-teal" : "bg-danger/12 text-danger"}`}>
              {chg >= 0 ? "+" : "−"}
              {f.number(Math.abs(chg), { maximumFractionDigits: 2 })} % · {t("change24h")}
            </span>
          )}
        </div>
      </section>

      <section className="card flex flex-col gap-3 p-3 sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-2 px-1">
          <span className="text-[13px] text-text-2">
            {t("source")}: {candles?.source ?? "—"}
            {candles?.last_sync_at ? ` · ${f.dateTime(new Date(candles.last_sync_at), { timeStyle: "short" })}` : ""}
          </span>
          <div className="flex rounded-[12px] border border-line bg-bg-2 p-1" role="group" aria-label={t("timeframe")}>
            {TIMEFRAMES.map((x) => (
              <button
                key={x}
                type="button"
                aria-pressed={tf === x}
                onClick={() => setTf(x)}
                className={`h-8 rounded-[9px] px-3 font-mono text-[12px] ${tf === x ? "bg-primary/15 text-primary" : "text-text-2 hover:text-text"}`}
              >
                {x}
              </button>
            ))}
          </div>
        </div>
        <div className="overflow-hidden rounded-[14px] bg-[radial-gradient(120%_80%_at_50%_0%,rgb(226_184_102/0.06),transparent_60%)]">
          {candles === null ? (
            <div className="h-[340px] motion-safe:animate-pulse bg-white/[0.02] sm:h-[480px]" />
          ) : candles.candles.length ? (
            <CandleChart rows={candles.candles} levels={a?.enough_data ? a.levels : undefined} trades={trades} height="h-[340px] sm:h-[480px]" />
          ) : (
            <p className="py-24 text-center text-sm text-text-2">{t("noData")}</p>
          )}
        </div>
      </section>

      <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {tiles.map((x) => (
          <div key={x.label} className="card flex flex-col gap-1 px-4 py-3">
            <dt className="text-[12px] text-text-2">{x.label}</dt>
            <dd className="font-mono text-[18px] tabular">{x.value}</dd>
          </div>
        ))}
      </dl>

      <div className="grid gap-4 lg:grid-cols-[1fr_380px]">
        <Panel title={t("computed")}>
          {a?.enough_data ? (
            <dl className="space-y-2 text-sm">
              <Row label={t("regime")}>
                <span className="text-right">
                  <Badge tone={REGIME_TONE[a.regime!.label] ?? "neutral"}>{tr(a.regime!.label)}</Badge>
                  <span className="mt-1 block text-[11px] text-text-2">{t("confidence", { pct: Math.round(a.regime!.confidence * 100) })}</span>
                </span>
              </Row>
              <Row label={t("ema")}>
                {price(a.ema20)} / {price(a.ema50)} / {price(a.ema200)}
              </Row>
              <Row label={t("macd")}>{a.macd_hist == null ? "—" : f.number(a.macd_hist, { maximumSignificantDigits: 4 })}</Row>
              <Row label={t("structure")}>{a.structure}</Row>
              <Row label={t("support")}>{a.levels?.support.map((x) => price(x)).join(" · ") || "—"}</Row>
              <Row label={t("resistance")}>{a.levels?.resistance.map((x) => price(x)).join(" · ") || "—"}</Row>
              {a.regime!.conflicts.length > 0 && (
                <Row label={t("conflicts")}>
                  {a.regime!.conflicts.map((c) => (t.has(`conflictNames.${c}`) ? t(`conflictNames.${c}`) : c)).join(", ")}
                </Row>
              )}
              {a.candle_time && (
                <p className="pt-2 text-[11px] text-text-2">
                  {t("updated", { time: f.dateTime(new Date(a.candle_time), { dateStyle: "short", timeStyle: "short" }) })}
                </p>
              )}
            </dl>
          ) : (
            <p className="text-sm text-text-2">{row ? t("noData") : t("notTracked")}</p>
          )}
        </Panel>
        <PriceAlerts symbol={symbol} last={ticker?.last ?? null} />
      </div>
      {row && <AnalystReport symbol={symbol} />}
    </div>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-3 border-b border-line/60 pb-2 last:border-0">
      <dt className="text-text-2">{label}</dt>
      <dd className="text-right font-mono text-[13px] tabular">{children}</dd>
    </div>
  );
}
