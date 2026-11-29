"use client";

import {
  Activity,
  Bot,
  CandlestickChart,
  FlaskConical,
  History,
  House,
  LogOut,
  Menu,
  Radar,
  Settings,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { Logo } from "@/components/ui/logo";
import { api } from "@/lib/api-client";
import { isActive } from "@/lib/nav";

const ITEMS = [
  { href: "/", key: "home", icon: House },
  { href: "/market", key: "market", icon: CandlestickChart },
  { href: "/signals", key: "signals", icon: Radar },
  { href: "/bot", key: "bot", icon: Bot },
  { href: "/backtest", key: "backtest", icon: FlaskConical },
  { href: "/trades", key: "trades", icon: History },
] as const;

function NavLinks({ onNavigate, isAdmin }: { onNavigate?: () => void; isAdmin?: boolean }) {
  const t = useTranslations("nav");
  const pathname = usePathname();
  return (
    <ul className="space-y-0.5">
      {[...ITEMS, ...(isAdmin ? ([{ href: "/admin", key: "admin", icon: Activity }] as const) : [])].map(({ href, key, icon: Icon }) => {
        const active = isActive(pathname, href);
        return (
          <li key={href}>
            <Link
              href={href}
              onClick={onNavigate}
              aria-current={active ? "page" : undefined}
              className={`group flex h-10 items-center gap-3 rounded-sm px-3 text-sm transition-colors ${
                active ? "bg-primary/10 text-text" : "text-text-2 hover:bg-panel hover:text-text"
              }`}
            >
              <Icon className={`size-[18px] ${active ? "text-primary" : "text-text-2 group-hover:text-text"}`} aria-hidden />
              {t(key)}
              {active && <span className="ml-auto size-1.5 rounded-full bg-primary shadow-[0_0_8px_#54C8FF]" />}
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

export function AppShell({ name, isAdmin = false, children }: { name: string; isAdmin?: boolean; children: React.ReactNode }) {
  const t = useTranslations("nav");
  const [open, setOpen] = useState(false);
  return (
    <div className="min-h-dvh lg:pl-64">
      <aside className="fixed inset-y-0 left-0 hidden w-64 flex-col border-r border-line bg-bg-2/95 px-3 py-4 lg:flex">
        <Link href="/" className="mb-6 px-3">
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

      <main className="mx-auto w-full max-w-6xl px-4 py-6 sm:px-6 lg:py-8">{children}</main>
    </div>
  );
}
