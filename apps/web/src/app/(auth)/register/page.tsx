import type { Metadata } from "next";
import Link from "next/link";
import { getTranslations } from "next-intl/server";
import { apiGet } from "@/lib/api-server";
import { RegisterForm } from "../auth-forms";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("auth"))("registerTitle") };
}

export default async function RegisterPage({ searchParams }: { searchParams: Promise<{ invite?: string }> }) {
  const { invite } = await searchParams;
  const state = await apiGet<{ mode: string; allowed: boolean }>(
    `/api/auth/registration${invite ? `?invite=${encodeURIComponent(invite)}` : ""}`,
  );
  if (state.ok && !state.data.allowed) {
    const te = await getTranslations("errors");
    const t = await getTranslations("auth");
    const reason = state.data.mode === "closed" ? "registration_closed" : invite ? "invite_invalid" : "invite_required";
    return (
      <div className="space-y-4">
        <h1 className="text-xl font-semibold">{t("registerTitle")}</h1>
        <p className="rounded-sm border border-warn/40 bg-warn/10 px-3 py-2 text-sm text-warn">{te(reason)}</p>
        <p className="text-center text-sm">
          <Link href="/login" className="text-primary hover:underline">
            {t("toLogin")}
          </Link>
        </p>
      </div>
    );
  }
  return <RegisterForm invite={invite} />;
}
