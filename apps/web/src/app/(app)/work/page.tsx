import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { getTranslations } from "next-intl/server";
import { apiGet } from "@/lib/api-server";
import type { Me } from "@/lib/api-types";
import { type WorkData, WorkDashboard } from "./work-dashboard";

export async function generateMetadata(): Promise<Metadata> {
  return { title: (await getTranslations("work"))("title") };
}

export default async function WorkPage() {
  const [me, initial] = await Promise.all([apiGet<Me>("/api/me"), apiGet<WorkData>("/api/admin/live")]);
  if (!me.ok || !me.data.is_admin || !initial.ok) redirect("/");
  return <WorkDashboard initial={initial.data} />;
}
