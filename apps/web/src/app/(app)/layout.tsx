import { redirect } from "next/navigation";
import { AppShell } from "@/components/shell/app-shell";
import { apiGet } from "@/lib/api-server";
import type { Me } from "@/lib/api-types";

export default async function AppLayout({ children }: { children: React.ReactNode }) {
  const me = await apiGet<Me>("/api/me");
  if (!me.ok) {
    if (me.status === 401) redirect("/login");
    throw new Error(`api unavailable (${me.code})`);
  }
  return <AppShell name={me.data.profile.display_name} isAdmin={me.data.is_admin}>{children}</AppShell>;
}
