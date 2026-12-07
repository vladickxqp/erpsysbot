"use client";

import { CheckCircle2, XCircle } from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";
import { Badge } from "@/components/ui/panel";
import { CoinIcon } from "@/components/ui/coin-icon";
import { matches, SearchBox } from "@/components/ui/search";
import type { Signal } from "@/lib/trade-types";

const STATUS_TONE = { open: "primary", hit_take: "teal", hit_stop: "danger", expired: "neutral" } as const;
const STATUSES = ["open", "hit_take", "hit_stop", "expired"] as const;

const OPPOSITE: Record<string, string> = {
  ">=": "<=", "<=": ">=", ">": "<", "<": ">",
  above: "below", below: "above", up: "down", down: "up", rising: "falling", falling: "rising",
  high: "low", low: "high", oversold: "overbought", overbought: "oversold", upper: "lower", lower: "upper",
};
const OPPOSITE_RE = /[<>]=?|\b(?:above|below|up|down|rising|falling|high|low|oversold|overbought|upper|lower)\b/g;

/** Short signals are the long rules on the mirrored price: the check names are turned around in one pass
 *  so they read for the real chart ("close < EMA200"). */
function forShort(name: string) {
  return name.replace(OPPOSITE_RE, (m) => OPPOSITE[m] ?? m);
}

/** The latest signals with a search (coin or strategy) and filters for direction and outcome. */
export function SignalList({ signals }: { signals: Signal[] }) {
  const t = useTranslations("signals");
  const tr = useTranslations("regimes");
  const f = useFormatter();
  const n = (v: string | number) => f.number(Number(v), { maximumSignificantDigits: 7 });
  const [q, setQ] = useState("");
  const [side, setSide] = useState<"" | "long" | "short">("");
  const [status, setStatus] = useState<"" | (typeof STATUSES)[number]>("");
  const shown = signals.filter(
    (s) =>
      matches(q, s.symbol, s.strategy) &&
      (!side || (s.direction ?? "long") === side) &&
      (!status || s.status === status),
  );
  const chip = (on: boolean) =>
    `h-8 rounded-full px-3 text-[13px] ${on ? "bg-primary/15 font-medium text-primary" : "text-text-2 hover:text-text"}`;

  return (
    <div className="space-y-3">
      <div className="flex flex-col gap-2">
        <SearchBox value={q} onChange={setQ} placeholder={t("search")} />
        <div className="flex flex-wrap gap-1">
          <button type="button" className={chip(!side)} aria-pressed={!side} onClick={() => setSide("")}>
            {t("allSides")}
          </button>
          {(["long", "short"] as const).map((x) => (
            <button key={x} type="button" className={chip(side === x)} aria-pressed={side === x} onClick={() => setSide(x)}>
              {x.toUpperCase()}
            </button>
          ))}
          <span className="mx-1 w-px self-stretch bg-line" />
          <button type="button" className={chip(!status)} aria-pressed={!status} onClick={() => setStatus("")}>
            {t("allStatuses")}
          </button>
          {STATUSES.map((x) => (
            <button key={x} type="button" className={chip(status === x)} aria-pressed={status === x} onClick={() => setStatus(x)}>
              {t(`statuses.${x}`)}
            </button>
          ))}
        </div>
      </div>
      {shown.length ? (
        <ul className="space-y-3">
          {shown.map((s) => (
            <li key={s.id} className="card p-4">
              <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
                <CoinIcon symbol={s.symbol} size={24} />
                <span className="font-semibold">{s.symbol}</span>
                <Badge tone={s.direction === "short" ? "danger" : "teal"}>{s.direction === "short" ? "SHORT" : "LONG"}</Badge>
                <span className="text-sm text-text-2">
                  {s.strategy} v{s.strategy_version} · {s.timeframe}
                </span>
                <Badge tone={STATUS_TONE[s.status]}>{t(`statuses.${s.status}`)}</Badge>
                <span className="ml-auto font-mono text-[12px] text-text-2 tabular">
                  {f.dateTime(new Date(s.candle_time), { dateStyle: "short", timeStyle: "short" })}
                </span>
              </div>
              <dl className="mt-3 grid grid-cols-2 gap-2 font-mono text-sm tabular sm:grid-cols-5">
                <div>
                  <dt className="font-sans text-[11px] uppercase text-text-2">{t("entry")}</dt>
                  <dd>{n(s.entry)}</dd>
                </div>
                <div>
                  <dt className="font-sans text-[11px] uppercase text-text-2">{t("stop")}</dt>
                  <dd className="text-danger">{n(s.stop)}</dd>
                </div>
                <div>
                  <dt className="font-sans text-[11px] uppercase text-text-2">{t("take")}</dt>
                  <dd className="text-teal">{n(s.take)}</dd>
                </div>
                <div>
                  <dt className="font-sans text-[11px] uppercase text-text-2">{t("rr")}</dt>
                  <dd>{s.rr_after_costs}</dd>
                </div>
                <div>
                  <dt className="font-sans text-[11px] uppercase text-text-2">4h</dt>
                  <dd className="font-sans text-[13px]">
                    {tr(s.regime)} · {Math.round(s.regime_confidence * 100)} %
                  </dd>
                </div>
              </dl>
              <details className="mt-3">
                <summary className="cursor-pointer text-[13px] text-primary">{t("why")}</summary>
                <ul className="mt-2 grid gap-1 text-[13px] sm:grid-cols-2">
                  {s.checks.map((c) => (
                    <li key={c.name} className="flex items-center gap-2">
                      {c.ok ? <CheckCircle2 className="size-3.5 shrink-0 text-teal" /> : <XCircle className="size-3.5 shrink-0 text-danger" />}
                      <span>{s.direction === "short" ? forShort(c.name) : c.name}</span>
                      {s.direction !== "short" && (
                        <span className="ml-auto font-mono text-[12px] text-text-2">
                          {c.value === null ? "—" : f.number(c.value, { maximumSignificantDigits: 4 })} ({c.need})
                        </span>
                      )}
                    </li>
                  ))}
                </ul>
                {s.direction === "short" && <p className="mt-2 text-[12px] text-text-2">{t("shortChecks")}</p>}
              </details>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-text-2">{signals.length ? t("nothing") : t("none")}</p>
      )}
    </div>
  );
}
