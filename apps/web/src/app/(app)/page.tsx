import { BrainCircuit, Cpu, History, Repeat, Sparkles, Target, Waypoints } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { getFormatter, getTranslations } from "next-intl/server";
import { buttonClass } from "@/components/ui/button";
import { Badge, Panel } from "@/components/ui/panel";
import { NotConfigured, Planned } from "@/components/ui/states";
import { apiGet } from "@/lib/api-server";
import type { AiStatus, Me } from "@/lib/api-types";
import type { TopicBrief } from "@/lib/learn-types";
import { CreateTopic } from "./learn/create-topic";

type Continue = {
  lesson: { id: string; title: string; topic_title: string; updated_at: string } | null;
  topics: TopicBrief[];
};

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("nav"))("home") };
}

export default async function CommandCenter() {
  const [me, ai, cont] = await Promise.all([
    apiGet<Me>("/api/me"),
    apiGet<AiStatus>("/api/ai/status"),
    apiGet<Continue>("/api/learning/continue"),
  ]);
  const t = await getTranslations("home");
  const tc = await getTranslations("homeContinue");
  const format = await getFormatter();
  const profile = me.ok ? me.data.profile : null;

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="font-mono text-[12px] uppercase tracking-[0.2em] text-primary/80">Command Center</p>
          <h1 className="mt-1 text-2xl font-semibold sm:text-[28px]">{t("welcome", { name: profile?.display_name ?? "" })}</h1>
        </div>
        <p className="font-mono text-[12px] text-text-2 tabular">
          {format.dateTime(new Date(), { weekday: "long", day: "numeric", month: "long" })}
        </p>
      </header>

      <section className="lab-grid relative overflow-hidden rounded-lg border border-primary/25 bg-surface p-5 sm:p-6">
        <div className="pointer-events-none absolute -right-24 -top-24 size-72 rounded-full bg-primary/10 blur-3xl" aria-hidden />
        <div className="relative space-y-4">
          <div className="flex items-center gap-2">
            <BrainCircuit className="size-5 text-primary" aria-hidden />
            <h2 className="text-[13px] font-semibold uppercase tracking-[0.12em] text-text">{t("intelligence")}</h2>
          </div>
          {ai.ok && ai.data.configured ? (
            <CreateTopic />
          ) : (
            <NotConfigured>
              <p className="text-[13px] text-text-2">{t("aiSetup")}</p>
            </NotConfigured>
          )}
        </div>
      </section>

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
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
                <dd className="truncate font-mono text-[12px]">{ai.data.models?.smart} · {ai.data.models?.fast}</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-text-2">{t("aiToday")}</dt>
                <dd className="tabular">
                  {ai.data.today_used} / {ai.data.today_limit}
                </dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="text-text-2">{t("aiMonth")}</dt>
                <dd className="tabular">
                  {format.number(ai.data.month_spent, { style: "currency", currency: ai.data.currency })}
                  {ai.data.month_budget > 0 && (
                    <span className="text-text-2">
                      {" / "}
                      {format.number(ai.data.month_budget, { style: "currency", currency: ai.data.currency })}
                    </span>
                  )}
                </dd>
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

        <Panel title={t("continue")} icon={<History className="size-4 text-primary" aria-hidden />}>
          {cont.ok && cont.data.lesson ? (
            <div className="space-y-3">
              <div>
                <p className="font-medium">{cont.data.lesson.title}</p>
                <p className="text-[13px] text-text-2">{cont.data.lesson.topic_title}</p>
              </div>
              <Link href={`/learn/lesson/${cont.data.lesson.id}`} className={buttonClass("primary", "sm")}>
                {tc("resume")}
              </Link>
            </div>
          ) : cont.ok && cont.data.topics.length > 0 ? (
            <ul className="space-y-1.5 text-sm">
              {cont.data.topics.map((topic) => (
                <li key={topic.id}>
                  <Link href={`/learn/${topic.id}`} className="hover:text-primary">
                    {topic.title}
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-text-2">{tc("none")}</p>
          )}
        </Panel>

        <Panel title={t("dailyMission")} icon={<Waypoints className="size-4 text-primary" aria-hidden />}>
          <Planned phase={4} />
        </Panel>

        <Panel title={t("reviews")} icon={<Repeat className="size-4 text-warn" aria-hidden />}>
          <Planned phase={2} />
        </Panel>

        <Panel title={t("progress")} icon={<Sparkles className="size-4 text-teal" aria-hidden />}>
          <Planned phase={4} />
        </Panel>
      </div>
    </div>
  );
}
