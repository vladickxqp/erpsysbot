import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { apiGet } from "@/lib/api-server";
import type { MarketRow } from "@/lib/trade-types";
import { MarketView } from "./market-view";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("market"))("title") };
}

export default async function MarketPage() {
  const overview = await apiGet<MarketRow[]>("/api/market/overview");
  const t = await getTranslations("market");
  return (
    <div className="space-y-5">
      <h1 className="text-2xl font-semibold">{t("title")}</h1>
      <MarketView initial={overview.ok ? overview.data : []} />
    </div>
  );
}
