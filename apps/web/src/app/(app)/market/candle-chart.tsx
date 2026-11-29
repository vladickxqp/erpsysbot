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
      layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: "#9AAAC0", fontFamily: "inherit" },
      grid: { vertLines: { color: "rgba(154,170,192,0.06)" }, horzLines: { color: "rgba(154,170,192,0.06)" } },
      rightPriceScale: { borderColor: "rgba(154,170,192,0.2)" },
      timeScale: { borderColor: "rgba(154,170,192,0.2)", timeVisible: true },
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
      upColor: "#42E6D0",
      downColor: "#FF6B81",
      borderVisible: false,
      wickUpColor: "#42E6D0",
      wickDownColor: "#FF6B81",
    });
    candles.setData(rows.map(([t, o, h, l, cl]) => ({ time: t as UTCTimestamp, open: o, high: h, low: l, close: cl })));
    const volume = c.addSeries(HistogramSeries, { priceScaleId: "", priceFormat: { type: "volume" }, color: "rgba(84,200,255,0.25)" });
    volume.priceScale().applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } });
    volume.setData(rows.map(([t, o, , , cl, v]) => ({ time: t as UTCTimestamp, value: v, color: cl >= o ? "rgba(66,230,208,0.3)" : "rgba(255,107,129,0.3)" })));
    for (const price of levels?.support ?? []) {
      candles.createPriceLine({ price, color: "rgba(66,230,208,0.6)", lineStyle: 2, lineWidth: 1, axisLabelVisible: true, title: "S" });
    }
    for (const price of levels?.resistance ?? []) {
      candles.createPriceLine({ price, color: "rgba(255,107,129,0.6)", lineStyle: 2, lineWidth: 1, axisLabelVisible: true, title: "R" });
    }
    c.timeScale().fitContent();
    return () => {
      c.removeSeries(candles);
      c.removeSeries(volume);
    };
  }, [rows, levels]);

  return <div ref={box} className="h-[420px] w-full" />;
}
