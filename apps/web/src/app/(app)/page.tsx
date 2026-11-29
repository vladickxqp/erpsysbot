import { Bot, Cpu, Radar, ShieldAlert, Target, Wallet } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { getFormatter, getTranslations } from "next-intl/server";
import { buttonClass } from "@/components/ui/button";
import { Badge, Panel } from "@/components/ui/panel";
import { NotConfigured, Planned } from "@/components/ui/states";
import { apiGet } from "@/lib/api-server";
import type { AiStatus, Me } from "@/lib/api-types";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("nav"))("home") };
}

export default async function Dashboard() {
  const [me, ai] = await Promise.all([apiGet<Me>("/api/me"), apiGet<AiStatus>("/api/ai/status")]);
  const t = await getTranslations("home");
  const format = await getFormatter();
  const profile = me.ok ? me.data.profile : null;

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="font-mono text-[12px] uppercase tracking-[0.2em] text-primary/80">VEKTOR</p>
          <h1 className="mt-1 text-2xl font-semibold sm:text-[28px]">{t("welcome", { name: profile?.display_name ?? "" })}</h1>
        </div>
        <p className="font-mono text-[12px] text-text-2 tabular">
          {format.dateTime(new Date(), { weekday: "long", day: "numeric", month: "long" })}
        </p>
      </header>

      <div className="flex items-start gap-3 rounded-md border border-warn/30 bg-warn/5 p-4 text-sm">
        <ShieldAlert className="mt-0.5 size-4 shrink-0 text-warn" aria-hidden />
        <p>
          <span className="font-semibold text-warn">{t("risk")}: </span>
          {t("riskText")}
        </p>
      </div>

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        <Panel title={t("portfolio")} icon={<Wallet className="size-4 text-teal" aria-hidden />}>
          <Planned phase={10} />
        </Panel>
        <Panel title={t("bot")} icon={<Bot className="size-4 text-primary" aria-hidden />}>
          <Planned phase={7} />
        </Panel>
        <Panel title={t("signals")} icon={<Radar className="size-4 text-violet" aria-hidden />}>
          <Planned phase={6} />
        </Panel>

        <Panel
          title={t("goal")}
          icon={<Target className="size-4 text-teal" aria-hidden />}
          action={
            <Link href="/settings#goal" className="text-[13px] text-primary hover:underline">
              {profile?.goal_text ? t("editGoal") : t("goalEmpty")}
            </Link>
          }
        >
          {profile?.goal_text ? (
            <p className="text-[15px] leading-relaxed">{profile.goal_text}</p>
          ) : (
            <Link href="/settings#goal" className={buttonClass("secondary", "sm")}>
              {t("goalEmpty")}
            </Link>
          )}
        </Panel>

        <Panel title={t("ai")} icon={<Cpu className="size-4 text-violet" aria-hidden />}>
          {ai.ok && ai.data.configured ? (
            <dl className="space-y-2 text-sm">
              <div className="flex justify-between gap-3">
                <dt className="text-text-2">{t("aiProvider")}</dt>
                <dd>
                  <Badge tone="teal">{t("aiReady")}</Badge> <span className="ml-1 capitalize">{ai.data.provider}</span>
                </dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-text-2">{t("aiModels")}</dt>
                <dd className="truncate font-mono text-[12px]">
                  {ai.data.models?.smart} · {ai.data.models?.fast}
                </dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-text-2">{t("aiToday")}</dt>
                <dd className="tabular">
                  {ai.data.today_used} / {ai.data.today_limit}
                </dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-text-2">{t("aiMonth")}</dt>
                <dd className="tabular">{format.number(ai.data.month_spent, { style: "currency", currency: ai.data.currency })}</dd>
              </div>
            </dl>
          ) : (
            <NotConfigured>
              <div className="space-y-1 text-[13px] text-text-2">
                <p>{t("aiSetup")}</p>
                <code className="block rounded-sm border border-line bg-panel px-2 py-1.5 font-mono text-[12px] text-text">
                  ANTHROPIC_API_KEY · GEMINI_API_KEY → .env
                </code>
              </div>
            </NotConfigured>
          )}
        </Panel>
      </div>
    </div>
  );
}
