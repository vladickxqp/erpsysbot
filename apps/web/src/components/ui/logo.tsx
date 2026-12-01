/** VEKTOR mark: a vector meeting its point. */
export function Logo({ withName = true }: { withName?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2.5">
      <svg viewBox="0 0 26 26" className="size-[26px]" aria-hidden>
        <path d="M3 5 L13 21 L23 5" fill="none" stroke="#E2B866" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
        <circle cx="13" cy="21" r="2.2" fill="#E2B866" />
      </svg>
      {withName && <span className="text-[16px] font-bold tracking-[0.18em] text-text">VEKTOR</span>}
    </span>
  );
}
