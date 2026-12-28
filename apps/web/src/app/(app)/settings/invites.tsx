"use client";

import { Check, Copy, Link2, X } from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";
import { useState, useTransition } from "react";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/field";
import { Badge } from "@/components/ui/panel";
import { ApiError, api } from "@/lib/api-client";

type Row = { id: string; created_at: string; expires_at: string; state: "open" | "used" | "revoked" | "expired"; used_at: string | null; uses: number; max_uses: number };
export type InviteList = { mode: "open" | "invite" | "closed"; rows: Row[] };

const MAX_PLACES = 1000;
const TONE = { open: "teal", used: "neutral", revoked: "warn", expired: "neutral" } as const;

export function Invites({ initial }: { initial: InviteList }) {
  const t = useTranslations("invites");
  const te = useTranslations("errors");
  const f = useFormatter();
  const [data, setData] = useState(initial);
  const [link, setLink] = useState<{ url: string; places: number } | null>(null);
  const [places, setPlaces] = useState("100");
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();
  const date = (iso: string) => f.dateTime(new Date(iso), { dateStyle: "short", timeStyle: "short" });

  const reload = async () => setData(await api<InviteList>("/admin/invites"));
  const create = () =>
    startTransition(async () => {
      setError(null);
      setCopied(false);
      try {
        const r = await api<Row & { url: string }>("/admin/invites", {
          method: "POST",
          body: { max_uses: Number(places) },
        });
        setLink({ url: r.url, places: r.max_uses });
        await reload();
      } catch (e) {
        setError(e instanceof ApiError ? e.code : te("unknown"));
      }
    });
  const revoke = (id: string) =>
    startTransition(async () => {
      await api(`/admin/invites/${id}`, { method: "DELETE" });
      await reload();
    });
  const copy = async () => {
    if (!link) return;
    try {
      await navigator.clipboard.writeText(link.url);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };

  return (
    <div className="space-y-3 text-sm">
      <Badge tone={data.mode === "open" ? "warn" : "teal"}>{t(`mode.${data.mode}`)}</Badge>
      <form
        className="flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          create();
        }}
      >
        <div className="w-40">
          <Field label={t("places")} htmlFor="invite_places">
            <Input
              id="invite_places"
              type="number"
              inputMode="numeric"
              min={1}
              max={MAX_PLACES}
              step={1}
              required
              value={places}
              onChange={(e) => setPlaces(e.target.value)}
            />
          </Field>
        </div>
        <Button type="submit" variant="secondary" busy={pending}>
          <Link2 className="size-4" />
          {t("create")}
        </Button>
      </form>
      {link && (
        <div className="space-y-2 rounded-sm border border-primary/30 bg-primary/5 p-3">
          <div className="flex items-center gap-2">
            <code className="min-w-0 flex-1 truncate font-mono text-[12px]">{link.url}</code>
            <Button variant="ghost" onClick={copy}>
              {copied ? <Check className="size-4" /> : <Copy className="size-4" />}
              {copied ? t("copied") : t("copy")}
            </Button>
          </div>
          <p className="text-[12px] text-text-2">{t("once", { n: link.places, days: link.places === 1 ? 7 : 30 })}</p>
        </div>
      )}
      {error && <p className="text-danger">{error}</p>}
      {data.rows.length === 0 ? (
        <p className="text-text-2">{t("none")}</p>
      ) : (
        <ul className="divide-y divide-line/60">
          {data.rows.map((r) => (
            <li key={r.id} className="flex flex-wrap items-center gap-3 py-2">
              <span className="font-mono text-[12px] text-text-2">{date(r.created_at)}</span>
              <Badge tone={TONE[r.state]}>
                {t(`state.${r.state}`, { date: date(r.state === "used" && r.used_at ? r.used_at : r.expires_at) })}
              </Badge>
              <span className="font-mono text-[12px]">{t("used", { uses: r.uses, max: r.max_uses })}</span>
              {r.state === "open" && (
                <Button variant="ghost" className="ml-auto" onClick={() => revoke(r.id)} disabled={pending}>
                  <X className="size-4" />
                  {t("revoke")}
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
