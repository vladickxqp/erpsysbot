"use client";

import { Download, MonitorSmartphone } from "lucide-react";
import { useRouter } from "next/navigation";
import { useFormatter, useTranslations } from "next-intl";
import { useState, useTransition } from "react";
import { Button, buttonClass } from "@/components/ui/button";
import { Field, Input, Select, Textarea } from "@/components/ui/field";
import { Badge } from "@/components/ui/panel";
import { ApiError, api } from "@/lib/api-client";
import type { Profile, SessionInfo } from "@/lib/api-types";
import { errorKey } from "@/lib/errors";
import { LOCALE_COOKIE, LOCALES } from "@/i18n/locales";

const LEVELS = ["school", "university", "vocational", "professional", "independent"] as const;

function useAction() {
  const te = useTranslations("errors");
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [pending, startTransition] = useTransition();
  const run = (action: () => Promise<void>) => {
    setError(null);
    setDone(false);
    startTransition(async () => {
      try {
        await action();
        setDone(true);
      } catch (e) {
        setError(te(e instanceof ApiError ? errorKey(e.code, e.fields) : "unknown"));
      }
    });
  };
  return { error, done, pending, run };
}

function Status({ error, done, doneText }: { error: string | null; done: boolean; doneText: string }) {
  if (error)
    return (
      <p role="alert" className="text-sm text-danger">
        {error}
      </p>
    );
  if (done)
    return (
      <p role="status" className="text-sm text-teal">
        {doneText}
      </p>
    );
  return null;
}

export function ProfileForm({ profile }: { profile: Profile }) {
  const t = useTranslations("settings");
  const tl = useTranslations("locales");
  const tc = useTranslations("common");
  const router = useRouter();
  const { error, done, pending, run } = useAction();
  return (
    <form
      className="grid gap-4 sm:grid-cols-2"
      onSubmit={(e) => {
        e.preventDefault();
        const form = new FormData(e.currentTarget);
        const level = String(form.get("education_level") || "");
        const locale = String(form.get("interface_locale"));
        run(async () => {
          await api("/me/profile", {
            method: "PATCH",
            body: {
              display_name: form.get("display_name"),
              interface_locale: locale,
              education_level: level || null,
              goal_text: String(form.get("goal_text") ?? "").trim() || null,
            },
          });
          document.cookie = `${LOCALE_COOKIE}=${locale}; path=/; max-age=31536000; samesite=lax`;
          router.refresh();
        });
      }}
    >
      <Field label={t("displayName")} htmlFor="display_name">
        <Input id="display_name" name="display_name" defaultValue={profile.display_name} maxLength={80} required />
      </Field>
      <Field label={t("interfaceLanguage")} htmlFor="interface_locale">
        <Select id="interface_locale" name="interface_locale" defaultValue={profile.interface_locale}>
          {LOCALES.map((l) => (
            <option key={l} value={l}>
              {tl(l)}
            </option>
          ))}
        </Select>
      </Field>
      <Field label={t("educationLevel")} htmlFor="education_level">
        <Select id="education_level" name="education_level" defaultValue={profile.education_level ?? ""}>
          <option value="">{t("levels.none")}</option>
          {LEVELS.map((l) => (
            <option key={l} value={l}>
              {t(`levels.${l}`)}
            </option>
          ))}
        </Select>
      </Field>
      <div className="sm:col-span-2" id="goal">
        <Field label={t("goal")} htmlFor="goal_text">
          <Textarea id="goal_text" name="goal_text" defaultValue={profile.goal_text ?? ""} maxLength={500} rows={3} />
        </Field>
      </div>
      <div className="flex items-center gap-3 sm:col-span-2">
        <Button type="submit" busy={pending}>
          {tc("save")}
        </Button>
        <Status error={error} done={done} doneText={tc("saved")} />
      </div>
    </form>
  );
}

export function PasswordForm() {
  const t = useTranslations("settings");
  const { error, done, pending, run } = useAction();
  return (
    <form
      className="grid gap-4 sm:grid-cols-2"
      onSubmit={(e) => {
        e.preventDefault();
        const el = e.currentTarget;
        const form = new FormData(el);
        run(async () => {
          await api("/me/password", {
            body: { current_password: form.get("current_password"), new_password: form.get("new_password") },
          });
          el.reset();
        });
      }}
    >
      <Field label={t("currentPassword")} htmlFor="current_password">
        <Input id="current_password" name="current_password" type="password" autoComplete="current-password" required />
      </Field>
      <Field label={t("newPassword")} htmlFor="new_password">
        <Input id="new_password" name="new_password" type="password" autoComplete="new-password" minLength={10} required />
      </Field>
      <div className="flex flex-wrap items-center gap-3 sm:col-span-2">
        <Button type="submit" variant="secondary" busy={pending}>
          {t("changePassword")}
        </Button>
        <Status error={error} done={done} doneText={t("passwordChanged")} />
      </div>
    </form>
  );
}

export function SessionList({ sessions }: { sessions: SessionInfo[] }) {
  const t = useTranslations("settings");
  const format = useFormatter();
  const router = useRouter();
  const [busy, setBusy] = useState<string | null>(null);
  return (
    <ul className="divide-y divide-line">
      {sessions.map((s) => (
        <li key={s.id} className="flex flex-wrap items-center gap-3 py-3 first:pt-0 last:pb-0">
          <MonitorSmartphone className="size-5 shrink-0 text-text-2" aria-hidden />
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm" title={s.user_agent ?? undefined}>
              {s.user_agent ?? t("unknownDevice")}
            </p>
            <p className="text-[12px] text-text-2">
              {t("lastSeen", { time: format.relativeTime(new Date(s.last_seen_at)) })}
            </p>
          </div>
          {s.current ? (
            <Badge tone="primary">{t("thisDevice")}</Badge>
          ) : (
            <Button
              variant="ghost"
              size="sm"
              busy={busy === s.id}
              onClick={async () => {
                setBusy(s.id);
                try {
                  await api(`/me/sessions/${s.id}`, { method: "DELETE" });
                } finally {
                  setBusy(null);
                  router.refresh();
                }
              }}
            >
              {t("signOutDevice")}
            </Button>
          )}
        </li>
      ))}
    </ul>
  );
}

export function DataControls() {
  const t = useTranslations("settings");
  const router = useRouter();
  const { error, pending, run } = useAction();
  return (
    <div className="space-y-6">
      <a href="/api/me/export" className={buttonClass("secondary")} download>
        <Download className="size-4" aria-hidden />
        {t("export")}
      </a>
      <form
        className="space-y-3 rounded-sm border border-danger/30 p-4"
        onSubmit={(e) => {
          e.preventDefault();
          const form = new FormData(e.currentTarget);
          run(async () => {
            await api("/me/delete", { body: { password: form.get("password") } });
            router.replace("/register");
            router.refresh();
          });
        }}
      >
        <h3 className="text-sm font-semibold text-danger">{t("deleteTitle")}</h3>
        <Field label={t("deleteConfirm")} htmlFor="delete_password" error={error ?? undefined}>
          <Input id="delete_password" name="password" type="password" autoComplete="current-password" required />
        </Field>
        <Button type="submit" variant="danger" busy={pending}>
          {t("deleteButton")}
        </Button>
      </form>
    </div>
  );
}
