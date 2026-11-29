import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { apiGet } from "@/lib/api-server";
import type { BotState, StrategyInfo } from "@/lib/trade-types";
import { BotControls } from "./bot-controls";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("botPage"))("title") };
}

export default async function BotPage() {
  const [bot, strategies, instruments] = await Promise.all([
    apiGet<BotState>("/api/bot"),
    apiGet<StrategyInfo[]>("/api/strategies"),
    apiGet<{ symbol: string }[]>("/api/market/instruments"),
  ]);
  const t = await getTranslations("botPage");
  if (!bot.ok) throw new Error(bot.code);
  return (
    <div className="space-y-5">
      <h1 className="text-2xl font-semibold">{t("title")}</h1>
      <BotControls
        initial={bot.data}
        strategies={strategies.ok ? strategies.data : []}
        symbols={instruments.ok && instruments.data.length ? instruments.data.map((i) => i.symbol) : bot.data.symbols}
      />
    </div>
  );
}
