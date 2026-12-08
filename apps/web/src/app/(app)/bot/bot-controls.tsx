"use client";

import { FlaskConical, Lock, OctagonX, Pause, Play, RotateCcw, Square } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState, useTransition } from "react";
import { Button } from "@/components/ui/button";
import { Checkbox, Field, Input } from "@/components/ui/field";
import { Badge, Panel } from "@/components/ui/panel";
import { ApiError, api } from "@/lib/api-client";
import type { BotState, StrategyInfo } from "@/lib/trade-types";

const STATUS_TONE = { RUNNING: "teal", PAUSED: "warn", STOPPED: "neutral", STARTING: "primary", ERROR: "danger", RISK_LOCKED: "danger" } as const;
const PERCENT_FIELDS = new Set(["risk_per_trade", "daily_loss_limit", "weekly_loss_limit", "max_drawdown", "reserve", "capital_floor"]);

export function BotControls({ initial, strategies, symbols }: { initial: BotState; strategies: StrategyInfo[]; symbols: string[] }) {
  const t = useTranslations("botPage");
  const te = useTranslations("errors");
  const [bot, setBot] = useState(initial);
  const [risk, setRisk] = useState<Record<string, string>>(() =>
    Object.fromEntries(
      Object.entries(initial.risk).map(([k, v]) => [k, PERCENT_FIELDS.has(k) ? String(Number(v) * 100) : String(v)]),
    ),
  );
  const [chosen, setChosen] = useState(new Set(initial.strategies));
  const [pairs, setPairs] = useState(new Set(initial.symbols));
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [testMessage, setTestMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [pending, startTransition] = useTransition();
  const [budget, setBudget] = useState(initial.budget ? String(Number(initial.budget)) : "");
  const [budgetMessage, setBudgetMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const fields = t.raw("riskFields") as Record<string, [string, string]>;

  const act = (action: string) =>
    startTransition(async () => {
      setMessage(null);
      try {
        setBot(await api<BotState>(`/bot/${action}`, { method: "POST" }));
      } catch (e) {
        setMessage({ ok: false, text: e instanceof ApiError ? e.code : te("unknown") });
      }
    });

  const switchAuto = (on: boolean) =>
    startTransition(async () => {
      setMessage(null);
      try {
        setBot(await api<BotState>("/bot", { method: "PUT", body: { auto_manage: on } }));
      } catch (e) {
        setMessage({ ok: false, text: e instanceof ApiError ? e.code : te("unknown") });
      }
    });

  const switchMode = (mode: "paper" | "demo") =>
    startTransition(async () => {
      setMessage(null);
      try {
        setBot(await api<BotState>("/bot", { method: "PUT", body: { mode } }));
        setMessage({ ok: true, text: t(`modeHint.${mode}`) });
      } catch (e) {
        const code = e instanceof ApiError ? e.code : "unknown";
        setMessage({ ok: false, text: t.has(`modeErrors.${code}`) ? t(`modeErrors.${code}`) : code });
      }
    });

  const setMarket = (market: "spot" | "perp") =>
    startTransition(async () => {
      setMessage(null);
      try {
        setBot(await api<BotState>("/bot", { method: "PUT", body: { market } }));
      } catch (e) {
        const code = e instanceof ApiError ? e.code : "unknown";
        setMessage({ ok: false, text: t.has(`modeErrors.${code}`) ? t(`modeErrors.${code}`) : code });
      }
    });

  const setLeverage = (max: number) =>
    startTransition(async () => {
      setMessage(null);
      try {
        setBot(await api<BotState>("/bot", { method: "PUT", body: { risk: { max_leverage: max } } }));
        setRisk((r) => ({ ...r, max_leverage: String(max) }));
      } catch (e) {
        setMessage({ ok: false, text: e instanceof ApiError ? e.code : te("unknown") });
      }
    });

  const saveBudget = () => {
    const amount = Number(budget.replace(",", "."));
    if (!Number.isFinite(amount) || amount <= 0) return;
    if (!window.confirm(t("budget.confirm", { amount, currency: bot.currency ?? "USDT" }))) return;
    startTransition(async () => {
      setBudgetMessage(null);
      try {
        const next = await api<BotState>("/bot/budget", { method: "PUT", body: { amount } });
        setBot(next);
        setBudgetMessage({ ok: true, text: t("saved") });
      } catch (e) {
        const code = e instanceof ApiError ? e.code : "unknown";
        setBudgetMessage({ ok: false, text: t.has(`budget.errors.${code}`) ? t(`budget.errors.${code}`) : code });
      }
    });
  };

  const testTrade = (market: "spot" | "perp", side: "long" | "short") => {
    const kind = t(`testTrade.kinds.${market}_${side}`);
    if (!window.confirm(t("testTrade.confirm", { mode: `${t(`modes.${bot.mode}`)} · ${kind}` }))) return;
    startTransition(async () => {
      setTestMessage(null);
      try {
        const p = await api<{ symbol: string; qty: string; entry_price: string }>("/bot/test-trade", {
          method: "POST",
          body: { market, side },
        });
        setTestMessage({ ok: true, text: t("testTrade.done", { qty: Number(p.qty), symbol: p.symbol, price: Number(p.entry_price) }) });
      } catch (e) {
        if (!(e instanceof ApiError)) return setTestMessage({ ok: false, text: te("unknown") });
        const reasons = Array.isArray(e.detail.reasons) ? (e.detail.reasons as string[]) : [];
        const name = (r: string) => {
          const key = `testTrade.reasons.${r.replace(":", "_")}`;
          return t.has(key) ? t(key) : r;
        };
        const known = `testTrade.errors.${e.code}`;
        setTestMessage({
          ok: false,
          text: reasons.length ? t("testTrade.refused", { reasons: reasons.map(name).join(", ") }) : t.has(known) ? t(known) : e.code,
        });
      }
    });
  };

  const save = () =>
    startTransition(async () => {
      setMessage(null);
      const payload: Record<string, string> = {};
      for (const [k, v] of Object.entries(risk)) payload[k] = PERCENT_FIELDS.has(k) ? String(Number(v) / 100) : v;
      try {
        const next = await api<BotState>("/bot", { method: "PUT", body: { risk: payload, strategies: [...chosen], symbols: [...pairs] } });
        setBot(next);
        setMessage({ ok: true, text: t("saved") });
      } catch (e) {
        setMessage({ ok: false, text: e instanceof ApiError ? e.code : te("unknown") });
      }
    });

  return (
    <div className="space-y-4">
      <Panel title={t("status")}>
        <div className="flex flex-wrap items-center gap-3">
          <Badge tone={STATUS_TONE[bot.status]}>{t(`statuses.${bot.status}`)}</Badge>
          <span className="text-sm text-text-2">{t("mode")}:</span>
          <div className="inline-flex rounded-[12px] border border-line bg-bg-2 p-1" role="group" aria-label={t("mode")}>
            {(["paper", "demo"] as const).map((m) => (
              <button
                key={m}
                type="button"
                disabled={pending || bot.mode === m}
                onClick={() => switchMode(m)}
                aria-pressed={bot.mode === m}
                className={`h-8 rounded-[9px] px-3.5 text-[13px] font-medium transition-colors ${
                  bot.mode === m ? "bg-primary/15 text-primary" : "text-text-2 hover:text-text disabled:opacity-50"
                }`}
              >
                {t(`modes.${m}`)}
              </button>
            ))}
          </div>
          {bot.status_reason && <span className="text-sm text-warn">{bot.status_reason}</span>}
        </div>
        <div className="mt-4 flex flex-wrap gap-2">
          <Button
            variant={bot.status === "RUNNING" ? "secondary" : "primary"}
            onClick={() => act("start")}
            busy={pending}
            disabled={bot.status === "RUNNING"}
          >
            <Play className="size-4" />
            {t("start")}
          </Button>
          <Button variant="secondary" onClick={() => act("pause")} disabled={pending || bot.status !== "RUNNING"}>
            <Pause className="size-4" />
            {t("pause")}
          </Button>
          <Button variant="secondary" onClick={() => act("stop")} disabled={pending || bot.status === "STOPPED"}>
            <Square className="size-4" />
            {t("stop")}
          </Button>
          {bot.status === "RISK_LOCKED" && (
            <Button variant="secondary" onClick={() => act("reset_risk_lock")} disabled={pending}>
              <RotateCcw className="size-4" />
              {t("resetLock")}
            </Button>
          )}
          <Button
            variant="danger"
            onClick={() => {
              if (window.confirm(t("emergencyConfirm"))) act("emergency_stop");
            }}
            disabled={pending}
          >
            <OctagonX className="size-4" />
            {t("emergency")}
          </Button>
        </div>
        <div className="mt-4 flex items-start gap-2.5 rounded-2xl border border-line bg-bg-2 p-4 text-[13px] text-text-2">
          <Lock className="mt-0.5 size-4 shrink-0" />
          <p>
            <span className="font-semibold text-text">{t("live")}: </span>
            {t("liveLocked")}
          </p>
        </div>
      </Panel>

      <Panel title={t("budget.title")}>
        <form
          className="flex flex-wrap items-end gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            saveBudget();
          }}
        >
          <Field htmlFor="bot-budget" label={`${t("budget.label")} (${bot.currency ?? "USDT"})`}>
            <Input id="bot-budget" inputMode="decimal" value={budget} onChange={(e) => setBudget(e.target.value)} className="w-40 font-mono" />
          </Field>
          <Button type="submit" variant="secondary" disabled={pending || budget === String(Number(bot.budget ?? 0))}>
            {t("budget.apply")}
          </Button>
          {budgetMessage && <p className={`text-sm ${budgetMessage.ok ? "text-teal" : "text-danger"}`}>{budgetMessage.text}</p>}
        </form>
        <p className="mt-3 max-w-3xl text-[13px] text-text-2">{t("budget.hint")}</p>
      </Panel>

      <Panel title={t("auto.title")}>
        <Checkbox id="auto-manage" checked={bot.auto_manage} disabled={pending} onChange={(e) => switchAuto(e.target.checked)}>
          <span className="font-medium text-text">{t("auto.label")}</span>
          <span className="block max-w-3xl text-[12px]">{t("auto.hint")}</span>
        </Checkbox>
        {bot.auto_manage && (
          <p className="mt-3 text-[13px] text-text-2">
            {t("auto.now")}{" "}
            <span className="font-mono text-text">
              {bot.combos && bot.combos.length ? bot.combos.map((c) => c.replace("|", " · ")).join(", ") : t("auto.none")}
            </span>
          </p>
        )}
      </Panel>

      <Panel title={t("futures.title")}>
        <div className="flex flex-col gap-4">
          <div className="flex flex-wrap items-center gap-3">
            <span className="text-sm text-text-2">{t("futures.longOn")}:</span>
            <div className="inline-flex rounded-[12px] border border-line bg-bg-2 p-1" role="group" aria-label={t("futures.longOn")}>
              {(["spot", "perp"] as const).map((m) => (
                <button
                  key={m}
                  type="button"
                  disabled={pending || bot.market === m}
                  onClick={() => setMarket(m)}
                  aria-pressed={bot.market === m}
                  className={`h-8 rounded-[9px] px-3.5 text-[13px] font-medium transition-colors ${
                    bot.market === m ? "bg-primary/15 text-primary" : "text-text-2 hover:text-text disabled:opacity-50"
                  }`}
                >
                  {t(`futures.markets.${m}`)}
                </button>
              ))}
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm text-text-2">{t("futures.maxLeverage")}:</span>
            {(bot.leverages ?? [1, 2, 3, 5, 10, 15, 20, 25, 50, 100]).map((x) => {
              const active = Number(bot.risk.max_leverage ?? 1) === x;
              return (
                <button
                  key={x}
                  type="button"
                  disabled={pending || active}
                  onClick={() => setLeverage(x)}
                  aria-pressed={active}
                  className={`h-8 min-w-11 rounded-sm border px-2.5 font-mono text-[13px] transition-colors ${
                    active ? "border-primary/50 bg-primary/15 text-primary" : "border-line text-text-2 hover:text-text"
                  } ${x >= 25 && !active ? "border-danger/30" : ""}`}
                >
                  {x}x
                </button>
              );
            })}
          </div>
          <p className="max-w-3xl text-[13px] text-text-2">{t("futures.rule")}</p>
        </div>
      </Panel>

      <Panel title={t("testTrade.title")}>
        <p className="max-w-3xl text-[13px] text-text-2">{t("testTrade.text")}</p>
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <Button variant="secondary" onClick={() => testTrade("spot", "long")} disabled={pending}>
            <FlaskConical className="size-4" />
            {t("testTrade.kinds.spot_long")}
          </Button>
          <Button variant="secondary" onClick={() => testTrade("perp", "long")} disabled={pending}>
            <FlaskConical className="size-4" />
            {t("testTrade.kinds.perp_long")}
          </Button>
          <Button variant="secondary" onClick={() => testTrade("perp", "short")} disabled={pending}>
            <FlaskConical className="size-4" />
            {t("testTrade.kinds.perp_short")}
          </Button>
          {testMessage && <p className={`text-sm ${testMessage.ok ? "text-teal" : "text-danger"}`}>{testMessage.text}</p>}
        </div>
      </Panel>

      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title={t("strategies")}>
          <div className="space-y-3">
            {strategies.map((s) => (
              <Checkbox
                key={s.id}
                id={`s-${s.id}`}
                checked={chosen.has(s.id)}
                onChange={(e) => {
                  const next = new Set(chosen);
                  if (e.target.checked) next.add(s.id);
                  else next.delete(s.id);
                  setChosen(next);
                }}
              >
                <span className="font-medium text-text">{s.name}</span> <span className="text-[11px]">v{s.version}</span>
                <span className="block text-[12px]">{s.description}</span>
              </Checkbox>
            ))}
          </div>
        </Panel>
        <Panel title={t("symbols")}>
          <div className="grid grid-cols-2 gap-2">
            {symbols.map((sym) => (
              <Checkbox
                key={sym}
                id={`p-${sym}`}
                checked={pairs.has(sym)}
                onChange={(e) => {
                  const next = new Set(pairs);
                  if (e.target.checked) next.add(sym);
                  else next.delete(sym);
                  setPairs(next);
                }}
              >
                <span className="font-mono text-text">{sym}</span>
              </Checkbox>
            ))}
          </div>
        </Panel>
      </div>

      <Panel title={t("risk")}>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {Object.entries(fields).map(([key, [label, hint]]) => {
            const limits = bot.risk_limits[key];
            const pct = PERCENT_FIELDS.has(key);
            const min = limits ? Number(limits[0]) * (pct ? 100 : 1) : undefined;
            const max = limits ? Number(limits[1]) * (pct ? 100 : 1) : undefined;
            return (
              <Field key={key} label={`${label}${pct ? " (%)" : ""}`} htmlFor={key} hint={`${hint} ${min}–${max}`}>
                <Input
                  id={key}
                  type="number"
                  step={pct ? "0.1" : "1"}
                  min={min}
                  max={max}
                  value={risk[key] ?? ""}
                  onChange={(e) => setRisk({ ...risk, [key]: e.target.value })}
                  className="font-mono"
                />
              </Field>
            );
          })}
        </div>
        <div className="mt-4 flex items-center gap-3">
          <Button onClick={save} busy={pending}>
            {t("save")}
          </Button>
          {message && <p className={`text-sm ${message.ok ? "text-teal" : "text-danger"}`}>{message.text}</p>}
        </div>
      </Panel>
    </div>
  );
}
