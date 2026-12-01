"use client";

import { ColorType, createChart, LineSeries, type UTCTimestamp } from "lightweight-charts";
import { useEffect, useRef } from "react";

/** Equity curve of a backtest: blue up to the split (in-sample), teal after it (out-of-sample). */
export function EquityChart({ points, split }: { points: [string, number][]; split: string }) {
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!box.current) return;
    const c = createChart(box.current, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: "#9BA1A6", fontFamily: "inherit" },
      grid: { vertLines: { color: "rgba(255,255,255,0.06)" }, horzLines: { color: "rgba(255,255,255,0.06)" } },
      rightPriceScale: { borderColor: "rgba(255,255,255,0.2)" },
      timeScale: { borderColor: "rgba(255,255,255,0.2)" },
    });
    const splitTime = Date.parse(split) / 1000;
    const data = points.map(([t, v]) => ({ time: (Date.parse(t) / 1000) as UTCTimestamp, value: v }));
    const ins = c.addSeries(LineSeries, { color: "#E2B866", lineWidth: 2, priceLineVisible: false });
    ins.setData(data.filter((p) => p.time <= splitTime));
    const oos = c.addSeries(LineSeries, { color: "#4ADE9B", lineWidth: 2, priceLineVisible: false });
    oos.setData(data.filter((p) => p.time >= splitTime));
    if (data.length) {
      ins.createPriceLine({ price: data[0].value, color: "rgba(255,255,255,0.4)", lineStyle: 2, lineWidth: 1, axisLabelVisible: false, title: "" });
    }
    c.timeScale().fitContent();
    return () => c.remove();
  }, [points, split]);

  return <div ref={box} className="h-[320px] w-full" />;
}
