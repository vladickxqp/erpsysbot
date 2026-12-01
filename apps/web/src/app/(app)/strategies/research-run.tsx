"use client";

import { RefreshCw } from "lucide-react";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useState, useTransition } from "react";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api-client";

/** Starts a full research run (admin). It only measures; the bot's settings stay as they are. */
export function ResearchRun({ running }: { running: boolean }) {
  const t = useTranslations("research");
  const router = useRouter();
  const [pending, startTransition] = useTransition();
  const [started, setStarted] = useState(false);
  const run = () =>
    startTransition(async () => {
      try {
        await api("/research/run", { method: "POST" });
        setStarted(true);
        router.refresh();
      } catch {
        setStarted(false);
      }
    });
  return (
    <Button variant="secondary" onClick={run} disabled={pending || running || started}>
      <RefreshCw className="size-4" />
      {running || started ? t("running") : t("run")}
    </Button>
  );
}
