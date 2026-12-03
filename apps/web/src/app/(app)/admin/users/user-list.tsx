"use client";

import { Ban, KeyRound, LogOut, ShieldCheck, Trash2 } from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";
import { useState, useTransition } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/field";
import { ApiError, api } from "@/lib/api-client";

export type AdminUser = {
  id: string;
  email: string;
  name: string | null;
  status: "active" | "disabled";
  created_at: string | null;
  last_login_at: string | null;
  sessions: number;
  bot: { mode: string; status: string; market: string } | null;
  open_positions: number;
  you: boolean;
};

/** Every account with what the admin may do to it; the admin's own row offers no actions. */
export function UserList({ initial }: { initial: AdminUser[] }) {
  const t = useTranslations("users");
  const f = useFormatter();
  const [rows, setRows] = useState(initial);
  const [pending, startTransition] = useTransition();
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [pwFor, setPwFor] = useState<string | null>(null);
  const [pw, setPw] = useState("");
  const when = (iso: string | null) => (iso ? f.dateTime(new Date(iso), { dateStyle: "short", timeStyle: "short" }) : "—");

  const reload = async () => setRows(await api<AdminUser[]>("/admin/users"));
  const run = (action: () => Promise<unknown>, done: string) =>
    startTransition(async () => {
      setMessage(null);
      try {
        await action();
        await reload();
        setMessage({ ok: true, text: done });
      } catch (e) {
        const code = e instanceof ApiError ? e.code : "unknown";
        setMessage({ ok: false, text: t.has(`errors.${code}`) ? t(`errors.${code}`) : code });
      }
    });

  return (
    <div className="flex flex-col gap-4">
      {message && <p className={`text-[14px] ${message.ok ? "text-teal" : "text-danger"}`}>{message.text}</p>}
      <ul className="flex flex-col divide-y divide-line/60 rounded-2xl border border-line bg-surface">
        {rows.map((u) => (
          <li key={u.id} className="flex flex-col gap-3 p-4 sm:p-5">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="flex min-w-0 flex-col gap-0.5">
                <span className="text-[16px] font-semibold">
                  {u.name ?? "—"}
                  {u.you && <span className="ml-2 text-[12px] font-normal text-text-2">{t("you")}</span>}
                </span>
                <span className="truncate font-mono text-[13px] text-text-2">{u.email}</span>
              </div>
              <span
                className={`rounded-full px-2.5 py-0.5 text-[12px] font-semibold ${u.status === "active" ? "bg-teal/12 text-teal" : "bg-danger/12 text-danger"}`}
              >
                {t(`status.${u.status}`)}
              </span>
            </div>
            <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-[13px] sm:grid-cols-4">
              <div>
                <dt className="text-text-2">{t("created")}</dt>
                <dd>{when(u.created_at)}</dd>
              </div>
              <div>
                <dt className="text-text-2">{t("lastLogin")}</dt>
                <dd>{when(u.last_login_at)}</dd>
              </div>
              <div>
                <dt className="text-text-2">{t("bot")}</dt>
                <dd>{u.bot ? `${u.bot.mode.toUpperCase()} · ${u.bot.status}` : "—"}</dd>
              </div>
              <div>
                <dt className="text-text-2">{t("positions")}</dt>
                <dd>
                  {u.open_positions} · {t("sessions", { n: u.sessions })}
                </dd>
              </div>
            </dl>
            {!u.you && (
              <div className="flex flex-wrap gap-2">
                {u.status === "active" ? (
                  <Button
                    variant="secondary"
                    disabled={pending}
                    onClick={() => {
                      if (window.confirm(t("confirmBlock", { name: u.name ?? u.email })))
                        run(() => api(`/admin/users/${u.id}/block`, { method: "POST" }), t("blocked"));
                    }}
                  >
                    <Ban className="size-4" />
                    {t("block")}
                  </Button>
                ) : (
                  <Button
                    variant="secondary"
                    disabled={pending}
                    onClick={() => run(() => api(`/admin/users/${u.id}/unblock`, { method: "POST" }), t("unblocked"))}
                  >
                    <ShieldCheck className="size-4" />
                    {t("unblock")}
                  </Button>
                )}
                <Button variant="secondary" disabled={pending} onClick={() => setPwFor(pwFor === u.id ? null : u.id)}>
                  <KeyRound className="size-4" />
                  {t("password")}
                </Button>
                <Button
                  variant="secondary"
                  disabled={pending || u.sessions === 0}
                  onClick={() => run(() => api(`/admin/users/${u.id}/logout`, { method: "POST" }), t("loggedOut"))}
                >
                  <LogOut className="size-4" />
                  {t("logout")}
                </Button>
                <Button
                  variant="danger"
                  disabled={pending}
                  onClick={() => {
                    if (window.confirm(t("confirmDelete", { name: u.name ?? u.email })))
                      run(() => api(`/admin/users/${u.id}`, { method: "DELETE" }), t("deleted"));
                  }}
                >
                  <Trash2 className="size-4" />
                  {t("delete")}
                </Button>
              </div>
            )}
            {pwFor === u.id && (
              <form
                className="flex flex-wrap items-center gap-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  run(
                    () => api(`/admin/users/${u.id}/password`, { method: "POST", body: { password: pw } }),
                    t("passwordSet"),
                  );
                  setPw("");
                  setPwFor(null);
                }}
              >
                <Input
                  type="password"
                  autoComplete="new-password"
                  minLength={10}
                  required
                  value={pw}
                  onChange={(e) => setPw(e.target.value)}
                  placeholder={t("newPassword")}
                  className="max-w-xs"
                />
                <Button type="submit" disabled={pending || pw.length < 10}>
                  {t("save")}
                </Button>
              </form>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}
