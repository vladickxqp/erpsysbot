import Link from "next/link";
import { getTranslations } from "next-intl/server";
import { buttonClass } from "@/components/ui/button";
import { Logo } from "@/components/ui/logo";

export default async function NotFound() {
  const t = await getTranslations("nav");
  return (
    <main className="lab-grid flex min-h-dvh flex-col items-center justify-center gap-6 px-4 text-center">
      <Logo />
      <p className="font-mono text-5xl text-primary">404</p>
      <Link href="/" className={buttonClass("secondary")}>
        {t("home")}
      </Link>
    </main>
  );
}
