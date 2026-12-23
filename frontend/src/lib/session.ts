// Server-only helpers for the session cookie. The JWT lives in an httpOnly cookie, so
// browser JavaScript can never read it (mitigates token theft via XSS).

export const SESSION_COOKIE = "pd_session";
export const SESSION_MAX_AGE = 8 * 60 * 60;

// A free Render instance can take ~50 s to wake up; past this the API is treated as unreachable
// instead of holding the request until the platform's own timeout.
export const BACKEND_TIMEOUT_MS = 70_000;

export function backendUrl(): string {
  return (process.env.BACKEND_URL ?? "http://localhost:8100").replace(/\/$/, "");
}

export type SessionClaims = { sub: string; role: "broker" | "policyholder"; exp: number };

/** Decode (NOT verify) the JWT payload. Only used for optimistic redirects in proxy.ts;
 *  the backend verifies the signature and the role on every API call. */
export function peekClaims(token: string | undefined): SessionClaims | null {
  if (!token) return null;
  const part = token.split(".")[1];
  if (!part) return null;
  try {
    const json = atob(part.replace(/-/g, "+").replace(/_/g, "/"));
    const claims = JSON.parse(json) as SessionClaims;
    if (!claims.exp || claims.exp * 1000 < Date.now()) return null;
    return claims;
  } catch {
    return null;
  }
}

export const cookieOptions = {
  httpOnly: true,
  sameSite: "lax" as const,
  // Secure by default in production. COOKIE_SECURE=false is only for plain-HTTP local
  // containers (Safari rejects Secure cookies on http://localhost).
  secure: process.env.COOKIE_SECURE ? process.env.COOKIE_SECURE === "true" : process.env.NODE_ENV === "production",
  path: "/",
  maxAge: SESSION_MAX_AGE,
};
