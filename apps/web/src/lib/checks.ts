const OPPOSITE: Record<string, string> = {
  ">=": "<=", "<=": ">=", ">": "<", "<": ">",
  above: "below", below: "above", up: "down", down: "up", rising: "falling", falling: "rising",
  high: "low", low: "high", oversold: "overbought", overbought: "oversold", upper: "lower", lower: "upper",
};
const OPPOSITE_RE = /[<>]=?|\b(?:above|below|up|down|rising|falling|high|low|oversold|overbought|upper|lower)\b/g;

/** Short signals are the long rules on the mirrored price: the check names are turned around in one pass
 *  so they read for the real chart ("close < EMA200"). */
export function forShort(name: string) {
  return name.replace(OPPOSITE_RE, (m) => OPPOSITE[m] ?? m);
}
