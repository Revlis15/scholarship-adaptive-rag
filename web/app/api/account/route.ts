// Deletes the signed-in account with all its data (saved programmes, threads, messages).
// DELETE /api/account  { confirm: "DELETE" }  200 { deleted: true }
// The browser then signs out; the old session cookie can no longer reach any data, because every
// request re-reads the account (currentViewer) and it no longer exists.
import type { NextRequest } from "next/server";
import { currentViewer } from "@/lib/auth";
import { fail, jsonBody, ok, originGuard, storeUnavailable, unauthenticated } from "@/lib/server/api";
import { getDb } from "@/lib/server/db";
import { deleteUser } from "@/lib/server/store.mjs";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function DELETE(request: NextRequest) {
  const blocked = originGuard(request);
  if (blocked) return blocked;
  const viewer = await currentViewer();
  if (!viewer) return unauthenticated();
  const db = getDb();
  if (!db) return storeUnavailable();
  const body = await jsonBody(request, 256);
  if ("error" in body) return body.error;
  const v = body.value as { confirm?: unknown } | null;
  if (!v || typeof v !== "object" || Object.keys(v).length !== 1 || v.confirm !== "DELETE") {
    return fail(422, "INPUT_INVALID", "confirmation required");
  }
  try {
    await deleteUser(db, viewer.id);
    return ok({ deleted: true });
  } catch {
    return storeUnavailable();
  }
}
