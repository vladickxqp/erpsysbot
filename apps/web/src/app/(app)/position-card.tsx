"use client";

import { ShieldCheck, X } from "lucide-react";
import { useRouter } from "next/navigation";
import { useFormatter, useTranslations } from "next-intl";
import { useEffect, useState, useTransition } from "react";
import { api } from "@/lib/api-client";
import type { PositionRow } from "@/lib/trade-types";

export type LivePosition = PositionRow & { price: string | null; stop_on_exchange: boolean; take_on_exchange: boolean };

const EVERY_MS = 3000;

/** Two-step close of one position: the first click arms it, the second sells at market. The bot keeps running. */
function CloseButton({ id }: { id: string }) {
  const t = useTranslations("overview");
  const router = useRouter();
  const [armed, setArmed] = useState(false);
  const [failed, setFailed] = useState(false);
  const [pending, startTransition] = useTransition();
  const fire = () =>
    startTransition(async () => {
      try {
        await api(`/bot/positions/${id}/close`, { method: "POST" });
        setFailed(false);
      } catch {
        setFailed(true);
      } finally {
        setArmed(false);
        router.refresh();
      }
    });
  return (
    <div className="flex flex-wrap items-center gap-3 border-t border-line pt-5">
      <button
        type="button"
        disabled={pending}
        onClick={armed ? fire : () => setArmed(true)}
        className={`inline-flex h-11 items-center justify-center gap-2 rounded-[12px] border px-5 text-[14px] font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-40 ${
          armed ? "border-danger bg-danger text-bg hover:bg-[#fa8a8a]" : "border-line text-text hover:bg-white/[0.05]"
        }`}
      >
        <X className="size-4" aria-hidden />
        {armed ? t("closePositionConfirm") : t("closePosition")}
      </button>
      {armed && !pending && (
        <button type="button" onClick={() => setArmed(false)} className="text-[13px] text-text-2 hover:text-text">
          {t("cancel")}
        </button>
      )}
      {failed && <span className="text-[13px] text-danger">{t("closePositionFailed")}</span>}
    </div>
  );
}

