// Browser-side API client. Talks only to our own Next.js origin (/api/backend/*), which
// forwards to FastAPI with the httpOnly session token.
import type { ApiErrorBody } from "@/types/api";

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details: Record<string, unknown> = {},
  ) {
    super(message);
  }
}

function errorFrom(status: number, body: Partial<ApiErrorBody> | null): ApiError {
  if (body?.error) return new ApiError(status, body.error.code, body.error.message, body.error.details ?? {});
  if (Array.isArray(body?.detail)) {
    // FastAPI validation errors
    const first = body.detail[0];
    const field = first?.loc?.slice(1).join(".") ?? "request";
    return new ApiError(status, "validation_error", `${field}: ${first?.msg ?? "invalid value"}`);
  }
  return new ApiError(status, "unknown", "Something went wrong. Please try again.");
}

async function request<T>(method: string, path: string, body?: unknown, idempotencyKey?: string): Promise<T> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (idempotencyKey) headers["Idempotency-Key"] = idempotencyKey;
  const res = await fetch(`/api/backend/${path.replace(/^\//, "")}`, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: "no-store",
  });
  const text = await res.text();
  const data = text ? JSON.parse(text) : null;
  if (res.status === 401 && typeof window !== "undefined") {
// Full page load on purpose: drops every cached query of the previous session.
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination
    window.location.assign(`/login?next=${encodeURIComponent(window.location.pathname)}`);
  }
  if (!res.ok) throw errorFrom(res.status, data);
  return data as T;
}

/** One idempotency key per user action (re-used if the same action is retried). */
export function newIdempotencyKey(): string {
  return crypto.randomUUID();
}

export const api = {
  get: <T>(path: string) => request<T>("GET", path),
  post: <T>(path: string, body?: unknown, idempotencyKey?: string) =>
    request<T>("POST", path, body ?? {}, idempotencyKey),
  put: <T>(path: string, body: unknown) => request<T>("PUT", path, body),
};

export async function login(email: string, password: string) {
  const res = await fetch("/api/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  const data = await res.json();
  if (!res.ok) throw errorFrom(res.status, data);
  return data.user as import("@/types/api").User;
}

export async function logout() {
  await fetch("/api/auth/logout", { method: "POST" });
  // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- full reload clears cached data
  window.location.assign("/login");
}

/** Re-read every 5s while something is still waiting on a payment provider, otherwise not at all. */
export function pollWhile(pending: boolean): number | false {
  return pending ? 5000 : false;
}
