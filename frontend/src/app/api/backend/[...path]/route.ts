// Backend-for-frontend proxy: /api/backend/<path> -> FastAPI /api/<path>.
// Adds the bearer token from the httpOnly session cookie. Only broker/portal/auth routes
// are forwarded; webhooks go straight to the backend from the providers.
import { NextResponse, type NextRequest } from "next/server";

import { BACKEND_TIMEOUT_MS, backendUrl, cookieOptions, SESSION_COOKIE } from "@/lib/session";

const ALLOWED_PREFIXES = ["broker/", "portal/", "auth/me", "auth/notifications", "auth/password"];

async function forward(request: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  const { path } = await params;
  const joined = path.join("/");
  if (!ALLOWED_PREFIXES.some((p) => joined === p || joined.startsWith(p))) {
    return NextResponse.json({ error: { code: "not_found", message: "Not found" } }, { status: 404 });
  }
  const token = request.cookies.get(SESSION_COOKIE)?.value;
  if (!token) {
    return NextResponse.json({ error: { code: "unauthorized", message: "Please sign in." } }, { status: 401 });
  }
  const headers: Record<string, string> = { Authorization: `Bearer ${token}` };
  const contentType = request.headers.get("content-type");
  if (contentType) headers["Content-Type"] = contentType;
  const idem = request.headers.get("idempotency-key");
  if (idem) headers["Idempotency-Key"] = idem;

  const url = `${backendUrl()}/api/${joined}${request.nextUrl.search}`;
  let res: Response;
  try {
    res = await fetch(url, {
      method: request.method,
      headers,
      body: request.method === "GET" ? undefined : await request.text(),
      cache: "no-store",
      signal: AbortSignal.timeout(BACKEND_TIMEOUT_MS),
    });
  } catch {
    return NextResponse.json(
      { error: { code: "backend_unavailable", message: "The PolicyDesk API is not reachable." } },
      { status: 503 },
    );
  }
  const body = await res.text();
  const response = new NextResponse(body, {
    status: res.status,
    headers: { "Content-Type": res.headers.get("content-type") ?? "application/json" },
  });
  // The backend rejected the token (expired, or the user no longer exists): drop the cookie so
  // the login page does not bounce the browser straight back here (redirect loop).
  if (res.status === 401) response.cookies.set(SESSION_COOKIE, "", { ...cookieOptions, maxAge: 0 });
  return response;
}

export const GET = forward;
export const POST = forward;
export const PUT = forward;
