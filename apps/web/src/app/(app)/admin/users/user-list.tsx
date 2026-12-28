"use client";

import { Ban, KeyRound, LogOut, ShieldCheck, Trash2 } from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";
import { useState, useTransition } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/field";
import { matches, SearchBox } from "@/components/ui/search";
import { ApiError, api } from "@/lib/api-client";

type Origin = {
  ip: string | null;
  country: string | null;
  user_agent: string | null;
  created_at?: string | null;
  last_seen_at?: string;
};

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
  signup?: Origin;
  last_session?: Origin | null;
  active_sessions?: Origin[];
};

/** Regional-indicator letters make the flag of a two-letter country code. */
const flag = (code: string | null) =>
  code && /^[A-Z]{2}$/.test(code)
    ? String.fromCodePoint(...[...code].map((c) => 0x1f1e6 + c.charCodeAt(0) - 65))
    : "";

/** A short name for the device from the browser's user-agent text, e.g. "iPhone · Safari". */
function device(ua: string | null): string {
  if (!ua) return "—";
  const os = /iPhone/.test(ua)
    ? "iPhone"
    : /iPad/.test(ua)
      ? "iPad"
      : /Android/.test(ua)
        ? "Android"
        : /Windows/.test(ua)
          ? "Windows"
          : /Mac OS X|Macintosh/.test(ua)
            ? "Mac"
            : /Linux/.test(ua)
              ? "Linux"
              : "";
  const browser = /Telegram/i.test(ua)
    ? "Telegram"
    : /Edg\//.test(ua)
      ? "Edge"
      : /OPR\//.test(ua)
        ? "Opera"
        : /Firefox\//.test(ua)
          ? "Firefox"
          : /Chrome\//.test(ua)
            ? "Chrome"
            : /Safari\//.test(ua)
              ? "Safari"
              : "";
  return [os, browser].filter(Boolean).join(" · ") || ua.slice(0, 40);
}

function Place({ o }: { o: Origin | null | undefined }) {
  if (!o) return <span>—</span>;
  return (
    <span className="flex flex-wrap gap-x-2" title={o.user_agent ?? undefined}>
      <span>
        {flag(o.country)} {o.country ?? "—"}
      </span>
      <span className="font-mono">{o.ip ?? "—"}</span>
      <span className="text-text-2">{device(o.user_agent)}</span>
    </span>
  );
}

/** Every account with what the admin may do to it; the admin's own row offers no actions. */
export function UserList({ initial }: { initial: AdminUser[] }) {
  const t = useTranslations("users");
  const f = useFormatter();
  const [rows, setRows] = useState(initial);
  const [pending, startTransition] = useTransition();
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [pwFor, setPwFor] = useState<string | null>(null);
  const [pw, setPw] = useState("");
  const [q, setQ] = useState("");
  const [country, setCountry] = useState<string | null>(null);
  const [only, setOnly] = useState<"all" | "active" | "disabled">("all");
  const shown = rows.filter(
    (u) =>
      (only === "all" || u.status === only) &&
      (country === null || u.signup?.country === country) &&
      matches(
        q,
        u.name,
        u.email,
        u.signup?.ip,
        u.signup?.country,
        u.last_session?.ip,
        u.last_session?.country,
        ...(u.active_sessions ?? []).flatMap((s) => [s.ip, s.country]),
      ),
  );
  const countries = Object.entries(
    rows.reduce<Record<string, number>>((n, u) => {
      const c = u.signup?.country;
      return c ? { ...n, [c]: (n[c] ?? 0) + 1 } : n;
    }, {}),
  ).sort((a, b) => b[1] - a[1]);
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
      <div className="flex flex-wrap items-center gap-2">
        <SearchBox value={q} onChange={setQ} placeholder={t("search")} className="min-w-0 flex-1 basis-60" />
        <div className="flex rounded-[12px] border border-line bg-bg-2 p-1" role="group">
          {(["all", "active", "disabled"] as const).map((x) => (
            <button
              key={x}
              type="button"
              aria-pressed={only === x}
              onClick={() => setOnly(x)}
              className={`h-9 rounded-[9px] px-3 text-[13px] ${only === x ? "bg-primary/15 font-medium text-primary" : "text-text-2 hover:text-text"}`}
            >
              {x === "all" ? t("everyone") : t(`status.${x}`)}
              <span className="ml-1.5 font-mono text-[11px] opacity-70">
                {x === "all" ? rows.length : rows.filter((u) => u.status === x).length}
              </span>
            </button>
          ))}
        </div>
      </div>
      {countries.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 text-[13px]">
          <span className="text-text-2">{t("countries")}</span>
          {countries.map(([code, n]) => (
            <button
              key={code}
              type="button"
              aria-pressed={country === code}
              onClick={() => setCountry(country === code ? null : code)}
              className={`h-9 rounded-[9px] border px-3 ${country === code ? "border-primary/40 bg-primary/15 text-primary" : "border-line text-text-2 hover:text-text"}`}
            >
              {flag(code)} {code} <span className="font-mono text-[11px] opacity-70">{n}</span>
            </button>
          ))}
        </div>
      )}
      {message && <p className={`text-[14px] ${message.ok ? "text-teal" : "text-danger"}`}>{message.text}</p>}
      {shown.length === 0 && <p className="py-8 text-center text-sm text-text-2">{t("nothing")}</p>}
      <ul className="flex flex-col divide-y divide-line/60 rounded-2xl border border-line bg-surface empty:hidden">
        {shown.map((u) => (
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
            <dl className="grid gap-x-4 gap-y-1 text-[13px] sm:grid-cols-2">
              <div>
                <dt className="text-text-2">{t("signupFrom")}</dt>
                <dd>
                  <Place o={u.signup} />
                </dd>
              </div>
              <div>
                <dt className="text-text-2">{t("lastFrom")}</dt>
                <dd>
                  <Place o={u.last_session} />
                </dd>
              </div>
            </dl>
            {(u.active_sessions?.length ?? 0) > 0 && (
              <details className="text-[13px]">
                <summary className="cursor-pointer text-text-2">{t("activeSessions", { n: u.sessions })}</summary>
                <ul className="mt-2 flex flex-col gap-1.5">
                  {u.active_sessions!.map((s, i) => (
                    <li key={i} className="flex flex-wrap justify-between gap-x-3 rounded-lg bg-white/[0.03] px-3 py-2">
                      <Place o={s} />
                      <span className="text-text-2">{when(s.last_seen_at ?? null)}</span>
                    </li>
                  ))}
                </ul>
              </details>
            )}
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
