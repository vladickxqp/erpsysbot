import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { apiGet } from "@/lib/api-server";
import type { BacktestRun, StrategyInfo } from "@/lib/trade-types";
import { BacktestView } from "./backtest-view";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("backtestPage"))("title") };
}

export default async function BacktestPage() {
  const [runs, strategies, instruments] = await Promise.all([
    apiGet<BacktestRun[]>("/api/backtests"),
    apiGet<StrategyInfo[]>("/api/strategies"),
    apiGet<{ symbol: string }[]>("/api/market/instruments"),
  ]);
  const t = await getTranslations("backtestPage");
  return (
    <div className="space-y-5">
      <h1 className="text-[26px] font-semibold tracking-[-0.02em] sm:text-[30px]">{t("title")}</h1>
      <BacktestView
        initial={runs.ok ? runs.data : []}
        strategies={strategies.ok ? strategies.data : []}
        symbols={instruments.ok ? instruments.data.map((i) => i.symbol) : []}
      />
    </div>
  );
}
