import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { FearGreed, type Sentiment } from "@/components/fear-greed";
import { apiGet } from "@/lib/api-server";
import type { MarketRow } from "@/lib/trade-types";
import { MarketView } from "./market-view";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("market"))("title") };
}

export default async function MarketPage() {
  const [overview, sentiment] = await Promise.all([
    apiGet<MarketRow[]>("/api/market/overview"),
    apiGet<Sentiment>("/api/market/sentiment"),
  ]);
  const t = await getTranslations("market");
  return (
    <div className="space-y-5">
      <h1 className="text-2xl font-semibold">{t("title")}</h1>
      <MarketView initial={overview.ok ? overview.data : []} />
      <div className="max-w-md">
        <FearGreed data={sentiment.ok ? sentiment.data : null} />
      </div>
    </div>
  );
}
