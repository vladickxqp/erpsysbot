import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { getTranslations } from "next-intl/server";
import { FearGreed, type Sentiment } from "@/components/fear-greed";
import { apiGet } from "@/lib/api-server";
import type { MarketRow, StrategyInfo } from "@/lib/trade-types";
import { coinHref } from "@/lib/coins";
import { MarketView } from "./market-view";
import { type Phase, Phases } from "./phases";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("market"))("title") };
}

export default async function MarketPage({ searchParams }: { searchParams: Promise<{ symbol?: string }> }) {
  const { symbol } = await searchParams;
  if (symbol) redirect(coinHref(symbol)); // old links (?symbol=) open the coin's own page
  const [overview, sentiment, phases, strategies] = await Promise.all([
    apiGet<MarketRow[]>("/api/market/overview"),
    apiGet<Sentiment>("/api/market/sentiment"),
    apiGet<Phase[]>("/api/market/phases"),
    apiGet<StrategyInfo[]>("/api/strategies"),
  ]);
  const list = strategies.ok ? strategies.data : [];
  const names = Object.fromEntries(list.flatMap((s) => [[s.id, s.name], [`${s.id}.short`, `${s.name} · Short`]]));
  const t = await getTranslations("market");
  return (
    <div className="space-y-5">
      <h1 className="text-[26px] font-semibold tracking-[-0.02em] sm:text-[30px]">{t("title")}</h1>
      <MarketView initial={overview.ok ? overview.data : []} />
      {phases.ok && phases.data.length > 0 && <Phases rows={phases.data} names={names} />}
      <div className="max-w-md">
        <FearGreed data={sentiment.ok ? sentiment.data : null} />
      </div>
    </div>
  );
}
