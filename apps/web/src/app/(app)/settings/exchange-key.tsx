"use client";

import { KeyRound, RefreshCw, Trash2 } from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";
import { useState, useTransition } from "react";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/field";
import { Badge } from "@/components/ui/panel";
import { NotConfigured } from "@/components/ui/states";
import { ApiError, api } from "@/lib/api-client";

export type ExchangeEnv = "demo" | "live";

export type ExchangeStatus = {
  configured: boolean;
  connected: boolean;
  environment?: ExchangeEnv;
  exchange?: string;
  key_hint?: string;
  permissions?: { list: string[]; known?: boolean; withdraw: boolean; read_only: boolean; ip_bound: boolean; expires_at: string | null };
  balance?: Record<string, string>;
  verified_at?: string | null;
  error?: string | null;
};

export function ExchangeKey({ initial, environment }: { initial: ExchangeStatus; environment: ExchangeEnv }) {
  const t = useTranslations("exchangeKey");
  const te = useTranslations("errors");
  const f = useFormatter();
  const [state, setState] = useState(initial);
  const base = `/exchange/credentials/${environment}`;
  const [key, setKey] = useState("");
  const [secret, setSecret] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();

  const message = (e: unknown) => {
    const code = e instanceof ApiError ? e.code : "unknown";
    return t.has(`errors.${code}`) ? t(`errors.${code}`) : te.has(code) ? te(code) : te("unknown");
  };
  const run = (body: () => Promise<void>) =>
    startTransition(async () => {
      setError(null);
      try {
        await body();
      } catch (e) {
        setError(message(e));
      }
    });

  if (!state.configured) {
    return (
      <NotConfigured>
        <code className="block rounded-sm border border-line bg-panel px-2 py-1.5 font-mono text-[12px]">CREDENTIALS_KEY → .env</code>
      </NotConfigured>
    );
  }

  const save = () =>
    run(async () => {
      setState(await api<ExchangeStatus>(base, { method: "PUT", body: { api_key: key.trim(), api_secret: secret.trim() } }));
      setKey("");
      setSecret("");
    });

  return (
    <div className="space-y-4 text-sm">
      {state.connected && state.permissions ? (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={state.error ? "danger" : "teal"}>{state.error ? t("problem") : t("connected")}</Badge>
            <span className="font-mono">
              {state.exchange} {state.key_hint}
            </span>
            {state.verified_at && (
              <span className="text-text-2">{t("checked", { time: f.dateTime(new Date(state.verified_at), { dateStyle: "short", timeStyle: "short" }) })}</span>
            )}
          </div>
          {state.error && <p className="text-danger">{t.has(`errors.${state.error}`) ? t(`errors.${state.error}`) : state.error}</p>}
          <div className="flex flex-wrap gap-2">
            {environment === "demo" && <Badge tone="violet">{t("demoBadge")}</Badge>}
            {state.permissions.known === false ? (
              <Badge tone="neutral">{t("permsUnknown")}</Badge>
            ) : (
              <>
                <Badge tone="teal">{t("noWithdraw")}</Badge>
                <Badge tone={state.permissions.read_only ? "neutral" : "primary"}>{state.permissions.read_only ? t("readOnly") : t("canTrade")}</Badge>
                <Badge tone={state.permissions.ip_bound ? "teal" : "warn"}>{state.permissions.ip_bound ? t("ipBound") : t("ipOpen")}</Badge>
              </>
            )}
          </div>
          {state.permissions.expires_at && (
            <p className="text-text-2">{t("expires", { time: f.dateTime(new Date(state.permissions.expires_at), { dateStyle: "medium" }) })}</p>
          )}
          <div>
            <p className="mb-1 text-[12px] uppercase tracking-[0.08em] text-text-2">{t("balance")}</p>
            {state.balance && Object.keys(state.balance).length ? (
              <ul className="font-mono tabular">
                {Object.entries(state.balance).map(([asset, amount]) => (
                  <li key={asset}>
                    {f.number(Number(amount), { maximumSignificantDigits: 8 })} {asset}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-text-2">{t("empty")}</p>
            )}
          </div>
          <p className={environment === "demo" ? "text-text-2" : "text-warn"}>{environment === "demo" ? t("demoNote") : t("liveClosed")}</p>
          <div className="flex flex-wrap gap-2">
            <Button
              size="sm"
              variant="secondary"
              busy={pending}
              onClick={() => run(async () => setState(await api<ExchangeStatus>(`${base}/refresh`, { method: "POST" })))}
            >
              <RefreshCw className="size-4" />
              {t("refresh")}
            </Button>
            <Button
              size="sm"
              variant="secondary"
              disabled={pending}
              onClick={() =>
                run(async () => {
                  await api(base, { method: "DELETE" });
                  setState({ configured: true, connected: false, environment });
                })
              }
            >
              <Trash2 className="size-4" />
              {t("remove")}
            </Button>
          </div>
        </div>
      ) : (
        <div className="space-y-3">
          <ul className="list-disc space-y-1 pl-5 text-text-2">
            <li>{environment === "demo" ? t("ruleDemo") : t("ruleTrade")}</li>
            <li>{t("ruleWithdraw")}</li>
            <li>{t("ruleStored")}</li>
          </ul>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label={t("apiKey")} htmlFor={`ex-key-${environment}`}>
              <Input id={`ex-key-${environment}`} autoComplete="off" spellCheck={false} value={key} onChange={(e) => setKey(e.target.value)} />
            </Field>
            <Field label={t("apiSecret")} htmlFor={`ex-secret-${environment}`}>
              <Input id={`ex-secret-${environment}`} type="password" autoComplete="new-password" spellCheck={false} value={secret} onChange={(e) => setSecret(e.target.value)} />
            </Field>
          </div>
          <Button onClick={save} busy={pending} disabled={key.trim().length < 10 || secret.trim().length < 10}>
            <KeyRound className="size-4" />
            {t("connect")}
          </Button>
        </div>
      )}
      {error && (
        <p className="text-danger" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
