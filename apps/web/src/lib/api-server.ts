import { cookies } from "next/headers";

/** Server-side calls go straight to the API container and carry the visitor's session cookie. */
function base(): string {
  return process.env.API_INTERNAL_URL ?? "http://localhost:8000";
}

export type ServerResult<T> = { ok: true; data: T } | { ok: false; status: number; code: string };

export async function apiGet<T>(path: string): Promise<ServerResult<T>> {
  const cookieHeader = (await cookies())
    .getAll()
    .map((c) => `${c.name}=${encodeURIComponent(c.value)}`)
    .join("; ");
  try {
    const res = await fetch(`${base()}${path}`, { headers: { cookie: cookieHeader }, cache: "no-store" });
    if (res.ok) return { ok: true, data: (await res.json()) as T };
    let code = "unknown";
    try {
      code = (await res.json()).error?.code ?? code;
    } catch {
      // body was not JSON
    }
    return { ok: false, status: res.status, code };
  } catch {
    return { ok: false, status: 0, code: "network" };
  }
}
