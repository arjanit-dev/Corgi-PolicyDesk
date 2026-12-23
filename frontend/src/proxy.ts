// Optimistic, role-based redirects. Real authorization is enforced by the backend on every
// API call; this only keeps users on the right side of the app.
import { NextResponse, type NextRequest } from "next/server";

import { peekClaims, SESSION_COOKIE } from "@/lib/session";

export function proxy(request: NextRequest) {
  const { pathname } = request.nextUrl;
  const claims = peekClaims(request.cookies.get(SESSION_COOKIE)?.value);
  const home = claims?.role === "broker" ? "/broker" : "/portal";

  if (pathname === "/") return NextResponse.redirect(new URL(claims ? home : "/login", request.url));
  // The login page is always reachable, so a broker can switch to a policyholder account
  // in the same browser; signing in replaces the session cookie.
  if (pathname === "/login") return NextResponse.next();
  if (!claims) {
    const url = new URL("/login", request.url);
    url.searchParams.set("next", pathname);
    return NextResponse.redirect(url);
  }
  if (pathname.startsWith("/broker") && claims.role !== "broker") return NextResponse.redirect(new URL("/portal", request.url));
  if (pathname.startsWith("/portal") && claims.role !== "policyholder") return NextResponse.redirect(new URL("/broker", request.url));
  return NextResponse.next();
}

export const config = {
  matcher: ["/", "/login", "/broker/:path*", "/portal/:path*"],
};
