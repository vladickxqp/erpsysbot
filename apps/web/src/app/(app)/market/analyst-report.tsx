"use client";

import { Sparkles } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useState, useTransition } from "react";
import { Button } from "@/components/ui/button";
import { Badge, Panel } from "@/components/ui/panel";
import { ApiError, api } from "@/lib/api-client";

type Report = {
  summary: string;
  regime: string;
  scenarios: { name: string; condition: string; invalidation: string }[];
  risks: string[];
  data_gaps: string[];
  confidence: "low" | "medium" | "high";
};

const CONFIDENCE_TONE = { low: "warn", medium: "primary", high: "teal" } as const;

/** On-demand AI reading of the computed analysis for one pair. Text only: it never trades. */
export function AnalystReport({ symbol }: { symbol: string }) {
  const t = useTranslations("analyst");
  const te = useTranslations("errors");
  const locale = useLocale();
  const [reports, setReports] = useState<Record<string, Report>>({});
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();
  const report = reports[symbol];

  const ask = () =>
    startTransition(async () => {
      setError(null);
      try {
        const r = await api<{ report: Report }>("/analyst/report", { method: "POST", body: { symbol, locale } });
        setReports((prev) => ({ ...prev, [symbol]: r.report }));
      } catch (e) {
        const code = e instanceof ApiError ? e.code : "unknown";
        setError(t.has(`errors.${code}`) ? t(`errors.${code}`) : te.has(code) ? te(code) : te("unknown"));
      }
    });

  return (
    <Panel
      title={t("title")}
      icon={<Sparkles className="size-4" />}
      action={
        <Button size="sm" variant="secondary" busy={pending} onClick={ask}>
          {report ? t("again") : t("ask")}
        </Button>
      }
    >
      {error && (
        <p className="text-sm text-danger" role="alert">
          {error}
        </p>
      )}
      {!report && !error && <p className="text-sm text-text-2">{t("intro")}</p>}
      {report && (
        <div className="space-y-3 text-sm">
          <div className="flex items-center gap-2">
            <Badge tone={CONFIDENCE_TONE[report.confidence]}>{t(`confidence.${report.confidence}`)}</Badge>
          </div>
          <p>{report.summary}</p>
          <p className="text-text-2">{report.regime}</p>
          {report.scenarios.length > 0 && (
            <div className="grid gap-2 sm:grid-cols-2">
              {report.scenarios.map((s) => (
                <div key={s.name} className="rounded-sm border border-line p-3">
                  <p className="font-semibold">{s.name}</p>
                  <p className="mt-1 text-[13px]">
                    <span className="text-text-2">{t("condition")}: </span>
                    {s.condition}
                  </p>
                  <p className="mt-1 text-[13px]">
                    <span className="text-text-2">{t("invalidation")}: </span>
                    {s.invalidation}
                  </p>
                </div>
              ))}
            </div>
          )}
          {report.risks.length > 0 && (
            <div>
              <p className="text-[12px] uppercase tracking-[0.08em] text-text-2">{t("risks")}</p>
              <ul className="list-disc pl-5">
                {report.risks.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            </div>
          )}
          {report.data_gaps.length > 0 && (
            <div>
              <p className="text-[12px] uppercase tracking-[0.08em] text-text-2">{t("gaps")}</p>
              <ul className="list-disc pl-5 text-text-2">
                {report.data_gaps.map((g) => (
                  <li key={g}>{g}</li>
                ))}
              </ul>
            </div>
          )}
          <p className="text-[12px] text-warn">{t("disclaimer")}</p>
        </div>
      )}
    </Panel>
  );
}
