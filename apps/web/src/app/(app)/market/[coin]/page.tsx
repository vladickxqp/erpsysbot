import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { apiGet } from "@/lib/api-server";
import { coinFromSlug } from "@/lib/coins";
import type { MarketRow } from "@/lib/trade-types";
import { CoinView } from "../coin-view";

type Props = { params: Promise<{ coin: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  return { title: coinFromSlug((await params).coin) };
}

export default async function CoinPage({ params }: Props) {
  const symbol = coinFromSlug((await params).coin);
  if (!/^[A-Z0-9]{1,20}\/USDT$/.test(symbol)) notFound();
  const overview = await apiGet<MarketRow[]>("/api/market/overview");
  const row = overview.ok ? (overview.data.find((r) => r.symbol === symbol) ?? null) : null;
  return <CoinView key={symbol} symbol={symbol} initial={row} />;
}
