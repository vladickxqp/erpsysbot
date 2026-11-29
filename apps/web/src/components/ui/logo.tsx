/** VEKTOR mark: an orbit around a core — knowledge around the learner. */
export function Logo({ withName = true }: { withName?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2.5">
      <svg viewBox="0 0 32 32" className="size-7" aria-hidden>
        <defs>
          <linearGradient id="vektor-g" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="#54C8FF" />
            <stop offset="1" stopColor="#9B8CFF" />
          </linearGradient>
        </defs>
        <ellipse cx="16" cy="16" rx="13" ry="6.5" fill="none" stroke="url(#vektor-g)" strokeWidth="1.6" transform="rotate(-28 16 16)" />
        <ellipse cx="16" cy="16" rx="13" ry="6.5" fill="none" stroke="url(#vektor-g)" strokeOpacity="0.45" strokeWidth="1.2" transform="rotate(32 16 16)" />
        <circle cx="16" cy="16" r="3.4" fill="#42E6D0" />
      </svg>
      {withName && <span className="text-[15px] font-semibold tracking-[0.28em] text-text">VEKTOR</span>}
    </span>
  );
}
