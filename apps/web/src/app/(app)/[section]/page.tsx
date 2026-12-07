import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getTranslations } from "next-intl/server";
import { Planned } from "@/components/ui/states";
import { isSection, SECTION_PHASE } from "@/lib/nav";

type Props = { params: Promise<{ section: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { section } = await params;
  if (!isSection(section)) return {};
  return { title: (await getTranslations("sections"))(`${section}.title`) };
}

export default async function SectionPage({ params }: Props) {
  const { section } = await params;
  if (!isSection(section)) notFound();
  const t = await getTranslations("sections");
  return (
    <div className="max-w-2xl space-y-5">
      <h1 className="text-[26px] font-semibold tracking-[-0.02em] sm:text-[30px]">{t(`${section}.title`)}</h1>
      <Planned phase={SECTION_PHASE[section]}>{t(`${section}.summary`)}</Planned>
    </div>
  );
}
