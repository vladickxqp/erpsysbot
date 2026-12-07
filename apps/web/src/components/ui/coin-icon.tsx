/** A coin's mark drawn locally: its first letter on a colour of its own. No logo service, so no outside
 *  requests and nothing that breaks when a new coin is listed. Familiar coins keep a familiar hue. */
const HUE: Record<string, number> = {
  BTC: 33, ETH: 228, SOL: 275, BNB: 45, XRP: 205, DOGE: 52, LINK: 220, AAVE: 300, NEAR: 160,
  ADA: 215, TRX: 0, TON: 200, AVAX: 355, DOT: 330, LTC: 210, SUI: 195, PEPE: 120, SHIB: 20,
};

function hueOf(base: string) {
  if (base in HUE) return HUE[base];
  let h = 0;
  for (const ch of base) h = (h * 31 + ch.charCodeAt(0)) % 360;
  return h;
}

export function CoinIcon({ symbol, size = 28, className = "" }: { symbol: string; size?: number; className?: string }) {
  const base = symbol.split("/")[0].toUpperCase();
  const h = hueOf(base);
  return (
    <span
      aria-hidden
      className={`inline-flex shrink-0 select-none items-center justify-center rounded-full font-sans font-semibold leading-none ${className}`}
      style={{
        width: size,
        height: size,
        fontSize: Math.round(size * 0.44),
        color: `hsl(${h} 70% 72%)`,
        background: `hsl(${h} 55% 50% / 0.16)`,
        boxShadow: `inset 0 0 0 1px hsl(${h} 60% 60% / 0.28)`,
      }}
    >
      {base.slice(0, 1)}
    </span>
  );
}
