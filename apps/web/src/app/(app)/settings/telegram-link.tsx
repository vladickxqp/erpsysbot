"use client";

import { Send } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState, useTransition } from "react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/panel";
import { NotConfigured } from "@/components/ui/states";
import { ApiError, api } from "@/lib/api-client";

export type TelegramStatus = { configured: boolean; linked: boolean; username: string | null };

export function TelegramLink({ initial }: { initial: TelegramStatus }) {
  const t = useTranslations("telegram");
  const [state, setState] = useState(initial);
  const [code, setCode] = useState<{ code: string; bot_username: string | null } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();

  if (!state.configured) {
    return (
      <NotConfigured>
        <code className="block rounded-sm border border-line bg-panel px-2 py-1.5 font-mono text-[12px]">TELEGRAM_BOT_TOKEN → .env</code>
      </NotConfigured>
    );
  }
  return (
    <div className="space-y-3 text-sm">
      <div className="flex items-center gap-2">
        <Badge tone={state.linked ? "teal" : "neutral"}>{state.linked ? t("linked") : t("notLinked")}</Badge>
        {state.username && <span className="text-text-2">@{state.username}</span>}
      </div>
      {code && (
        <div className="rounded-sm border border-primary/30 bg-primary/5 p-3">
          <p>
            {t("sendCode")} <span className="font-mono text-primary">/start {code.code}</span>
          </p>
          {code.bot_username && (
            <a href={`https://t.me/${code.bot_username}`} target="_blank" rel="noreferrer" className="mt-1 inline-block text-primary hover:underline">
              t.me/{code.bot_username}
            </a>
          )}
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        <Button
          variant="secondary"
          busy={pending}
          onClick={() =>
            startTransition(async () => {
              setError(null);
              try {
                setCode(await api("/telegram/link-code", { method: "POST" }));
              } catch (e) {
                setError(e instanceof ApiError ? e.code : "unknown");
              }
            })
          }
        >
          <Send className="size-4" />
          {t("getCode")}
        </Button>
        {state.linked && (
          <Button
            variant="ghost"
            onClick={() =>
              startTransition(async () => {
                await api("/telegram", { method: "DELETE" });
                setState({ ...state, linked: false, username: null });
              })
            }
          >
            {t("unlink")}
          </Button>
        )}
      </div>
      {error && <p className="text-danger">{error}</p>}
    </div>
  );
}
