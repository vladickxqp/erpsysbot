"use client";

import { RotateCw } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useSyncExternalStore } from "react";
import { Button } from "@/components/ui/button";
import { Logo } from "@/components/ui/logo";
import { canRetry, nextRetry } from "@/lib/retry";

const never = () => () => {};

export default function ErrorPage() {
  const t = useTranslations("errors");
  const auto = useSyncExternalStore(never, canRetry, () => false);

  useEffect(() => {
    const wait = nextRetry();
    if (wait === null) return;
    const timer = window.setTimeout(() => window.location.reload(), wait);
    return () => window.clearTimeout(timer);
  }, []);

  return (
    <main className="lab-grid flex min-h-dvh flex-col items-center justify-center gap-5 px-4 text-center">
      <Logo />
      <p className="text-lg font-semibold">{t(auto ? "reconnecting" : "unavailable")}</p>
      <Button variant="secondary" onClick={() => window.location.reload()}>
        <RotateCw className={`size-4 ${auto ? "animate-spin" : ""}`} />
        {t("reload")}
      </Button>
    </main>
  );
}
