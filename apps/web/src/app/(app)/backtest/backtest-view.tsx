"use client";

import { FlaskConical } from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";
import { useCallback, useEffect, useState, useTransition } from "react";
import { Button } from "@/components/ui/button";
import { Field, Input, Select } from "@/components/ui/field";
import { Badge, Panel } from "@/components/ui/panel";
import { ApiError, api } from "@/lib/api-client";
import type { BacktestMetrics, BacktestRun, StrategyInfo } from "@/lib/trade-types";
import { EquityChart } from "./equity-chart";

const STATUS_TONE = { queued: "primary", running: "primary", done: "teal", failed: "danger" } as const;
const ROWS = [
  "trades",
  "net_profit",
  "net_profit_pct",
  "profit_factor",
  "win_rate",
  "avg_trade",
  "max_drawdown_pct",
  "sharpe",
  "exposure_pct",
  "signals",
] as const;

/** Same bar as the comparison in ROADMAP.md: profit factor above 1 in and out of sample, at least 30 test trades. */
export function passes(ins: BacktestMetrics, oos: BacktestMetrics): boolean {
  return (ins.profit_factor ?? 0) > 1 && (oos.profit_factor ?? 0) > 1 && oos.trades >= 30;
}

export function BacktestView({ initial, strategies, symbols }: { initial: BacktestRun[]; strategies: StrategyInfo[]; symbols: string[] }) {
  const t = useTranslations("backtestPage");
  const te = useTranslations("errors");
  const f = useFormatter();
  const [runs, setRuns] = useState(initial);
  const [open, setOpen] = useState<BacktestRun | null>(null);
  const [form, setForm] = useState({
    strategy: strategies.find((s) => s.id === "volatility_breakout")?.id ?? strategies[0]?.id ?? "",
    symbol: symbols.includes("SOL/USDT") ? "SOL/USDT" : (symbols[0] ?? ""),
    years: "2",
    fee: "0.1",
    slippage: "0.05",
    train: "60",
  });
  const [message, setMessage] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();
  const name = (id: string) => strategies.find((s) => s.id === id)?.name ?? id;
  const num = (v: number | null | undefined, digits = 2) => (v == null ? "–" : f.number(v, { maximumFractionDigits: digits }));
  const waiting = runs.find((r) => r.status === "queued" || r.status === "running");

  const show = useCallback(async (id: string) => setOpen(await api<BacktestRun>(`/backtests/${id}`)), []);

  // while a run is queued or running, refresh the list and open the result as soon as it is done
  useEffect(() => {
    if (!waiting) return;
    const id = waiting.id;
    const timer = setInterval(async () => {
      try {
        const next = await api<BacktestRun[]>("/backtests");
        setRuns(next);
        if (next.find((r) => r.id === id)?.status === "done") await show(id);
      } catch {
        /* the next tick tries again */
      }
    }, 4000);
    return () => clearInterval(timer);
  }, [waiting, show]);

  const start = () =>
    startTransition(async () => {
      setMessage(null);
      try {
        await api("/backtests", {
          method: "POST",
          body: {
            strategy: form.strategy,
            symbol: form.symbol,
            years: Number(form.years),
            fee_rate: Number(form.fee) / 100,
            slippage_rate: Number(form.slippage) / 100,
            train_share: Number(form.train) / 100,
          },
        });
        setRuns(await api<BacktestRun[]>("/backtests"));
      } catch (e) {
        const code = e instanceof ApiError ? e.code : "unknown";
        setMessage(t.has(`errors.${code}`) ? t(`errors.${code}`) : te.has(code) ? te(code) : te("unknown"));
      }
    });

  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value });
  const res = open?.result;
  const date = (v: string) => f.dateTime(new Date(v), { dateStyle: "medium", timeZone: "UTC" });

  return (
    <div className="space-y-4">
      <Panel title={t("new")} icon={<FlaskConical className="size-4" />}>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <Field label={t("strategy")} htmlFor="bt-strategy">
            <Select id="bt-strategy" value={form.strategy} onChange={set("strategy")}>
              {strategies.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name} v{s.version}
                </option>
              ))}
            </Select>
          </Field>
          <Field label={t("symbol")} htmlFor="bt-symbol">
            <Select id="bt-symbol" value={form.symbol} onChange={set("symbol")}>
              {symbols.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </Select>
          </Field>
          <Field label={t("years")} htmlFor="bt-years">
            <Select id="bt-years" value={form.years} onChange={set("years")}>
              {[1, 2, 3, 4].map((y) => (
                <option key={y} value={y}>
                  {y}
                </option>
              ))}
            </Select>
          </Field>
          <Field label={t("fee")} htmlFor="bt-fee">
            <Input id="bt-fee" type="number" step="0.01" min="0" max="1" value={form.fee} onChange={set("fee")} />
          </Field>
          <Field label={t("slippage")} htmlFor="bt-slip">
            <Input id="bt-slip" type="number" step="0.01" min="0" max="1" value={form.slippage} onChange={set("slippage")} />
          </Field>
          <Field label={t("train")} htmlFor="bt-train">
            <Input id="bt-train" type="number" step="5" min="30" max="90" value={form.train} onChange={set("train")} />
          </Field>
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <Button onClick={start} busy={pending} disabled={Boolean(waiting) || !form.strategy || !form.symbol}>
            {t("run")}
          </Button>
          {waiting && <span className="text-sm text-text-2">{t("running")}</span>}
          {message && (
            <span className="text-sm text-danger" role="alert">
              {message}
            </span>
          )}
        </div>
      </Panel>

      <Panel title={t("runs")}>
        {runs.length === 0 ? (
          <p className="text-sm text-text-2">{t("empty")}</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-sm">
              <thead className="text-left text-[11px] uppercase tracking-[0.08em] text-text-2">
                <tr>
                  <th className="pb-2">{t("strategy")}</th>
                  <th className="pb-2">{t("symbol")}</th>
                  <th className="pb-2 text-right">{t("years")}</th>
                  <th className="pb-2 text-right">IS PF</th>
                  <th className="pb-2 text-right">OOS PF</th>
                  <th className="pb-2 text-right">{t("oosTrades")}</th>
                  <th className="pb-2 text-right">{t("oosNet")}</th>
                  <th className="pb-2" />
                </tr>
              </thead>
              <tbody className="font-mono tabular">
                {runs.map((r) => (
                  <tr key={r.id} className={`border-t border-line ${open?.id === r.id ? "bg-panel" : ""}`}>
                    <td className="py-2 font-sans">
                      {name(r.strategy)} <span className="text-[11px] text-text-2">v{r.strategy_version}</span>
                    </td>
                    <td className="py-2">{r.symbol}</td>
                    <td className="py-2 text-right">{r.years}</td>
                    <td className="py-2 text-right">{num(r.summary?.is_pf)}</td>
                    <td className={`py-2 text-right ${(r.summary?.oos_pf ?? 0) > 1 ? "text-teal" : ""}`}>{num(r.summary?.oos_pf)}</td>
                    <td className="py-2 text-right">{r.summary?.oos_trades ?? "–"}</td>
                    <td className={`py-2 text-right ${r.summary ? (r.summary.oos_net >= 0 ? "text-teal" : "text-danger") : ""}`}>
                      {num(r.summary?.oos_net)}
                    </td>
                    <td className="py-2 text-right font-sans">
                      {r.status === "done" ? (
                        <Button size="sm" variant="secondary" onClick={() => show(r.id)}>
                          {t("open")}
                        </Button>
                      ) : (
                        <Badge tone={STATUS_TONE[r.status]}>
                          {r.status === "failed" && r.error && t.has(`errors.${r.error}`) ? t(`errors.${r.error}`) : t(`statuses.${r.status}`)}
                        </Badge>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      {open && res && (
        <>
          <Panel title={`${name(open.strategy)} · ${open.symbol}`}>
            <p className="mb-3 text-[13px] text-text-2">
              {t("period", { from: date(res.data.from), to: date(res.data.to), split: date(res.data.split), candles: f.number(res.data.candles) })}
            </p>
            <EquityChart points={res.equity} split={res.data.split} />
            <div className="mt-2 flex gap-4 text-[12px]">
              <span className="text-primary">— {t("inSample")}</span>
              <span className="text-teal">— {t("outOfSample")}</span>
            </div>
          </Panel>
          <Panel title={t("metrics")}>
            <table className="w-full text-sm">
              <thead className="text-left text-[11px] uppercase tracking-[0.08em] text-text-2">
                <tr>
                  <th className="pb-2" />
                  <th className="pb-2 text-right">{t("inSample")}</th>
                  <th className="pb-2 text-right">{t("outOfSample")}</th>
                </tr>
              </thead>
              <tbody className="font-mono tabular">
                {ROWS.map((k) => (
                  <tr key={k} className="border-t border-line">
                    <td className="py-2 font-sans text-text-2">{t(`m.${k}`)}</td>
                    <td className="py-2 text-right">{num(res.in_sample[k])}</td>
                    <td className="py-2 text-right">{num(res.out_of_sample[k])}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="mt-3">
              {passes(res.in_sample, res.out_of_sample) ? (
                <Badge tone="teal">{t("verdictYes")}</Badge>
              ) : (
                <Badge tone="warn">{t("verdictNo")}</Badge>
              )}
            </div>
          </Panel>
          {res.trades.length > 0 && (
            <Panel title={t("trades", { n: res.trades.length })}>
              <div className="max-h-[420px] overflow-auto">
                <table className="w-full min-w-[640px] text-sm">
                  <thead className="sticky top-0 bg-surface text-left text-[11px] uppercase tracking-[0.08em] text-text-2">
                    <tr>
                      <th className="pb-2">{t("entryTime")}</th>
                      <th className="pb-2 text-right">{t("entry")}</th>
                      <th className="pb-2 text-right">{t("exit")}</th>
                      <th className="pb-2 text-right">PnL</th>
                      <th className="pb-2">{t("reason")}</th>
                    </tr>
                  </thead>
                  <tbody className="font-mono tabular">
                    {[...res.trades].reverse().map((tr) => (
                      <tr key={tr.entry_time} className="border-t border-line">
                        <td className="py-1.5">{f.dateTime(new Date(tr.entry_time), { dateStyle: "short", timeStyle: "short", timeZone: "UTC" })}</td>
                        <td className="py-1.5 text-right">{num(tr.entry, 6)}</td>
                        <td className="py-1.5 text-right">{num(tr.exit, 6)}</td>
                        <td className={`py-1.5 text-right ${tr.pnl >= 0 ? "text-teal" : "text-danger"}`}>{num(tr.pnl, 3)}</td>
                        <td className="py-1.5 font-sans text-text-2">{tr.exit_reason}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>
          )}
        </>
      )}
    </div>
  );
}
