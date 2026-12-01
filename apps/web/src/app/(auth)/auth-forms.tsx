"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { useState, useTransition } from "react";
import { Button } from "@/components/ui/button";
import { Checkbox, Field, Input, Select } from "@/components/ui/field";
import { ApiError, api } from "@/lib/api-client";
import type { Me } from "@/lib/api-types";
import { errorKey } from "@/lib/errors";
import { LOCALE_COOKIE, LOCALES, type Locale } from "@/i18n/locales";

function rememberLocale(locale: Locale) {
  document.cookie = `${LOCALE_COOKIE}=${locale}; path=/; max-age=31536000; samesite=lax`;
}

function useSubmit() {
  const router = useRouter();
  const t = useTranslations("errors");
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();
  const run = (action: () => Promise<Me>) => {
    setError(null);
    startTransition(async () => {
      try {
        const me = await action();
        rememberLocale(me.profile.interface_locale);
        router.replace("/");
        router.refresh();
      } catch (e) {
        setError(t(e instanceof ApiError ? errorKey(e.code, e.fields) : "unknown"));
      }
    });
  };
  return { error, pending, run };
}

function FormError({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <p role="alert" className="rounded-sm border border-danger/40 bg-danger/10 px-3 py-2 text-sm text-danger">
      {message}
    </p>
  );
}

export function LoginForm() {
  const t = useTranslations("auth");
  const { error, pending, run } = useSubmit();
  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        const form = new FormData(e.currentTarget);
        run(() => api<Me>("/auth/login", { body: { email: form.get("email"), password: form.get("password") } }));
      }}
    >
      <h1 className="text-xl font-semibold">{t("loginTitle")}</h1>
      <Field label={t("email")} htmlFor="email">
        <Input id="email" name="email" type="email" autoComplete="email" required />
      </Field>
      <Field label={t("password")} htmlFor="password">
        <Input id="password" name="password" type="password" autoComplete="current-password" required />
      </Field>
      <FormError message={error} />
      <Button type="submit" className="w-full" busy={pending}>
        {t("submitLogin")}
      </Button>
      <p className="text-center text-sm">
        <Link href="/register" className="text-primary hover:underline">
          {t("toRegister")}
        </Link>
      </p>
    </form>
  );
}

export function RegisterForm({ invite }: { invite?: string }) {
  const t = useTranslations("auth");
  const tl = useTranslations("locales");
  const current = useLocale() as Locale;
  const { error, pending, run } = useSubmit();
  const legal = (kind: string) => {
    const LegalLink = (chunks: React.ReactNode) => (
      <Link href={`/legal/${kind}`} target="_blank" className="text-primary hover:underline">
        {chunks}
      </Link>
    );
    return LegalLink;
  };
  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        const form = new FormData(e.currentTarget);
        run(() =>
          api<Me>("/auth/register", {
            body: {
              email: form.get("email"),
              password: form.get("password"),
              display_name: form.get("display_name"),
              interface_locale: form.get("interface_locale"),
              accept_terms: form.get("accept_terms") === "on",
              accept_privacy: form.get("accept_privacy") === "on",
              confirm_age: form.get("confirm_age") === "on",
              invite: invite || null,
            },
          }),
        );
      }}
    >
      <h1 className="text-xl font-semibold">{t("registerTitle")}</h1>
      <Field label={t("displayName")} htmlFor="display_name">
        <Input id="display_name" name="display_name" autoComplete="given-name" maxLength={80} required />
      </Field>
      <Field label={t("email")} htmlFor="email">
        <Input id="email" name="email" type="email" autoComplete="email" required />
      </Field>
      <Field label={t("password")} htmlFor="password" hint={t("passwordRule")}>
        <Input id="password" name="password" type="password" autoComplete="new-password" minLength={10} required />
      </Field>
      <Field label={t("language")} htmlFor="interface_locale">
        <Select id="interface_locale" name="interface_locale" defaultValue={current}>
          {LOCALES.map((l) => (
            <option key={l} value={l}>
              {tl(l)}
            </option>
          ))}
        </Select>
      </Field>
      <div className="space-y-2.5 pt-1">
        <Checkbox id="accept_terms" name="accept_terms" required>
          {t.rich("acceptTerms", { link: legal("terms") })}
        </Checkbox>
        <Checkbox id="accept_privacy" name="accept_privacy" required>
          {t.rich("acceptPrivacy", { link: legal("privacy") })}
        </Checkbox>
        <Checkbox id="confirm_age" name="confirm_age" required>
          {t("confirmAge")}
        </Checkbox>
      </div>
      <FormError message={error} />
      <Button type="submit" className="w-full" busy={pending}>
        {t("submitRegister")}
      </Button>
      <p className="text-center text-sm">
        <Link href="/login" className="text-primary hover:underline">
          {t("toLogin")}
        </Link>
      </p>
    </form>
  );
}
