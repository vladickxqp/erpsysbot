import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { apiGet } from "@/lib/api-server";
import type { BotState, StrategyInfo } from "@/lib/trade-types";
import { BotControls } from "./bot-controls";
import { type Expectations, ExpectationsPanel } from "./expectations";
import { WhyPanel } from "./why-panel";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("botPage"))("title") };
}

export default async function BotPage() {
  const [bot, strategies, instruments, expect] = await Promise.all([
    apiGet<BotState>("/api/bot"),
    apiGet<StrategyInfo[]>("/api/strategies"),
    apiGet<{ symbol: string }[]>("/api/market/instruments"),
    apiGet<Expectations>("/api/bot/expectations"),
  ]);
  const list = strategies.ok ? strategies.data : [];
  const names = Object.fromEntries(list.flatMap((s) => [[s.id, s.name], [`${s.id}.short`, `${s.name} · Short`]]));
  const t = await getTranslations("botPage");
  if (!bot.ok) throw new Error(bot.code);
  return (
    <div className="space-y-5">
      <h1 className="text-[26px] font-semibold tracking-[-0.02em] sm:text-[30px]">{t("title")}</h1>
      <WhyPanel names={names} />
      <BotControls
        initial={bot.data}
        strategies={strategies.ok ? strategies.data : []}
        symbols={instruments.ok && instruments.data.length ? instruments.data.map((i) => i.symbol) : bot.data.symbols}
      />
      {expect.ok && <ExpectationsPanel data={expect.data} names={names} />}
    </div>
  );
}
