"use client";

import { useRouter } from "next/navigation";
import { useFormatter, useTranslations } from "next-intl";
import { useEffect, useState, useTransition } from "react";

/** Re-renders the server page every `seconds` while the tab is visible; shows when it last updated. */
export function LiveRefresh({ seconds = 15 }: { seconds?: number }) {
  const t = useTranslations("overview");
  const f = useFormatter();
  const router = useRouter();
  const [, startTransition] = useTransition();
  const [updated, setUpdated] = useState<Date | null>(null);

  useEffect(() => {
    const refresh = () =>
      startTransition(() => {
        router.refresh();
        setUpdated(new Date());
      });
    const timer = setInterval(() => {
      if (document.visibilityState === "visible") refresh();
    }, seconds * 1000);
    // back from another app or tab: fresh numbers at once, not after the next interval
    const onShow = () => document.visibilityState === "visible" && refresh();
    document.addEventListener("visibilitychange", onShow);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onShow);
    };
  }, [router, seconds]);

  return (
    <span className="inline-flex items-center gap-2 text-[12px] text-text-2" aria-live="polite">
      <span className="relative flex size-2">
        <span className="absolute inline-flex size-full animate-ping rounded-full bg-teal opacity-60" />
        <span className="relative inline-flex size-2 rounded-full bg-teal" />
      </span>
      {t("live")}
      {updated && ` · ${f.dateTime(updated, { hour: "2-digit", minute: "2-digit", second: "2-digit" })}`}
    </span>
  );
}
