"use client";

import {
  Activity,
  Bot,
  CandlestickChart,
  FlaskConical,
  Gauge,
  Users,
  History,
  Layers,
  House,
  LogOut,
  Menu,
  MoreHorizontal,
  Radar,
  Settings,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { Logo } from "@/components/ui/logo";
import { NotificationBell } from "./notification-bell";
import { QuickSearch } from "./quick-search";
import { api } from "@/lib/api-client";
import { isActive } from "@/lib/nav";

const ITEMS = [
  { href: "/", key: "home", icon: House },
  { href: "/market", key: "market", icon: CandlestickChart },
  { href: "/signals", key: "signals", icon: Radar },
  { href: "/strategies", key: "strategies", icon: Layers },
  { href: "/bot", key: "bot", icon: Bot },
  { href: "/backtest", key: "backtest", icon: FlaskConical },
  { href: "/trades", key: "trades", icon: History },
] as const;

// the five places used most on a phone; everything else is behind "More"
const TABS = ["/", "/market", "/signals", "/bot", "/trades"] as const;

/** Phone and tablet: a tab bar at the bottom, within thumb reach, like a native app. */
function TabBar({ onMore }: { onMore: () => void }) {
  const t = useTranslations("nav");
  const pathname = usePathname();
  const items = ITEMS.filter((i) => (TABS as readonly string[]).includes(i.href));
  const inMore = !items.some((i) => isActive(pathname, i.href));
  return (
    <nav
      aria-label={t("menu")}
      className="fixed inset-x-0 bottom-0 z-30 border-t border-line bg-bg-2/95 pb-[env(safe-area-inset-bottom)] backdrop-blur lg:hidden"
    >
      <ul className="mx-auto grid max-w-xl grid-cols-6">
        {items.map(({ href, key, icon: Icon }) => {
          const active = isActive(pathname, href);
          return (
            <li key={href}>
              <Link
                href={href}
                aria-current={active ? "page" : undefined}
                className={`flex h-16 flex-col items-center justify-center gap-1 text-[10px] font-medium ${active ? "text-primary" : "text-text-2"}`}
              >
                <Icon className="size-5" aria-hidden />
                <span className="max-w-full truncate px-0.5">{t(key)}</span>
              </Link>
            </li>
          );
        })}
        <li>
          <button
            type="button"
            onClick={onMore}
            className={`flex h-16 w-full flex-col items-center justify-center gap-1 text-[10px] font-medium ${inMore ? "text-primary" : "text-text-2"}`}
          >
            <MoreHorizontal className="size-5" aria-hidden />
            <span>{t("more")}</span>
          </button>
        </li>
      </ul>
    </nav>
  );
}

function NavLinks({ onNavigate, isAdmin }: { onNavigate?: () => void; isAdmin?: boolean }) {
  const t = useTranslations("nav");
  const pathname = usePathname();
  return (
    <ul className="space-y-0.5">
      {[
        ...ITEMS,
        ...(isAdmin
          ? ([
              { href: "/work", key: "work", icon: Gauge },
              { href: "/admin/users", key: "users", icon: Users },
              { href: "/admin", key: "admin", icon: Activity },
            ] as const)
          : []),
      ].map(({ href, key, icon: Icon }) => {
        const active = isActive(pathname, href);
        return (
          <li key={href}>
            <Link
              href={href}
              onClick={onNavigate}
              aria-current={active ? "page" : undefined}
              className={`group flex h-11 items-center gap-3 rounded-[12px] px-3 text-sm transition-colors ${
                active ? "bg-primary/10 font-medium text-text" : "text-text-2 hover:bg-white/[0.04] hover:text-text"
              }`}
            >
              <Icon className={`size-[18px] ${active ? "text-primary" : "text-text-2 group-hover:text-text"}`} aria-hidden />
              {t(key)}
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

function Account({ name, onNavigate }: { name: string; onNavigate?: () => void }) {
  const t = useTranslations("nav");
  const router = useRouter();
  const pathname = usePathname();
  const logout = async () => {
    try {
      await api("/auth/logout", { method: "POST" });
    } finally {
      router.replace("/login");
      router.refresh();
    }
  };
  return (
    <div className="space-y-0.5 border-t border-line pt-3">
      <div className="truncate px-3 pb-2 text-[13px] text-text-2" title={name}>
        {name}
      </div>
      <Link
        href="/settings"
        onClick={onNavigate}
        aria-current={isActive(pathname, "/settings") ? "page" : undefined}
        className="flex h-10 items-center gap-3 rounded-sm px-3 text-sm text-text-2 hover:bg-panel hover:text-text aria-[current=page]:text-text"
      >
        <Settings className="size-[18px]" aria-hidden />
        {t("settings")}
      </Link>
      <button
        type="button"
        onClick={logout}
        className="flex h-10 w-full items-center gap-3 rounded-sm px-3 text-sm text-text-2 hover:bg-panel hover:text-text"
      >
        <LogOut className="size-[18px]" aria-hidden />
        {t("logout")}
      </button>
    </div>
  );
}

const STATUS_STYLE: Record<string, string> = {
  RUNNING: "bg-teal/10 text-teal",
  PAUSED: "bg-warn/10 text-warn",
  STOPPED: "bg-white/[0.05] text-text-2",
  STARTING: "bg-primary/10 text-primary",
  ERROR: "bg-danger/10 text-danger",
  RISK_LOCKED: "bg-danger/10 text-danger",
};

/** Which money the bot works with, and whether it works: visible on every page. */
function TopBar({ mode, status, isAdmin }: { mode?: string; status?: string; isAdmin?: boolean }) {
  const t = useTranslations("shell");
  const pages = [
    ...ITEMS,
    { href: "/settings", key: "settings" },
    ...(isAdmin
      ? [
          { href: "/work", key: "work" },
          { href: "/admin/users", key: "users" },
          { href: "/admin", key: "admin" },
        ]
      : []),
  ].map(({ href, key }) => ({ href, key }));
  return (
    <div className="mb-5 flex flex-wrap items-center justify-end gap-2 lg:mb-6">
      <span className="mr-auto">
        <QuickSearch pages={pages} />
      </span>
      <NotificationBell />
      {mode && status && (
        <>
      <Link
        href="/bot"
        className={`inline-flex h-8 items-center rounded-full border px-3.5 text-[11px] font-semibold tracking-[0.08em] ${
          mode === "demo" ? "border-primary/35 text-primary" : "border-line-strong text-text-2"
        }`}
      >
        {t(`mode.${mode}`)}
      </Link>
      <Link href="/bot" className={`inline-flex h-8 items-center gap-2 rounded-full px-3.5 text-[13px] font-medium ${STATUS_STYLE[status] ?? STATUS_STYLE.STOPPED}`}>
        <span className={`size-2 rounded-full bg-current ${status === "RUNNING" ? "shadow-[0_0_0_4px_rgb(74_222_155/0.18)]" : ""}`} />
        {t(`status.${status}`)}
      </Link>
        </>
      )}
    </div>
  );
}

export function AppShell({
  name,
  isAdmin = false,
  mode,
  status,
  children,
}: {
  name: string;
  isAdmin?: boolean;
  mode?: string;
  status?: string;
  children: React.ReactNode;
}) {
  const t = useTranslations("nav");
  const [open, setOpen] = useState(false);
  return (
    <div className="min-h-dvh lg:pl-64">
      <aside className="fixed inset-y-0 left-0 hidden w-64 flex-col border-r border-line bg-bg-2 px-4 py-7 lg:flex">
        <Link href="/" className="mb-8 px-3">
          <Logo />
        </Link>
        <nav aria-label={t("menu")} className="flex-1 overflow-y-auto">
          <NavLinks isAdmin={isAdmin} />
        </nav>
        <Account name={name} />
      </aside>

      <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-line bg-bg-2/95 px-4 backdrop-blur lg:hidden">
        <Link href="/">
          <Logo />
        </Link>
        <button
          type="button"
          onClick={() => setOpen(true)}
          className="rounded-sm p-2 text-text-2 hover:bg-panel hover:text-text"
          aria-label={t("menu")}
          aria-expanded={open}
        >
          <Menu className="size-5" />
        </button>
      </header>

      {open && (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true" aria-label={t("menu")}>
          <button type="button" className="absolute inset-0 bg-bg/70" aria-label={t("menu")} onClick={() => setOpen(false)} />
          <div className="absolute inset-y-0 right-0 flex w-72 max-w-[85vw] flex-col border-l border-line bg-bg-2 px-3 py-4">
            <div className="mb-4 flex items-center justify-between px-3">
              <Logo />
              <button type="button" onClick={() => setOpen(false)} className="rounded-sm p-2 text-text-2 hover:bg-panel">
                <X className="size-5" />
              </button>
            </div>
            <nav className="flex-1 overflow-y-auto">
              <NavLinks onNavigate={() => setOpen(false)} isAdmin={isAdmin} />
            </nav>
            <Account name={name} onNavigate={() => setOpen(false)} />
          </div>
        </div>
      )}

      <TabBar onMore={() => setOpen(true)} />

      <main className="mx-auto w-full max-w-6xl px-4 pt-5 pb-[calc(5.5rem+env(safe-area-inset-bottom))] sm:px-6 lg:px-10 lg:py-8">
        <TopBar mode={mode} status={status} isAdmin={isAdmin} />
        {children}
      </main>
    </div>
  );
}
