import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { getTranslations } from "next-intl/server";
import { apiGet } from "@/lib/api-server";
import { type AuditRow, AuditLog } from "./audit-log";
import { type AdminUser, UserList } from "./user-list";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("users"))("title") };
}

export default async function UsersPage() {
  const [r, log] = await Promise.all([apiGet<AdminUser[]>("/api/admin/users"), apiGet<AuditRow[]>("/api/admin/audit")]);
  if (!r.ok) redirect("/");
  const t = await getTranslations("users");
  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-5">
      <h1 className="text-[26px] font-semibold tracking-[-0.02em] sm:text-[30px]">{t("title")}</h1>
      <UserList initial={r.data} />
      {log.ok && <AuditLog rows={log.data} />}
    </div>
  );
}
