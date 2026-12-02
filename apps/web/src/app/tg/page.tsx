"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";
import { useEffect, useState, useSyncExternalStore } from "react";
import { Logo } from "@/components/ui/logo";
import { ApiError, api } from "@/lib/api-client";

/** Launch data that Telegram puts into the address of a Mini App (#tgWebAppData=...). */
function launchData(): string | null {
  const hash = new URLSearchParams(window.location.hash.slice(1));
  return hash.get("tgWebAppData");
}

const never = () => () => {};

/** Entry point of the Telegram Mini App: signs in with the linked Telegram account, then opens the overview. */
export default function TelegramApp() {
  const t = useTranslations("tgApp");
  // "" on the server (not known yet), null in a browser opened outside Telegram
  const data = useSyncExternalStore(never, launchData, () => "");
  const [failed, setFailed] = useState<string | null>(null);
  const problem = data === null ? "notInTelegram" : failed;

  useEffect(() => {
    if (!data) return;
    api<{ ok: boolean }>("/telegram/webapp-login", { body: { init_data: data } })
      .then(() => {
        // an inner page may be asked for (?next=/work); only paths of this site are followed
        const next = new URLSearchParams(window.location.search).get("next") ?? "/";
        window.location.replace(next.startsWith("/") && !next.startsWith("//") ? next : "/");
      })
      .catch((e) => setFailed(e instanceof ApiError ? e.code : "unknown"));
  }, [data]);

  const key = problem && t.has(`errors.${problem}`) ? `errors.${problem}` : "errors.unknown";
  return (
    <main className="lab-grid flex min-h-dvh flex-col items-center justify-center gap-5 px-4 text-center">
      <Logo />
      {problem ? (
        <>
          <p className="max-w-xs text-sm text-text-2">{t(key)}</p>
          <Link href="/login" className="text-sm text-primary hover:underline">
            {t("login")}
          </Link>
        </>
      ) : (
        <p className="text-sm text-text-2">{t("signingIn")}</p>
      )}
    </main>
  );
}
