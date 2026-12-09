/** "BTC/USDT" <-> "BTC-USDT": a coin's address in the app (a slash cannot stand in a path segment). */
export function coinSlug(symbol: string): string {
  return symbol.replace("/", "-");
}

export function coinFromSlug(slug: string): string {
  const s = decodeURIComponent(slug).toUpperCase();
  return s.includes("/") ? s : s.replace("-", "/");
}

export function coinHref(symbol: string): string {
  return `/market/${encodeURIComponent(coinSlug(symbol))}`;
}
