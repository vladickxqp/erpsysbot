import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { Panel } from "@/components/ui/panel";
import { apiGet } from "@/lib/api-server";
import type { Me, SessionInfo } from "@/lib/api-types";
import { DataControls, PasswordForm, ProfileForm, SessionList } from "./settings-forms";
import { ExchangeKey, type ExchangeStatus } from "./exchange-key";
import { type InviteList, Invites } from "./invites";
import { TelegramLink, type TelegramStatus } from "./telegram-link";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("settings"))("title") };
}

export default async function SettingsPage() {
  const [me, sessions, telegram, demoKey, liveKey, invites] = await Promise.all([
    apiGet<Me>("/api/me"),
    apiGet<SessionInfo[]>("/api/me/sessions"),
    apiGet<TelegramStatus>("/api/telegram"),
    apiGet<ExchangeStatus>("/api/exchange/credentials/demo"),
    apiGet<ExchangeStatus>("/api/exchange/credentials/live"),
    apiGet<InviteList>("/api/admin/invites"),
  ]);
  const tt = await getTranslations("telegram");
  const tx = await getTranslations("exchangeKey");
  const t = await getTranslations("settings");
  const ti = await getTranslations("invites");
  if (!me.ok) throw new Error(me.code);
  return (
    <div className="max-w-3xl space-y-5">
      <h1 className="text-[26px] font-semibold tracking-[-0.02em] sm:text-[30px]">{t("title")}</h1>
      <Panel title={t("profile")}>
        <ProfileForm profile={me.data.profile} />
      </Panel>
      <Panel title={t("password")}>
        <PasswordForm />
      </Panel>
      <Panel title={tt("title")}>
        <TelegramLink initial={telegram.ok ? telegram.data : { configured: false, linked: false, username: null }} />
      </Panel>
      <Panel title={tx("titleDemo")}>
        <ExchangeKey environment="demo" initial={demoKey.ok ? demoKey.data : { configured: false, connected: false }} />
      </Panel>
      <Panel title={tx("title")}>
        <ExchangeKey environment="live" initial={liveKey.ok ? liveKey.data : { configured: false, connected: false }} />
      </Panel>
      {me.data.is_admin && invites.ok && (
        <Panel title={ti("title")}>
          <Invites initial={invites.data} />
        </Panel>
      )}
      <Panel title={t("sessions")}>
        <SessionList sessions={sessions.ok ? sessions.data : []} />
      </Panel>
      <Panel title={t("data")}>
        <DataControls />
      </Panel>
    </div>
  );
}
