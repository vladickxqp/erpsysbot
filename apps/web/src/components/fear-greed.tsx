import { getTranslations } from "next-intl/server";
import { Panel } from "@/components/ui/panel";

export type Sentiment = {
  fear_greed: {
    latest: { day: string; value: number; label: string } | null;
    history: { day: string; value: number }[];
    fetched_at: string | null;
    source: { name: string; url: string };
  };
};

function color(v: number) {
  if (v < 25) return "#F87171";
  if (v < 45) return "#FFB454";
  if (v <= 55) return "#9BA1A6";
  if (v <= 75) return "#7FE0A8";
  return "#4ADE9B";
}

/** Crypto Fear & Greed Index with its 30-day history; the source is always named and linked. */
export async function FearGreed({ data }: { data: Sentiment | null }) {
  const t = await getTranslations("sentiment");
  const fg = data?.fear_greed;
  const latest = fg?.latest;
  const max = Math.max(1, fg?.history.length ?? 1);
  return (
    <Panel title={t("title")}>
      {!fg || !latest ? (
        <p className="text-sm text-text-2">{t("noData")}</p>
      ) : (
        <div className="space-y-3">
          <div className="flex items-baseline gap-3">
            <span className="font-mono text-3xl font-semibold tabular" style={{ color: color(latest.value) }}>
              {latest.value}
            </span>
            <span className="text-sm">{t.has(`labels.${latest.label}`) ? t(`labels.${latest.label}`) : latest.label}</span>
            <span className="ml-auto text-[12px] text-text-2">{latest.day}</span>
          </div>
          <svg viewBox={`0 0 ${max * 6} 40`} className="h-10 w-full" preserveAspectRatio="none" role="img" aria-label={t("history")}>
            {fg.history.map((h, i) => (
              <rect key={h.day} x={i * 6} y={40 - (h.value / 100) * 40} width={4} height={(h.value / 100) * 40} fill={color(h.value)} opacity={0.8}>
                <title>{`${h.day}: ${h.value}`}</title>
              </rect>
            ))}
          </svg>
          <p className="text-[11px] text-text-2">
            {t("source")}{" "}
            <a href={fg.source.url} target="_blank" rel="noreferrer" className="text-primary hover:underline">
              {fg.source.name}
            </a>
          </p>
        </div>
      )}
    </Panel>
  );
}
