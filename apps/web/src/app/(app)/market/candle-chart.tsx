"use client";

import {
  CandlestickSeries,
  ColorType,
  createChart,
  createSeriesMarkers,
  HistogramSeries,
  type IChartApi,
  type SeriesMarker,
  type UTCTimestamp,
} from "lightweight-charts";
import { useEffect, useRef } from "react";

export type CandleRow = [number, number, number, number, number, number]; // time(s), o, h, l, c, v

/** A bot trade on this coin: entry and exit become marks on the candles, an open one also gets its levels. */
export type ChartTrade = {
  side?: "long" | "short";
  status: "open" | "closed";
  opened_at: string;
  closed_at: string | null;
  entry_price: string;
  stop: string;
  take: string;
  pnl: string | null;
};

/** The candle a moment falls into (markers must sit on a candle's time). */
function candleAt(rows: CandleRow[], iso: string): number | null {
  const s = Date.parse(iso) / 1000;
  if (!rows.length || s < rows[0][0]) return null;
  let lo = 0;
  let hi = rows.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (rows[mid][0] <= s) lo = mid;
    else hi = mid - 1;
  }
  return rows[lo][0];
}

/** Candles and volume from stored exchange data. Lightweight Charts by TradingView (Apache-2.0). */
export function CandleChart({
  rows,
  levels,
  trades = [],
  height = "h-[420px]",
}: {
  height?: string;
  rows: CandleRow[];
  levels?: { support: number[]; resistance: number[] };
  trades?: ChartTrade[];
}) {
  const box = useRef<HTMLDivElement>(null);
  const chart = useRef<IChartApi | null>(null);

  useEffect(() => {
    if (!box.current) return;
    const c = createChart(box.current, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: "#9BA1A6", fontFamily: "inherit" },
      grid: { vertLines: { color: "rgba(255,255,255,0.06)" }, horzLines: { color: "rgba(255,255,255,0.06)" } },
      rightPriceScale: { borderColor: "rgba(255,255,255,0.2)" },
      timeScale: { borderColor: "rgba(255,255,255,0.2)", timeVisible: true },
      crosshair: { mode: 1 },
    });
    chart.current = c;
    return () => {
      c.remove();
      chart.current = null;
    };
  }, []);

  useEffect(() => {
    const c = chart.current;
    if (!c) return;
    const candles = c.addSeries(CandlestickSeries, {
      upColor: "#4ADE9B",
      downColor: "#F87171",
      borderVisible: false,
      wickUpColor: "#4ADE9B",
      wickDownColor: "#F87171",
    });
    candles.setData(rows.map(([t, o, h, l, cl]) => ({ time: t as UTCTimestamp, open: o, high: h, low: l, close: cl })));
    const volume = c.addSeries(HistogramSeries, { priceScaleId: "", priceFormat: { type: "volume" }, color: "rgba(226,184,102,0.22)" });
    volume.priceScale().applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } });
    volume.setData(rows.map(([t, o, , , cl, v]) => ({ time: t as UTCTimestamp, value: v, color: cl >= o ? "rgba(74,222,155,0.3)" : "rgba(248,113,113,0.3)" })));
    for (const price of levels?.support ?? []) {
      candles.createPriceLine({ price, color: "rgba(74,222,155,0.6)", lineStyle: 2, lineWidth: 1, axisLabelVisible: true, title: "S" });
    }
    for (const price of levels?.resistance ?? []) {
      candles.createPriceLine({ price, color: "rgba(248,113,113,0.6)", lineStyle: 2, lineWidth: 1, axisLabelVisible: true, title: "R" });
    }
    const marks: SeriesMarker<UTCTimestamp>[] = [];
    for (const tr of trades) {
      const short = tr.side === "short";
      const at = candleAt(rows, tr.opened_at);
      if (at !== null) {
        marks.push({
          time: at as UTCTimestamp,
          position: short ? "aboveBar" : "belowBar",
          shape: short ? "arrowDown" : "arrowUp",
          color: short ? "#F87171" : "#4ADE9B",
          text: short ? "Short" : "Long",
        });
      }
      const out = tr.closed_at ? candleAt(rows, tr.closed_at) : null;
      if (out !== null) {
        const pnl = Number(tr.pnl ?? 0);
        marks.push({
          time: out as UTCTimestamp,
          position: short ? "belowBar" : "aboveBar",
          shape: "circle",
          color: pnl > 0 ? "#4ADE9B" : "#F87171",
          text: `${pnl > 0 ? "+" : ""}${pnl.toFixed(2)}`,
        });
      }
      if (tr.status === "open") {
        candles.createPriceLine({ price: Number(tr.entry_price), color: "#E2B866", lineWidth: 1, axisLabelVisible: true, title: "Entry" });
        candles.createPriceLine({ price: Number(tr.stop), color: "#F87171", lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: "Stop" });
        candles.createPriceLine({ price: Number(tr.take), color: "#4ADE9B", lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: "Take" });
      }
    }
    marks.sort((a, b) => a.time - b.time);
    if (marks.length) createSeriesMarkers(candles, marks);
    c.timeScale().fitContent();
    return () => {
      c.removeSeries(candles);
      c.removeSeries(volume);
    };
  }, [rows, levels, trades]);

  return <div ref={box} className={`${height} w-full`} />;
}
