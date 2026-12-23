import { NextResponse } from "next/server";

import { BACKEND_TIMEOUT_MS, backendUrl } from "@/lib/session";

/**
 * Wakes the API and its database as soon as someone opens the app. On free hosting both scale to
 * zero when idle; starting the cold start here, while the user is still reading the page or typing
 * a password, means the first real request usually finds everything awake. Returns no data.
 */
export async function GET() {
  const started = Date.now();
  try {
    const r = await fetch(`${backendUrl()}/api/health`, { cache: "no-store", signal: AbortSignal.timeout(BACKEND_TIMEOUT_MS) });
    return NextResponse.json({ ready: r.ok, ms: Date.now() - started }, { status: r.ok ? 200 : 503 });
  } catch {
    return NextResponse.json({ ready: false, ms: Date.now() - started }, { status: 503 });
  }
}
