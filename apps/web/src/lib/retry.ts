const KEY = "vektor-retry";
const WINDOW = 3 * 60_000;
const MAX = 12;
const STEP = 5_000;

function read(now: number): [number, number] {
  const [first, n] = (window.sessionStorage.getItem(KEY) ?? "").split(":").map(Number);
  return Number.isFinite(first) && now - first < WINDOW ? [first, n] : [now, 0];
}

/** Whether the page will still reload by itself (false on the server and without storage). */
export function canRetry(): boolean {
  try {
    return read(Date.now())[1] < MAX;
  } catch {
    return false;
  }
}

/** Counts one automatic reload and returns the delay in ms before it, or null when it has retried long enough. */
export function nextRetry(): number | null {
  try {
    const [first, n] = read(Date.now());
    if (n >= MAX) return null;
    window.sessionStorage.setItem(KEY, `${first}:${n + 1}`);
  } catch {
    return null; // without storage the retries could not be counted: no automatic reload
  }
  return STEP;
}
