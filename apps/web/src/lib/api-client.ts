"use client";

import type { ApiErrorBody } from "./api-types";

export class ApiError extends Error {
  constructor(
    public code: string,
    public status: number,
    public fields: string[] = [],
    /** the whole error body, for codes that carry details (e.g. refusal reasons) */
    public detail: Record<string, unknown> = {},
  ) {
    super(code);
  }
}

/** Browser calls go through the gateway on the same origin, so the session cookie travels by itself. */
export async function api<T = unknown>(path: string, init: { method?: string; body?: unknown } = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, {
      method: init.method ?? (init.body === undefined ? "GET" : "POST"),
      headers: init.body === undefined ? undefined : { "content-type": "application/json" },
      body: init.body === undefined ? undefined : JSON.stringify(init.body),
      credentials: "same-origin",
    });
  } catch {
    throw new ApiError("network", 0);
  }
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const err = (data as ApiErrorBody | null)?.error;
    throw new ApiError(
      err?.code ?? "unknown",
      res.status,
      err?.fields?.map((f) => f.field) ?? [],
      (err ?? {}) as Record<string, unknown>,
    );
  }
  return data as T;
}