/** One open position, its price refreshed every few seconds while the page is visible. */
export function PositionCard({
  p,
  cur,
  paper,
  strategyName,
}: {
  p: LivePosition;
  cur: string;
  paper: boolean;
  strategyName: string;
}) {
  const t = useTranslations("overview");
  const f = useFormatter();
  const [price, setPrice] = useState(p.price ? Number(p.price) : Number(p.entry_price));
  const [now, setNow] = useState(() => Date.parse(p.opened_at));

  useEffect(() => {
    let alive = true;
    const pull = async () => {
      if (document.visibilityState !== "visible") return;
      try {
        const rows = await api<{ id: string; price: string | null }[]>("/bot/live");
        const mine = rows.find((r) => r.id === p.id);
        if (alive && mine?.price) setPrice(Number(mine.price));
        if (alive) setNow(Date.now());
      } catch {
        // the next pull tries again; the card keeps the last known price
      }
    };
    void pull();
    const timer = setInterval(pull, EVERY_MS);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [p.id]);

  const money = (v: number, d = 2) => f.number(v, { minimumFractionDigits: d, maximumFractionDigits: d });
  const signed = (v: number) => `${v > 0 ? "+" : v < 0 ? "−" : "±"}${money(Math.abs(v))}`;
  const tone = (v: number) => (v > 0 ? "text-teal" : v < 0 ? "text-danger" : "text-text");
  const short = p.side === "short";
  const sign = short ? -1 : 1;
  const stop = Number(p.stop);
  const take = Number(p.take);
  const entry = Number(p.entry_price);
  const qty = Number(p.qty);
  const pnl = sign * (price - entry) * qty - Number(p.fees);
  const pos = Math.min(100, Math.max(0, ((price - stop) / (take - stop)) * 100));
  const entryAt = Math.min(100, Math.max(0, ((entry - stop) / (take - stop)) * 100));
  const r = (sign * (price - entry)) / Math.abs(entry - stop || 1);
  const liq = p.liquidation ? Number(p.liquidation) : null;
  const liqGap = liq ? (Math.abs(price - liq) / price) * 100 : null;
  const base = p.symbol.split("/")[0];

  return (
    <article className="card flex flex-col gap-7 border-primary/25 p-5 sm:p-8">
      <div className="flex flex-wrap items-start justify-between gap-5">
        <div className="flex items-center gap-4">
          <div className="flex size-[52px] items-center justify-center rounded-2xl bg-primary/12 text-[13px] font-bold text-primary">{base}</div>
          <div className="flex flex-col gap-1">
            <span className="flex flex-wrap items-center gap-2 text-[19px] font-semibold">
              {p.symbol.replace("/", " / ")}
              <span className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold tracking-[0.06em] ${short ? "bg-danger/12 text-danger" : "bg-teal/12 text-teal"}`}>
                {short ? "SHORT" : "LONG"}
              </span>
              {p.market === "perp" && (
                <span className="rounded-full bg-primary/12 px-2.5 py-0.5 text-[11px] font-bold text-primary">
                  {t("futures")} · {p.leverage}x
                </span>
              )}
            </span>
            <span className="text-[13px] text-text-2">
              {strategyName} · {t("openedAgo", { time: f.relativeTime(new Date(p.opened_at), new Date(Math.max(now, Date.parse(p.opened_at)))) })}
            </span>
          </div>
        </div>
        <div className="flex flex-col items-end gap-1">
          <span className="text-[13px] text-text-2">{t("resultNow")}</span>
          <span className={`font-mono text-[32px] font-medium leading-none tabular ${tone(pnl)}`}>
            {signed(pnl)} {cur}
          </span>
          <span className={`font-mono text-[13px] tabular ${tone(pnl)}`}>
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
            className="absolute -top-2 size-[30px] -translate-x-1/2 rounded-full border-2 border-primary bg-bg shadow-[0_0_0_6px_rgb(226_184_102/0.15)] transition-[left] duration-700"
            style={{ left: `${pos}%` }}
          />
        </div>
        <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">
          <div className="flex flex-col gap-1">
            <dt className="text-[12px] text-danger">
              {t("stop")}
              {p.stop_on_exchange ? ` · ${t("onExchange")}` : ""}
            </dt>
            <dd className="font-mono text-[18px] tabular">{money(stop, 4)}</dd>
            <dd className="text-[12px] text-text-2">−{money(Number(p.initial_risk))} {cur}</dd>
          </div>
          <div className="flex flex-col gap-1">
            <dt className="text-[12px] text-text-2">{t("entry")}</dt>
            <dd className="font-mono text-[18px] tabular">{money(entry, 4)}</dd>
            <dd className="text-[12px] text-text-2">
              {f.number(qty, { maximumSignificantDigits: 6 })} {base}
            </dd>
          </div>
          <div className="flex flex-col gap-1">
            <dt className="text-[12px] text-primary">{t("priceNow")}</dt>
            <dd className="font-mono text-[18px] tabular">{money(price, 4)}</dd>
          </div>
          <div className="flex flex-col gap-1 sm:items-end">
            <dt className="text-[12px] text-teal">
              {t("target")}
              {p.take_on_exchange ? ` · ${t("onExchange")}` : ""}
            </dt>
            <dd className="font-mono text-[18px] tabular">{money(take, 4)}</dd>
            <dd className="text-[12px] text-text-2">
              +{money(sign * (take - entry) * qty)} {cur}
            </dd>
          </div>
        </dl>
        {p.market === "perp" && (
          <dl className="grid grid-cols-2 gap-4 border-t border-line pt-4 sm:grid-cols-4">
            <div className="flex flex-col gap-1">
              <dt className="text-[12px] text-text-2">{t("leverage")}</dt>
              <dd className="font-mono text-[18px] tabular">{p.leverage}x</dd>
            </div>
            <div className="flex flex-col gap-1">
              <dt className="text-[12px] text-text-2">{t("margin")}</dt>
              <dd className="font-mono text-[18px] tabular">
                {p.margin ? money(Number(p.margin)) : "—"} {cur}
              </dd>
            </div>
            <div className="flex flex-col gap-1">
              <dt className="text-[12px] text-danger">{t("liquidation")}</dt>
              <dd className="font-mono text-[18px] tabular">{liq ? money(liq, 4) : "—"}</dd>
            </div>
            <div className="flex flex-col gap-1 sm:items-end">
              <dt className="text-[12px] text-text-2">{t("toLiquidation")}</dt>
              <dd className="font-mono text-[18px] tabular">{liqGap !== null ? `${f.number(liqGap, { maximumFractionDigits: 1 })} %` : "—"}</dd>
            </div>
          </dl>
        )}
      </div>
      {(p.stop_on_exchange || paper) && (
        <p className="flex items-center gap-2.5 border-t border-line pt-5 text-[14px] text-text-2">
          <ShieldCheck className="size-[18px] shrink-0 text-teal" aria-hidden />
          {paper ? t("protectedPaper") : t("protectedExchange")}
        </p>
      )}
      {p.status === "open" && <CloseButton id={p.id} />}
    </article>
  );
}
