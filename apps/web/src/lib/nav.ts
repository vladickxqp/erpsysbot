export const SECTIONS = ["market", "signals", "bot", "backtest", "trades"] as const;
export type Section = (typeof SECTIONS)[number];

/** Roadmap stage in which each section becomes real (see ROADMAP.md). */
export const SECTION_PHASE: Record<Section, number> = {
  market: 6,
  signals: 6,
  bot: 7,
  backtest: 9,
  trades: 10,
};

export function isSection(value: string): value is Section {
  return (SECTIONS as readonly string[]).includes(value);
}

export function isActive(pathname: string, href: string): boolean {
  if (href === "/") return pathname === "/";
  return pathname === href || pathname.startsWith(`${href}/`);
}
