"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useState, useTransition } from "react";
import { Button } from "@/components/ui/button";
import { Checkbox, Field, Input, Select } from "@/components/ui/field";
import { ApiError, api } from "@/lib/api-client";
import type { Me } from "@/lib/api-types";
import { errorKey } from "@/lib/errors";
import { LOCALE_COOKIE, LOCALES, type Locale } from "@/i18n/locales";

function rememberLocale(locale: Locale) {
  document.cookie = `${LOCALE_COOKIE}=${locale}; path=/; max-age=31536000; samesite=lax`;
}

type Challenge = { code_required: true; challenge: string };

function useSubmit() {
  const router = useRouter();
  const t = useTranslations("errors");
  const [error, setError] = useState<string | null>(null);
  const [challenge, setChallenge] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();
  const run = (action: () => Promise<Me | Challenge>) => {
    setError(null);
    startTransition(async () => {
      try {
        const out = await action();
        if ("code_required" in out) {
          setChallenge(out.challenge);
          return;
        }
        rememberLocale(out.profile.interface_locale);
        router.replace("/");
        router.refresh();
      } catch (e) {
        setError(t(e instanceof ApiError ? errorKey(e.code, e.fields) : "unknown"));
      }
    });
  };
  return { error, pending, run, challenge };
}

const RESEND_SECONDS = 60;

/** Second step: the six-digit code from the mail. */
function CodeStep({ challenge, title }: { challenge: string; title: string }) {
  const t = useTranslations("auth");
  const te = useTranslations("errors");
  const { error, pending, run } = useSubmit();
  const [wait, setWait] = useState(RESEND_SECONDS);
  const [note, setNote] = useState<string | null>(null);
  useEffect(() => {
    if (wait <= 0) return;
    const id = setTimeout(() => setWait((w) => w - 1), 1000);
    return () => clearTimeout(id);
  }, [wait]);
  const resend = async () => {
    setNote(null);
    try {
      await api("/auth/resend", { body: { challenge } });
      setWait(RESEND_SECONDS);
      setNote(t("codeSent"));
    } catch (e) {
      setNote(te(e instanceof ApiError ? errorKey(e.code, e.fields) : "unknown"));
    }
  };
  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        const code = String(new FormData(e.currentTarget).get("code") ?? "").replace(/\D/g, "");
        run(() => api<Me>("/auth/verify", { body: { challenge, code } }));
      }}
    >
      <h1 className="text-xl font-semibold">{title}</h1>
      <p className="text-sm text-text-2">{t("codeHint")}</p>
      <Field label={t("code")} htmlFor="code">
        <Input
          id="code"
          name="code"
          inputMode="numeric"
          autoComplete="one-time-code"
          pattern="[0-9]{6}"
          maxLength={6}
          required
          autoFocus
          className="text-center font-mono text-[22px] tracking-[0.4em]"
        />
      </Field>
      <FormError message={error} />
      <Button type="submit" className="w-full" busy={pending}>
        {t("confirm")}
      </Button>
      <p className="text-center text-sm">
        <button type="button" onClick={resend} disabled={wait > 0} className="text-primary hover:underline disabled:text-text-2 disabled:no-underline">
          {wait > 0 ? t("resendIn", { s: wait }) : t("resend")}
        </button>
      </p>
      {note && <p className="text-center text-[13px] text-text-2">{note}</p>}
    </form>
  );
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
  const { error, pending, run, challenge } = useSubmit();
  if (challenge) return <CodeStep challenge={challenge} title={t("loginTitle")} />;
  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        const form = new FormData(e.currentTarget);
        run(() => api<Me | Challenge>("/auth/login", { body: { email: form.get("email"), password: form.get("password") } }));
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
  const { error, pending, run, challenge } = useSubmit();
  const legal = (kind: string) => {
    const LegalLink = (chunks: React.ReactNode) => (
      <Link href={`/legal/${kind}`} target="_blank" className="text-primary hover:underline">
        {chunks}
      </Link>
    );
    return LegalLink;
  };
  if (challenge) return <CodeStep challenge={challenge} title={t("confirmEmail")} />;
  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        const form = new FormData(e.currentTarget);
        run(() =>
          api<Me | Challenge>("/auth/register", {
            body: {
              email: form.get("email"),
              password: form.get("password"),
              display_name: form.get("display_name"),
              interface_locale: form.get("interface_locale"),
              accept_terms: form.get("accept_terms") === "on",
              accept_privacy: form.get("accept_privacy") === "on",
              confirm_age: form.get("confirm_age") === "on",
              accept_cookies: form.get("accept_cookies") === "on",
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
        <Checkbox id="accept_cookies" name="accept_cookies" required>
          {t("acceptCookies")}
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
