// Chat history of the signed-in account.
// GET    /api/threads   200 { threads: [{ id, title, createdAt, updatedAt }] }
// DELETE /api/threads   200 { deleted: n }   (clears the whole history)
import type { NextRequest } from "next/server";
import { currentViewer } from "@/lib/auth";
import { ok, originGuard, storeUnavailable, unauthenticated } from "@/lib/server/api";
import { getDb } from "@/lib/server/db";
import { deleteAllThreads, listThreads } from "@/lib/server/store.mjs";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function GET() {
  const viewer = await currentViewer();
  if (!viewer) return unauthenticated();
  const db = getDb();
  if (!db) return storeUnavailable();
  try {
    return ok({ threads: await listThreads(db, viewer.id) });
  } catch {
    return storeUnavailable();
  }
}

export async function DELETE(request: NextRequest) {
  const blocked = originGuard(request);
  if (blocked) return blocked;
  const viewer = await currentViewer();
  if (!viewer) return unauthenticated();
  const db = getDb();
  if (!db) return storeUnavailable();
  try {
    return ok({ deleted: await deleteAllThreads(db, viewer.id) });
  } catch {
    return storeUnavailable();
  }
}
