import { CircleDashed, PlugZap } from "lucide-react";
import { useTranslations } from "next-intl";
import type { ReactNode } from "react";
import { Badge } from "./panel";

/** A part of VEKTOR that is on the roadmap but not built yet — shown honestly, never faked. */
export function Planned({ phase, children }: { phase: number; children?: ReactNode }) {
  const t = useTranslations("common");
  return (
    <div className="flex flex-col items-start gap-3 rounded-sm border border-dashed border-line-strong p-4">
      <div className="flex items-center gap-2">
        <CircleDashed className="size-4 text-text-2" aria-hidden />
        <Badge>{t("planned")}</Badge>
        <span className="text-[12px] text-text-2">{t("phase", { n: phase })}</span>
      </div>
      {children && <div className="text-sm text-text-2">{children}</div>}
    </div>
  );
}

/** An external service that the server has not been configured for. */
export function NotConfigured({ children }: { children?: ReactNode }) {
  const t = useTranslations("common");
  return (
    <div className="flex flex-col items-start gap-3">
      <div className="flex items-center gap-2">
        <PlugZap className="size-4 text-warn" aria-hidden />
        <Badge tone="warn">{t("notConfigured")}</Badge>
      </div>
      {children}
    </div>
  );
}
