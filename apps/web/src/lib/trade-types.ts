export type BotStatus = "STOPPED" | "STARTING" | "RUNNING" | "PAUSED" | "ERROR" | "RISK_LOCKED";

export type PositionRow = {
  id: string;
  mode: string;
  symbol: string;
  strategy: string;
  strategy_version: string;
  status: "open" | "closed";
  qty: string;
  entry_price: string;
  exit_price: string | null;
  stop: string;
  take: string;
  fees: string;
  initial_risk: string;
  pnl: string | null;
  pnl_pct: number | null;
  regime: string | null;
  opened_at: string;
  closed_at: string | null;
  exit_reason: string | null;
  market?: "spot" | "perp";
  side?: "long" | "short";
  leverage?: number;
  margin?: string | null;
  liquidation?: string | null;
};

export type BotEvent = { time: string; kind: string; message: string; data: Record<string, unknown> };

export type Dashboard = {
  mode: string;
  status: BotStatus;
  status_reason: string | null;
  currency: string;
  initial_balance: string;
  equity: string;
  cash: string;
  in_positions: string;
  realized_pnl: string;
  unrealized_pnl: string;
  return_pct: number;
  pnl_today: string;
  pnl_week: string;
  pnl_month: string;
  drawdown_pct: number;
  trades: number;
  win_rate: number | null;
  profit_factor: number | null;
  avg_win: string | null;
  avg_loss: string | null;
  last_tick_at: string | null;
  open_positions: PositionRow[];
  events: BotEvent[];
};

export type BotState = {
  budget?: string;
  currency?: string;
  budget_limits?: [string, string];
  mode: string;
  status: BotStatus;
  status_reason: string | null;
  strategies: string[];
  symbols: string[];
  risk: Record<string, string | number>;
  risk_limits: Record<string, [string, string]>;
  last_tick_at: string | null;
  live_available: boolean;
  auto_manage: boolean;
  combos: string[] | null;
  market: "spot" | "perp";
  leverages: number[];
};

type Period = { trades: number; net: number };

export type StrategyAssessment = {
  verdict: "candidate" | "insufficient" | "rejected" | "untested";
  all_pairs: { in_sample: Period; out_of_sample: Period } | null;
  best: {
    symbol: string;
    in_sample: Period & { profit_factor: number };
    out_of_sample: Period & { profit_factor: number; max_drawdown_pct: number };
    robustness: { variants: number; positive: number };
  } | null;
  scores: Record<string, number> | null;
  source: string;
};

export type StrategyInfo = {
  id: string;
  version: string;
  name: string;
  timeframes: string[];
  regimes: string[];
  description: string;
  assessment?: StrategyAssessment;
};

export type Check = { name: string; ok: boolean; value: number | null; need: string };

export type Signal = {
  id: string;
  symbol: string;
  strategy: string;
  strategy_version: string;
  timeframe: string;
  candle_time: string;
  direction?: "long" | "short";
  entry: string;
  stop: string;
  take: string;
  rr_after_costs: number;
  regime: string;
  regime_confidence: number;
  checks: Check[];
  status: "open" | "hit_take" | "hit_stop" | "expired";
  result_r: number | null;
};

export type FrameAnalysis = {
  enough_data: boolean;
  candle_time?: string;
  close?: number;
  ema20?: number | null;
  ema50?: number | null;
  ema200?: number | null;
  rsi14?: number | null;
  macd_hist?: number | null;
  atr_pct?: number | null;
  adx?: number | null;
  volatility_pct?: number | null;
  structure?: string;
  regime?: { label: string; trend?: string; volatility?: string; confidence: number; score: number; conflicts: string[] };
  levels?: { support: number[]; resistance: number[] };
};

export type MarketRow = {
  symbol: string;
  exchange: string;
  ticker: { last: number; bid: number; ask: number; change_pct: number | null; quote_volume: number | null; time: string | null } | null;
  ticker_error: string | null;
  h1: FrameAnalysis;
  h4: FrameAnalysis;
  data: { source: string | null; last_candle: string | null; last_sync_at: string | null; last_error: string | null };
  generated_at: string;
};

export function num(value: string | number | null | undefined): number | null {
  if (value === null || value === undefined || value === "") return null;
  const n = typeof value === "number" ? value : Number(value);
  return Number.isFinite(n) ? n : null;
}

export function tone(value: number | null): string {
  if (value === null || value === 0) return "text-text";
  return value > 0 ? "text-teal" : "text-danger";
}

export type BacktestMetrics = {
  net_profit: number;
  net_profit_pct: number;
  trades: number;
  win_rate: number | null;
  profit_factor: number | null;
  avg_trade: number | null;
  max_drawdown_pct: number;
  sharpe: number | null;
  exposure_pct: number;
  signals: number;
  refused: Record<string, number>;
};

export type BacktestTrade = { entry_time: string; exit_time: string; entry: number; exit: number; pnl: number; pnl_pct: number; exit_reason: string };

export type BacktestRun = {
  id: string;
  strategy: string;
  strategy_version: string;
  symbol: string;
  years: number;
  fee_rate: number;
  slippage_rate: number;
  train_share: number;
  status: "queued" | "running" | "done" | "failed";
  error: string | null;
  created_at: string;
  summary?: { is_trades: number; is_pf: number | null; is_net: number; oos_trades: number; oos_pf: number | null; oos_net: number };
  result?: {
    in_sample: BacktestMetrics;
    out_of_sample: BacktestMetrics;
    equity: [string, number][];
    trades: BacktestTrade[];
    data: { from: string; to: string; split: string; candles: number; problems: string[] };
  } | null;
};
