"use client";

import { Star } from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { Badge } from "@/components/ui/panel";
import { CoinIcon } from "@/components/ui/coin-icon";
import { matches, SearchBox } from "@/components/ui/search";
import { api } from "@/lib/api-client";
import { coinHref } from "@/lib/coins";
import type { MarketRow } from "@/lib/trade-types";

export const REGIME_TONE: Record<string, "teal" | "danger" | "warn" | "neutral" | "primary"> = {
  strong_uptrend: "teal",
  weak_uptrend: "teal",
  strong_downtrend: "danger",
  weak_downtrend: "danger",
  sideways: "neutral",
  high_volatility: "warn",
  low_volatility: "primary",
  uncertain: "neutral",
};

type Coin = { symbol: string; base: string | null; last: number | null; change_pct: number | null; quote_volume: number | null };
type Sort = "volume" | "up" | "down" | "name";
const SHOWN = 100;

/** The coin list: the coins the bot watches, favourites, or every USDT coin of the exchange. A click opens the
 *  coin's own page with the chart. */
export function MarketView({ initial }: { initial: MarketRow[] }) {
  const t = useTranslations("market");
  const tr = useTranslations("regimes");
  const f = useFormatter();
  const [rows, setRows] = useState(initial);
  const router = useRouter();
  const open = (s: string) => router.push(coinHref(s));
  const [q, setQ] = useState("");
  const [tab, setTab] = useState<"tracked" | "favorites" | "all">("tracked");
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
  useEffect(() => {
    const id = setInterval(() => {
      api<MarketRow[]>("/market/overview").then(setRows).catch(() => undefined);
    }, 60_000);
    return () => clearInterval(id);
  }, []);

  const price = (v: number | null | undefined) => (v === null || v === undefined ? "—" : f.number(v, { maximumSignificantDigits: 7 }));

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
                      onClick={() => open(c.symbol)}
                      className="cursor-pointer border-b border-line/60 last:border-0 hover:bg-panel/60"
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
              return (
                <tr
                  key={r.symbol}
                  onClick={() => open(r.symbol)}
                  className="cursor-pointer border-b border-line last:border-0 hover:bg-panel/60"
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

    </div>
  );
}
