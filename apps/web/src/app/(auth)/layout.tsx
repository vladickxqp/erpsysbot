import { redirect } from "next/navigation";
import { getTranslations } from "next-intl/server";
import { Logo } from "@/components/ui/logo";
import { apiGet } from "@/lib/api-server";
import type { Me } from "@/lib/api-types";

export default async function AuthLayout({ children }: { children: React.ReactNode }) {
  const me = await apiGet<Me>("/api/me");
  if (me.ok) redirect("/");
  const t = await getTranslations("auth");
  return (
    <main className="lab-grid flex min-h-dvh items-center justify-center px-4 py-10">
      <div className="w-full max-w-[400px]">
        <div className="mb-8 flex flex-col items-center gap-3 text-center">
          <Logo />
          <p className="text-sm text-text-2">{t("tagline")}</p>
        </div>
        <div className="rounded-lg border border-line bg-surface/95 p-6 shadow-[0_30px_80px_-40px_rgb(84_200_255/0.35)]">
          {children}
        </div>
      </div>
    </main>
  );
}
