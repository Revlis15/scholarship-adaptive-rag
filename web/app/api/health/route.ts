// Liveness for Cloud Run probes and smoke tests. Deliberately static: no database, provider or
// configuration detail, so it cannot leak state or be used to load the backend. Cloud Run
// reserves some paths ending in "z" (e.g. /healthz) at its front end, hence /api/health.
import { NextResponse } from "next/server";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export function GET() {
  return NextResponse.json({ status: "ok" }, { headers: { "Cache-Control": "no-store" } });
}
