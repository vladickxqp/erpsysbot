"use client";

import { Star } from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { AnalystReport } from "./analyst-report";
import { Badge, Panel } from "@/components/ui/panel";
import { CoinIcon } from "@/components/ui/coin-icon";
import { matches, SearchBox } from "@/components/ui/search";
import { api } from "@/lib/api-client";
import type { FrameAnalysis, MarketRow } from "@/lib/trade-types";
import { CandleChart, type CandleRow, type ChartTrade } from "./candle-chart";
import { PriceAlerts } from "./price-alerts";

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
type Coin = { symbol: string; base: string | null; last: number | null; change_pct: number | null; quote_volume: number | null };
type Sort = "volume" | "up" | "down" | "name";
const SHOWN = 100;

export function MarketView({ initial, initialSymbol }: { initial: MarketRow[]; initialSymbol?: string }) {
  const t = useTranslations("market");
  const tr = useTranslations("regimes");
  const f = useFormatter();
  const [rows, setRows] = useState(initial);
  const [symbol, setSymbol] = useState(initialSymbol || (initial[0]?.symbol ?? "BTC/USDT"));
  const [q, setQ] = useState("");
  const tracked = initial.some((r) => r.symbol === symbol);
  const [tab, setTab] = useState<"tracked" | "favorites" | "all">(tracked ? "tracked" : "all");
  const [coins, setCoins] = useState<Coin[] | null>(null);
  const [sort, setSort] = useState<Sort>("volume");
  const [favs, setFavs] = useState<string[]>([]);
  useEffect(() => {
    let alive = true;
    api<string[]>("/me/favorites")
      .then((r) => alive && setFavs(r))
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, []);
  const toggleFav = (s: string) => {
    const on = favs.includes(s);
    setFavs(on ? favs.filter((x) => x !== s) : [...favs, s].sort());
    api<string[]>(on ? `/me/favorites?symbol=${encodeURIComponent(s)}` : "/me/favorites", {
      method: on ? "DELETE" : "POST",
      body: on ? undefined : { symbol: s },
    })
      .then(setFavs)
      .catch(() => setFavs(favs));
  };
  const star = (s: string) => (
    <button
      type="button"
      onClick={(e) => {
        e.stopPropagation();
        toggleFav(s);
      }}
      aria-pressed={favs.includes(s)}
      aria-label={t("favorite")}
      className={`mr-1.5 -ml-1 inline-flex rounded-sm p-1 align-middle ${favs.includes(s) ? "text-primary" : "text-text-2/50 hover:text-text-2"}`}
    >
      <Star className="size-3.5" fill={favs.includes(s) ? "currentColor" : "none"} />
    </button>
  );

  useEffect(() => {
    if (tab === "tracked") return;
    const load = () => api<{ rows: Coin[] }>("/market/tickers").then((r) => setCoins(r.rows)).catch(() => undefined);
    load();
    const id = setInterval(load, 60_000);
    return () => clearInterval(id);
  }, [tab]);

  const shownRows = rows.filter((r) => matches(q, r.symbol));
  const found = useMemo(() => {
    const list = (coins ?? []).filter((c) => matches(q, c.symbol) && (tab !== "favorites" || favs.includes(c.symbol)));
    const query = q.trim().toLowerCase();
    const by: Record<Sort, (a: Coin, b: Coin) => number> = {
      volume: (a, b) => (b.quote_volume ?? 0) - (a.quote_volume ?? 0),
      up: (a, b) => (b.change_pct ?? -1e9) - (a.change_pct ?? -1e9),
      down: (a, b) => (a.change_pct ?? 1e9) - (b.change_pct ?? 1e9),
      name: (a, b) => a.symbol.localeCompare(b.symbol),
    };
    // an exact coin name ("btc") comes first, then the chosen order
    return list.sort((a, b) => Number(b.base?.toLowerCase() === query) - Number(a.base?.toLowerCase() === query) || by[sort](a, b));
  }, [coins, q, sort, tab, favs]);
  const [tf, setTf] = useState<(typeof TIMEFRAMES)[number]>("1h");
  const [candles, setCandles] = useState<Candles | null>(null);
  const [trades, setTrades] = useState<ChartTrade[]>([]);

  useEffect(() => {
    let alive = true;
    api<ChartTrade[]>(`/trades?symbol=${encodeURIComponent(symbol)}&with_open=true`)
      .then((r) => alive && setTrades(r.slice(0, 50)))
      .catch(() => alive && setTrades([]));
    return () => {
      alive = false;
    };
  }, [symbol]);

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

  const change = (v: number | null | undefined) =>
    v === null || v === undefined ? (
      "—"
    ) : (
      <span className={v >= 0 ? "text-teal" : "text-danger"}>{`${v >= 0 ? "+" : ""}${f.number(v, { maximumFractionDigits: 2 })} %`}</span>
    );

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-2">
        <SearchBox value={q} onChange={setQ} placeholder={t("search")} className="min-w-0 flex-1 basis-60" />
        <div className="flex rounded-[12px] border border-line bg-bg-2 p-1" role="group">
          {(["tracked", "favorites", "all"] as const).map((x) => (
            <button
              key={x}
              type="button"
              aria-pressed={tab === x}
              onClick={() => setTab(x)}
              className={`h-9 rounded-[9px] px-3 text-[13px] ${tab === x ? "bg-primary/15 font-medium text-primary" : "text-text-2 hover:text-text"}`}
            >
              {t(`tabs.${x}`)}
              <span className="ml-1.5 font-mono text-[11px] opacity-70">{x === "tracked" ? rows.length : x === "favorites" ? favs.length : (coins?.length ?? "…")}</span>
            </button>
          ))}
        </div>
      </div>

      {tab !== "tracked" ? (
        <div className="card">
          <div className="flex flex-wrap items-center gap-1 border-b border-line px-3 py-2 text-[12px]">
            {(["volume", "up", "down", "name"] as const).map((x) => (
              <button
                key={x}
                type="button"
                aria-pressed={sort === x}
                onClick={() => setSort(x)}
                className={`h-7 rounded-full px-2.5 ${sort === x ? "bg-primary/15 text-primary" : "text-text-2 hover:text-text"}`}
              >
                {t(`sort.${x}`)}
              </button>
            ))}
            {coins && (
              <span className="ml-auto text-text-2">{t("shown", { n: Math.min(SHOWN, found.length), total: found.length })}</span>
            )}
          </div>
          {coins === null ? (
            <p className="py-10 text-center text-sm text-text-2">{t("loading")}</p>
          ) : found.length === 0 ? (
            <p className="py-10 text-center text-sm text-text-2">{tab === "favorites" && !q ? t("noFavorites") : t("nothing")}</p>
          ) : (
            <div className="max-h-[420px] overflow-y-auto">
              <table className="w-full text-sm">
                <thead className="sticky top-0 bg-surface text-left text-[11px] uppercase tracking-[0.08em] text-text-2">
                  <tr className="border-b border-line">
                    <th className="px-3 py-2 font-semibold" />
                    <th className="px-3 py-2 text-right font-semibold">{t("price")}</th>
                    <th className="px-3 py-2 text-right font-semibold">{t("change")}</th>
                    <th className="hidden px-3 py-2 text-right font-semibold sm:table-cell">{t("volume")}</th>
                  </tr>
                </thead>
                <tbody className="font-mono tabular">
                  {found.slice(0, SHOWN).map((c) => (
                    <tr
                      key={c.symbol}
                      onClick={() => setSymbol(c.symbol)}
                      className={`cursor-pointer border-b border-line/60 last:border-0 ${c.symbol === symbol ? "bg-primary/10" : "hover:bg-panel/60"}`}
                    >
                      <td className="px-3 py-2 font-sans font-semibold">
                        {star(c.symbol)}
                        <CoinIcon symbol={c.symbol} size={22} className="mr-2 align-middle" />
                        {c.symbol.replace("/USDT", "")}
                        <span className="font-normal text-text-2">/USDT</span>
                        {rows.some((r) => r.symbol === c.symbol) && <span className="ml-2 text-[11px] font-normal text-primary">●</span>}
                      </td>
                      <td className="px-3 py-2 text-right">{price(c.last)}</td>
                      <td className="px-3 py-2 text-right">{change(c.change_pct)}</td>
                      <td className="hidden px-3 py-2 text-right sm:table-cell">
                        {c.quote_volume ? f.number(c.quote_volume, { notation: "compact", maximumFractionDigits: 1 }) : "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      ) : shownRows.length === 0 ? (
        <p className="card py-10 text-center text-sm text-text-2">
          {t("nothingTracked")}{" "}
          <button type="button" className="text-primary hover:underline" onClick={() => setTab("all")}>
            {t("searchAll")}
          </button>
        </p>
      ) : (
      <div className="overflow-x-auto card">
        <table className="w-full text-sm md:min-w-[820px]">
          <thead className="text-left text-[11px] uppercase tracking-[0.08em] text-text-2">
            <tr className="border-b border-line">
              <th className="px-3 py-2.5 font-semibold" />
              <th className="px-3 py-2.5 text-right font-semibold">{t("price")}</th>
              <th className="px-3 py-2.5 text-right font-semibold">{t("change")}</th>
              <th className="hidden px-3 py-2.5 text-right font-semibold sm:table-cell">{t("volume")}</th>
              <th className="px-3 py-2.5 font-semibold">{t("regime")} 4h</th>
              <th className="hidden px-3 py-2.5 text-right font-semibold md:table-cell">{t("rsi")} 1h</th>
              <th className="hidden px-3 py-2.5 text-right font-semibold md:table-cell">{t("atr")} 1h</th>
              <th className="hidden px-3 py-2.5 text-right font-semibold md:table-cell">{t("adx")} 4h</th>
            </tr>
          </thead>
          <tbody className="font-mono tabular">
            {shownRows.map((r) => {
              const change = r.ticker?.change_pct ?? null;
              const active = r.symbol === symbol;
              return (
                <tr
                  key={r.symbol}
                  onClick={() => setSymbol(r.symbol)}
                  className={`cursor-pointer border-b border-line last:border-0 ${active ? "bg-primary/10" : "hover:bg-panel/60"}`}
                >
                  <td className="px-3 py-2.5 font-sans font-semibold">
                    {star(r.symbol)}
                    <CoinIcon symbol={r.symbol} size={22} className="mr-2 align-middle" />
                    {r.symbol.replace("/USDT", "")}
                    <span className="font-normal text-text-2">/USDT</span>
                  </td>
                  <td className="px-3 py-2.5 text-right">{r.ticker ? price(r.ticker.last) : <span className="text-text-2">—</span>}</td>
                  <td className={`px-3 py-2.5 text-right ${change === null ? "" : change >= 0 ? "text-teal" : "text-danger"}`}>
                    {change === null ? "—" : `${change >= 0 ? "+" : ""}${f.number(change, { maximumFractionDigits: 2 })} %`}
                  </td>
                  <td className="hidden px-3 py-2.5 text-right sm:table-cell">
                    {r.ticker?.quote_volume ? f.number(r.ticker.quote_volume, { notation: "compact", maximumFractionDigits: 1 }) : "—"}
                  </td>
                  <td className="px-3 py-2.5 font-sans">
                    {r.h4.regime ? <Badge tone={REGIME_TONE[r.h4.regime.label] ?? "neutral"}>{tr(r.h4.regime.label)}</Badge> : "—"}
                  </td>
                  <td className="hidden px-3 py-2.5 text-right md:table-cell">{r.h1.rsi14 == null ? "—" : f.number(r.h1.rsi14, { maximumFractionDigits: 1 })}</td>
                  <td className="hidden px-3 py-2.5 text-right md:table-cell">{r.h1.atr_pct == null ? "—" : `${f.number(r.h1.atr_pct, { maximumFractionDigits: 2 })} %`}</td>
                  <td className="hidden px-3 py-2.5 text-right md:table-cell">{r.h4.adx == null ? "—" : f.number(r.h4.adx, { maximumFractionDigits: 1 })}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      )}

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
            <CandleChart rows={candles.candles} levels={a?.enough_data ? a.levels : undefined} trades={trades} />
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
            <p className="text-sm text-text-2">{tracked ? t("noData") : t("notTracked")}</p>
          )}
        </Panel>
      </div>
      <PriceAlerts
        symbol={symbol}
        last={selected?.ticker?.last ?? coins?.find((c) => c.symbol === symbol)?.last ?? null}
      />
      {tracked && <AnalystReport symbol={symbol} />}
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
