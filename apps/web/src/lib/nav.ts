export const SECTIONS = ["learn", "exams", "explore", "knowledge", "lab", "goals", "analytics"] as const;
export type Section = (typeof SECTIONS)[number];

/** Roadmap phase in which each section becomes real (see ROADMAP.md). */
export const SECTION_PHASE: Record<Section, number> = {
  learn: 2,
  exams: 5,
  explore: 7,
  knowledge: 6,
  lab: 3,
  goals: 7,
  analytics: 4,
};

export function isSection(value: string): value is Section {
  return (SECTIONS as readonly string[]).includes(value);
}

export function isActive(pathname: string, href: string): boolean {
  if (href === "/") return pathname === "/";
  return pathname === href || pathname.startsWith(`${href}/`);
}
