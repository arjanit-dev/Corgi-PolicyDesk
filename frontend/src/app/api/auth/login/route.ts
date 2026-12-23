import { NextResponse, type NextRequest } from "next/server";

import { BACKEND_TIMEOUT_MS, backendUrl, cookieOptions, SESSION_COOKIE } from "@/lib/session";

export async function POST(request: NextRequest) {
  const body = await request.text();
  let res: Response;
  try {
    res = await fetch(`${backendUrl()}/api/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body,
      cache: "no-store",
      signal: AbortSignal.timeout(BACKEND_TIMEOUT_MS),
    });
  } catch {
    return NextResponse.json(
      { error: { code: "backend_unavailable", message: "The PolicyDesk API is not reachable." } },
      { status: 503 },
    );
  }
  const data = await res.json();
  if (!res.ok) return NextResponse.json(data, { status: res.status });
  const response = NextResponse.json({ user: data.user });
  response.cookies.set(SESSION_COOKIE, data.access_token, cookieOptions);
  return response;
}
