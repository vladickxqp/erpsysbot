"use client";

import { OctagonX } from "lucide-react";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useState, useTransition } from "react";
import { api } from "@/lib/api-client";

/** Two-step emergency stop: the first click arms it, the second closes everything and stops the bot. */
export function EmergencyButton({ disabled }: { disabled?: boolean }) {
  const t = useTranslations("overview");
  const router = useRouter();
  const [armed, setArmed] = useState(false);
  const [pending, startTransition] = useTransition();
  const fire = () =>
    startTransition(async () => {
      try {
        await api("/bot/emergency_stop", { method: "POST" });
      } finally {
        setArmed(false);
        router.refresh();
      }
    });
  return (
    <div className="flex flex-col gap-2">
      <button
        type="button"
        disabled={disabled || pending}
        onClick={armed ? fire : () => setArmed(true)}
        className={`inline-flex h-11 w-full items-center justify-center gap-2 rounded-[12px] border text-[14px] font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-40 ${
          armed ? "border-danger bg-danger text-bg hover:bg-[#fa8a8a]" : "border-danger/35 text-danger hover:bg-danger/10"
        }`}
      >
        <OctagonX className="size-4" aria-hidden />
        {armed ? t("emergencyConfirm") : t("emergency")}
      </button>
      {armed && (
        <button type="button" onClick={() => setArmed(false)} className="text-[12px] text-text-2 hover:text-text">
          {t("cancel")}
        </button>
      )}
    </div>
  );
}
