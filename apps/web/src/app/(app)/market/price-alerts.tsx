"use client";

import { Bell, Trash2 } from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";
import { useEffect, useState, useTransition } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/field";
import { Panel } from "@/components/ui/panel";
import { ApiError, api } from "@/lib/api-client";

type Alert = {
  id: string;
  symbol: string;
  direction: "above" | "below";
  price: string;
  created_at: string | null;
  triggered_at: string | null;
  triggered_price: string | null;
};

/** Price alerts: a Telegram message once the coin crosses the level. Shows all of the user's alerts. */
export function PriceAlerts({ symbol, last }: { symbol: string; last: number | null }) {
  const t = useTranslations("alerts");
  const f = useFormatter();
  const [rows, setRows] = useState<Alert[] | null>(null);
  const [level, setLevel] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, start] = useTransition();

  const load = () => api<Alert[]>("/me/alerts").then(setRows).catch(() => setRows([]));
  useEffect(() => {
    let alive = true;
    api<Alert[]>("/me/alerts")
      .then((r) => alive && setRows(r))
      .catch(() => alive && setRows([]));
    return () => {
      alive = false;
    };
  }, []);

  const value = Number(level.replace(",", "."));
  const valid = level !== "" && Number.isFinite(value) && value > 0;
  const direction: "above" | "below" = last !== null && valid && value < last ? "below" : "above";
  const num = (v: string | number) => f.number(Number(v), { maximumSignificantDigits: 8 });

  const add = () =>
    start(async () => {
      setError(null);
      try {
        await api("/me/alerts", { method: "POST", body: { symbol, direction, price: String(value) } });
        setLevel("");
        await load();
      } catch (e) {
        const code = e instanceof ApiError ? e.code : "unknown";
        setError(t.has(`errors.${code}`) ? t(`errors.${code}`) : code);
      }
    });
  const remove = (id: string) =>
    start(async () => {
      await api(`/me/alerts/${id}`, { method: "DELETE" }).catch(() => undefined);
      await load();
    });

  return (
    <Panel title={t("title")}>
      <form
        className="flex flex-wrap items-center gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (valid) add();
        }}
      >
        <span className="font-mono text-sm">{symbol}</span>
        <Input
          inputMode="decimal"
          value={level}
          onChange={(e) => setLevel(e.target.value)}
          placeholder={last !== null ? num(last) : t("price")}
          aria-label={t("price")}
          className="w-40"
        />
        <Button type="submit" disabled={!valid || pending}>
          <Bell className="size-4" />
          {valid ? t(direction === "above" ? "whenAbove" : "whenBelow") : t("add")}
        </Button>
      </form>
      {error && <p className="mt-2 text-[13px] text-danger">{error}</p>}
      {rows && rows.length > 0 && (
        <ul className="mt-4 flex flex-col divide-y divide-line/60 text-[13px]">
          {rows.map((a) => (
            <li key={a.id} className={`flex items-center gap-3 py-2 ${a.triggered_at ? "text-text-2" : ""}`}>
              <span className="w-24 shrink-0 font-mono">{a.symbol.replace("/USDT", "")}</span>
              <span className="flex-1">
                {t(a.direction)} <span className="font-mono">{num(a.price)}</span>
                {a.triggered_at && (
                  <span className="ml-2">
                    · {t("fired", { time: f.dateTime(new Date(a.triggered_at), { dateStyle: "short", timeStyle: "short" }) })}
                  </span>
                )}
              </span>
              <button
                type="button"
                onClick={() => remove(a.id)}
                disabled={pending}
                className="rounded-sm p-1.5 text-text-2 hover:text-danger"
                aria-label={t("remove")}
              >
                <Trash2 className="size-4" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}
