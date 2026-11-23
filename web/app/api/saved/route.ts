// Saved programmes of the signed-in account. The account comes from the server session only.
// GET    /api/saved                          200 { saved: [{ programmeId, cycleId, savedAt }] }
// POST   /api/saved   { programmeId, cycleId? }  200 { saved: [...] }
// DELETE /api/saved   { programmeId }            200 { saved: [...] }
import type { NextRequest } from "next/server";
import { currentViewer } from "@/lib/auth";
import { publicSnapshot } from "@/lib/r3/snapshot";
import { fail, jsonBody, ok, originGuard, storeUnavailable, unauthenticated } from "@/lib/server/api";
import { getDb } from "@/lib/server/db";
import { listSaved, saveProgramme, unsaveProgramme } from "@/lib/server/store.mjs";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

async function context() {
  const db = getDb();
  const viewer = await currentViewer();
  return { db, viewer };
}

export async function GET() {
  const { db, viewer } = await context();
  if (!viewer) return unauthenticated();
  if (!db) return storeUnavailable();
  try {
    return ok({ saved: await listSaved(db, viewer.id) });
  } catch {
    return storeUnavailable();
  }
}

async function change(request: NextRequest, remove: boolean) {
  const blocked = originGuard(request);
  if (blocked) return blocked;
  const { db, viewer } = await context();
  if (!viewer) return unauthenticated();
  if (!db) return storeUnavailable();
  const body = await jsonBody(request, 1024);
  if ("error" in body) return body.error;
  const v = body.value as { programmeId?: unknown; cycleId?: unknown } | null;
  const keys = v && typeof v === "object" && !Array.isArray(v) ? Object.keys(v) : null;
  if (!keys || keys.some((k) => k !== "programmeId" && k !== "cycleId")) return fail(422, "INPUT_INVALID", "invalid request");
  // Only programmes and cycles of the public projection can be saved.
  let snap: ReturnType<typeof publicSnapshot>;
  try {
    snap = publicSnapshot();
  } catch {
    return fail(503, "PUBLICATION_UNAVAILABLE", "public data is not available");
  }
  const pid = typeof v!.programmeId === "string" ? v!.programmeId : "";
  if (!snap.programmes.some((p) => p.id === pid)) return fail(422, "INPUT_INVALID", "unknown programme");
  const cid = v!.cycleId ?? null;
  if (cid !== null && (typeof cid !== "string" || !snap.cycles.some((c) => c.id === cid && c.pid === pid))) {
    return fail(422, "INPUT_INVALID", "unknown cycle");
  }
  try {
    if (remove) await unsaveProgramme(db, viewer.id, pid);
    else if (!(await saveProgramme(db, viewer.id, pid, cid))) return fail(409, "LIMIT_REACHED", "too many saved programmes");
    return ok({ saved: await listSaved(db, viewer.id) });
  } catch {
    return storeUnavailable();
  }
}

export const POST = (request: NextRequest) => change(request, false);
export const DELETE = (request: NextRequest) => change(request, true);
