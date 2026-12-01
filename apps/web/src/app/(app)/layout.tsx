import { redirect } from "next/navigation";
import { AppShell } from "@/components/shell/app-shell";
import { apiGet } from "@/lib/api-server";
import type { Me } from "@/lib/api-types";
import type { BotState } from "@/lib/trade-types";

export default async function AppLayout({ children }: { children: React.ReactNode }) {
  const [me, bot] = await Promise.all([apiGet<Me>("/api/me"), apiGet<BotState>("/api/bot")]);
  if (!me.ok) {
    if (me.status === 401) redirect("/login");
    throw new Error(`api unavailable (${me.code})`);
  }
  return (
    <AppShell
      name={me.data.profile.display_name}
      isAdmin={me.data.is_admin}
      mode={bot.ok ? bot.data.mode : undefined}
      status={bot.ok ? bot.data.status : undefined}
    >
      {children}
    </AppShell>
  );
}
