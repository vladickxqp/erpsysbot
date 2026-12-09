"use client";

import { CornerDownLeft, Search } from "lucide-react";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useRef, useState } from "react";
import { CoinIcon } from "@/components/ui/coin-icon";
import { api } from "@/lib/api-client";
import { coinHref } from "@/lib/coins";

type Page = { href: string; key: string };
type Coin = { symbol: string; base: string | null; change_pct: number | null };

const MAX_COINS = 8;

/** Ctrl+K (or the search button): jump to a section or straight to a coin's chart. */
export function QuickSearch({ pages }: { pages: Page[] }) {
  const t = useTranslations("nav");
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [coins, setCoins] = useState<Coin[] | null>(null);
  const [tracked, setTracked] = useState<string[]>([]);
  const [active, setActive] = useState(0);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen((o) => !o);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    if (!open) return;
    input.current?.focus();
    if (coins === null) {
      Promise.all([
        api<{ tracked: string[]; rows: Coin[] }>("/market/tickers"),
        api<string[]>("/me/favorites").catch(() => [] as string[]),
      ])
        .then(([r, favs]) => {
          setCoins(r.rows);
          setTracked([...favs, ...r.tracked.filter((s) => !favs.includes(s))]);
        })
        .catch(() => setCoins([]));
    }
  }, [open, coins]);

  const results = useMemo(() => {
    const query = q.trim().toLowerCase();
    const pageHits = pages
      .filter((p) => !query || t(p.key).toLowerCase().includes(query))
      .map((p) => ({ kind: "page" as const, href: p.href, label: t(p.key), sub: "" }));
    const pool = coins ?? [];
    const coinHits = (query
      ? pool.filter((c) => c.symbol.toLowerCase().includes(query))
          .sort((a, b) => Number(b.base?.toLowerCase() === query) - Number(a.base?.toLowerCase() === query))
      : tracked.map((s) => pool.find((c) => c.symbol === s)).filter((c): c is Coin => c !== undefined)
    )
      .slice(0, MAX_COINS)
      .map((c) => ({
        kind: "coin" as const,
        href: coinHref(c.symbol),
        label: c.symbol,
        sub: c.change_pct === null ? "" : `${c.change_pct >= 0 ? "+" : ""}${c.change_pct.toFixed(2)} %`,
      }));
    return [...pageHits, ...coinHits];
  }, [q, pages, coins, tracked, t]);

  const close = () => {
    setOpen(false);
    setQ("");
    setActive(0);
  };
  const go = (href: string) => {
    close();
    router.push(href);
  };

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="inline-flex h-8 items-center gap-2 rounded-full border border-line px-3 text-[13px] text-text-2 hover:border-line-strong hover:text-text"
        aria-label={t("search")}
      >
        <Search className="size-4" aria-hidden />
        <span className="hidden sm:inline">{t("search")}</span>
        <kbd className="hidden rounded border border-line px-1.5 font-mono text-[10px] lg:inline">Ctrl K</kbd>
      </button>
      {open && (
        <div className="fixed inset-0 z-50 flex items-start justify-center px-4 pt-[12vh]" role="dialog" aria-modal="true" aria-label={t("search")}>
          <button type="button" className="absolute inset-0 bg-bg/75 backdrop-blur-sm" aria-label={t("close")} onClick={close} />
          <div className="relative w-full max-w-lg overflow-hidden rounded-2xl border border-line-strong bg-bg-2 shadow-2xl">
            <div className="flex items-center gap-3 border-b border-line px-4">
              <Search className="size-4 text-text-2" aria-hidden />
              <input
                ref={input}
                value={q}
                onChange={(e) => {
                  setQ(e.target.value);
                  setActive(0);
                }}
                onKeyDown={(e) => {
                  if (e.key === "Escape") close();
                  else if (e.key === "ArrowDown") {
                    e.preventDefault();
                    setActive((a) => Math.min(a + 1, results.length - 1));
                  } else if (e.key === "ArrowUp") {
                    e.preventDefault();
                    setActive((a) => Math.max(a - 1, 0));
                  } else if (e.key === "Enter" && results[active]) go(results[active].href);
                }}
                placeholder={t("searchHint")}
                aria-label={t("searchHint")}
                className="h-14 flex-1 bg-transparent text-[15px] text-text placeholder:text-text-2/70 focus:outline-none"
              />
            </div>
            <ul className="max-h-[55vh] overflow-y-auto p-2">
              {results.length === 0 && <li className="px-3 py-6 text-center text-sm text-text-2">{t("nothing")}</li>}
              {results.map((r, i) => (
                <li key={r.href}>
                  <button
                    type="button"
                    onMouseEnter={() => setActive(i)}
                    onClick={() => go(r.href)}
                    className={`flex h-11 w-full items-center gap-3 rounded-[10px] px-3 text-left text-sm ${i === active ? "bg-primary/10 text-text" : "text-text-2"}`}
                  >
                    {r.kind === "coin" ? <CoinIcon symbol={r.label} size={20} /> : <span className="size-5 shrink-0" />}
                    <span className={`flex-1 truncate ${r.kind === "coin" ? "font-mono" : ""}`}>{r.label}</span>
                    {r.sub && (
                      <span className={`font-mono text-[12px] ${r.sub.startsWith("+") ? "text-teal" : "text-danger"}`}>{r.sub}</span>
                    )}
                    {i === active && <CornerDownLeft className="size-3.5 text-text-2" aria-hidden />}
                  </button>
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}
    </>
  );
}
