// One conversation of the signed-in account. Another account's thread answers 404, exactly like a
// missing one, so IDs cannot be probed.
// GET    /api/threads/:id   200 { thread: { id, title, createdAt, updatedAt, messages: [...] } }
// DELETE /api/threads/:id   200 { deleted: true }
import type { NextRequest } from "next/server";
import { currentViewer } from "@/lib/auth";
import { fail, ok, originGuard, storeUnavailable, unauthenticated } from "@/lib/server/api";
import { getDb } from "@/lib/server/db";
import { deleteThread, getThread } from "@/lib/server/store.mjs";
import { WITHHELD_TEXT, withholdRevoked } from "@/lib/chat/answer-provenance.mjs";
import { createProvenanceCheck } from "@/lib/chat/rag-provider.mjs";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

type Params = { params: Promise<{ id: string }> };

export async function GET(_request: NextRequest, { params }: Params) {
  const viewer = await currentViewer();
  if (!viewer) return unauthenticated();
  const db = getDb();
  if (!db) return storeUnavailable();
  const { id } = await params;
  try {
    const thread = await getThread(db, viewer.id, id);
    if (!thread) return fail(404, "NOT_FOUND", "conversation not found");
    // F2: a stored RAG answer is shown only while every document it depended on is still admitted
    // (checked with the API now); otherwise, or without recorded provenance, it is withheld: the
    // record stays, its text and citations are replaced by a notice.
    const check = createProvenanceCheck();
    const checked = await withholdRevoked(
      thread.messages as { id: string; role: string; content: string; provider: string | null; metadata: Record<string, unknown>; createdAt: string }[],
      check ?? (async () => null),
    );
    // Message metadata stays on the server except the scope the UI needs to show.
    const messages = checked.map((m) => m.withheld ? {
      id: m.id, role: m.role, content: WITHHELD_TEXT, provider: m.provider, createdAt: m.createdAt,
      programmeId: typeof m.metadata.programmeId === "string" ? m.metadata.programmeId : null,
      cycleId: typeof m.metadata.cycleId === "string" ? m.metadata.cycleId : null,
      truncated: false, withheld: true, sources: [],
    } : {
      id: m.id, role: m.role, content: m.content, provider: m.provider, createdAt: m.createdAt,
      programmeId: typeof m.metadata.programmeId === "string" ? m.metadata.programmeId : null,
      cycleId: typeof m.metadata.cycleId === "string" ? m.metadata.cycleId : null,
      truncated: m.metadata.truncated === true,
      // Phase 8 RAG answers: the cited sources stored with the answer (label and source title).
      sources: Array.isArray(m.metadata.citations)
        ? (m.metadata.citations as unknown[]).flatMap((c) => {
            const r = c as { label?: unknown; source?: unknown };
            return typeof r?.label === "string" && typeof r.source === "string" ? [{ label: r.label.slice(0, 8), source: r.source.slice(0, 200) }] : [];
          }).slice(0, 5)
        : [],
    });
    return ok({ thread: { ...thread, messages } });
  } catch {
    return storeUnavailable();
  }
}

export async function DELETE(request: NextRequest, { params }: Params) {
  const blocked = originGuard(request);
  if (blocked) return blocked;
  const viewer = await currentViewer();
  if (!viewer) return unauthenticated();
  const db = getDb();
  if (!db) return storeUnavailable();
  const { id } = await params;
  try {
    if (!(await deleteThread(db, viewer.id, id))) return fail(404, "NOT_FOUND", "conversation not found");
    return ok({ deleted: true });
  } catch {
    return storeUnavailable();
  }
}
