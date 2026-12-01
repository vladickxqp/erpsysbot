"use client";

import { CandlestickSeries, ColorType, createChart, HistogramSeries, type IChartApi, type UTCTimestamp } from "lightweight-charts";
import { useEffect, useRef } from "react";

export type CandleRow = [number, number, number, number, number, number]; // time(s), o, h, l, c, v

/** Candles and volume from stored exchange data. Lightweight Charts by TradingView (Apache-2.0). */
export function CandleChart({ rows, levels }: { rows: CandleRow[]; levels?: { support: number[]; resistance: number[] } }) {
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
    c.timeScale().fitContent();
    return () => {
      c.removeSeries(candles);
      c.removeSeries(volume);
    };
  }, [rows, levels]);

  return <div ref={box} className="h-[420px] w-full" />;
}
