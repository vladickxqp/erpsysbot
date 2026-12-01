"use client";

import { useFormatter, useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { AnalystReport } from "./analyst-report";
import { Badge, Panel } from "@/components/ui/panel";
import { api } from "@/lib/api-client";
import type { FrameAnalysis, MarketRow } from "@/lib/trade-types";
import { CandleChart, type CandleRow } from "./candle-chart";

const TIMEFRAMES = ["15m", "1h", "4h", "1d"] as const;
const REGIME_TONE: Record<string, "teal" | "danger" | "warn" | "neutral" | "primary"> = {
  strong_uptrend: "teal",
  weak_uptrend: "teal",
  strong_downtrend: "danger",
  weak_downtrend: "danger",
  sideways: "neutral",
  high_volatility: "warn",
  low_volatility: "primary",
  uncertain: "neutral",
};

type Candles = { candles: CandleRow[]; source: string | null; last_sync_at: string | null };

export function MarketView({ initial }: { initial: MarketRow[] }) {
  const t = useTranslations("market");
  const tr = useTranslations("regimes");
  const f = useFormatter();
  const [rows, setRows] = useState(initial);
  const [symbol, setSymbol] = useState(initial[0]?.symbol ?? "BTC/USDT");
  const [tf, setTf] = useState<(typeof TIMEFRAMES)[number]>("1h");
  const [candles, setCandles] = useState<Candles | null>(null);

  useEffect(() => {
    const id = setInterval(() => {
      api<MarketRow[]>("/market/overview").then(setRows).catch(() => undefined);
    }, 60_000);
    return () => clearInterval(id);
  }, []);

  useEffect(() => {
    let alive = true;
    api<Candles>(`/market/candles?symbol=${encodeURIComponent(symbol)}&tf=${tf}&limit=300`)
      .then((c) => alive && setCandles(c))
      .catch(() => alive && setCandles(null));
    return () => {
      alive = false;
    };
  }, [symbol, tf]);

  const price = (v: number | null | undefined) => (v === null || v === undefined ? "—" : f.number(v, { maximumSignificantDigits: 7 }));
  const selected = rows.find((r) => r.symbol === symbol);
  const a: FrameAnalysis | undefined = selected ? (tf === "4h" || tf === "1d" ? selected.h4 : selected.h1) : undefined;

  return (
    <div className="space-y-5">
      <div className="overflow-x-auto rounded-md border border-line bg-surface">
        <table className="w-full min-w-[820px] text-sm">
          <thead className="text-left text-[11px] uppercase tracking-[0.08em] text-text-2">
            <tr className="border-b border-line">
              <th className="px-3 py-2.5 font-semibold" />
              <th className="px-3 py-2.5 text-right font-semibold">{t("price")}</th>
              <th className="px-3 py-2.5 text-right font-semibold">{t("change")}</th>
              <th className="px-3 py-2.5 text-right font-semibold">{t("volume")}</th>
              <th className="px-3 py-2.5 font-semibold">{t("regime")} 4h</th>
              <th className="px-3 py-2.5 text-right font-semibold">{t("rsi")} 1h</th>
              <th className="px-3 py-2.5 text-right font-semibold">{t("atr")} 1h</th>
              <th className="px-3 py-2.5 text-right font-semibold">{t("adx")} 4h</th>
            </tr>
          </thead>
          <tbody className="font-mono tabular">
            {rows.map((r) => {
              const change = r.ticker?.change_pct ?? null;
              const active = r.symbol === symbol;
              return (
                <tr
                  key={r.symbol}
                  onClick={() => setSymbol(r.symbol)}
                  className={`cursor-pointer border-b border-line last:border-0 ${active ? "bg-primary/10" : "hover:bg-panel/60"}`}
                >
                  <td className="px-3 py-2.5 font-sans font-semibold">{r.symbol}</td>
                  <td className="px-3 py-2.5 text-right">{r.ticker ? price(r.ticker.last) : <span className="text-text-2">—</span>}</td>
                  <td className={`px-3 py-2.5 text-right ${change === null ? "" : change >= 0 ? "text-teal" : "text-danger"}`}>
                    {change === null ? "—" : `${change >= 0 ? "+" : ""}${f.number(change, { maximumFractionDigits: 2 })} %`}
                  </td>
                  <td className="px-3 py-2.5 text-right">
                    {r.ticker?.quote_volume ? f.number(r.ticker.quote_volume, { notation: "compact", maximumFractionDigits: 1 }) : "—"}
                  </td>
                  <td className="px-3 py-2.5 font-sans">
                    {r.h4.regime ? <Badge tone={REGIME_TONE[r.h4.regime.label] ?? "neutral"}>{tr(r.h4.regime.label)}</Badge> : "—"}
                  </td>
                  <td className="px-3 py-2.5 text-right">{r.h1.rsi14 == null ? "—" : f.number(r.h1.rsi14, { maximumFractionDigits: 1 })}</td>
                  <td className="px-3 py-2.5 text-right">{r.h1.atr_pct == null ? "—" : `${f.number(r.h1.atr_pct, { maximumFractionDigits: 2 })} %`}</td>
                  <td className="px-3 py-2.5 text-right">{r.h4.adx == null ? "—" : f.number(r.h4.adx, { maximumFractionDigits: 1 })}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <div className="grid gap-4 xl:grid-cols-[1fr_320px]">
        <Panel
          title={symbol}
          action={
            <div className="flex gap-1" role="group" aria-label={t("timeframe")}>
              {TIMEFRAMES.map((x) => (
                <button
                  key={x}
                  type="button"
                  aria-pressed={tf === x}
                  onClick={() => setTf(x)}
                  className={`h-7 rounded-sm px-2 font-mono text-[12px] ${tf === x ? "bg-primary/15 text-primary" : "text-text-2 hover:text-text"}`}
                >
                  {x}
                </button>
              ))}
            </div>
          }
        >
          {candles && candles.candles.length ? (
            <CandleChart rows={candles.candles} levels={a?.enough_data ? a.levels : undefined} />
          ) : (
            <p className="py-20 text-center text-sm text-text-2">{t("noData")}</p>
          )}
          <p className="mt-2 text-[11px] text-text-2">
            {t("source")}: {candles?.source ?? "—"}
            {candles?.last_sync_at ? ` · ${f.dateTime(new Date(candles.last_sync_at), { dateStyle: "short", timeStyle: "short" })}` : ""}
          </p>
        </Panel>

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
              <Row label={t("rsi")}>{a.rsi14 == null ? "—" : f.number(a.rsi14, { maximumFractionDigits: 1 })}</Row>
              <Row label={t("macd")}>{a.macd_hist == null ? "—" : f.number(a.macd_hist, { maximumSignificantDigits: 4 })}</Row>
              <Row label={t("atr")}>{a.atr_pct == null ? "—" : `${f.number(a.atr_pct, { maximumFractionDigits: 2 })} %`}</Row>
              <Row label={t("adx")}>{a.adx == null ? "—" : f.number(a.adx, { maximumFractionDigits: 1 })}</Row>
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
            <p className="text-sm text-text-2">{t("noData")}</p>
          )}
        </Panel>
      </div>
      <AnalystReport symbol={symbol} />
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
