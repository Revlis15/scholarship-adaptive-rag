import { currentViewer, isAdminPreview } from "@/lib/auth";
import { chatMode, getChatProvider } from "@/lib/chat/provider.mjs";
import { PublicationUnavailable, loadSnapshot } from "@/lib/r3/snapshot";
import type { Snapshot } from "@/lib/r3/model";
import { getDb } from "@/lib/server/db";
import { listSaved } from "@/lib/server/store.mjs";
import R3App from "./r3/App";

export const dynamic = "force-dynamic";

type Search = Promise<Record<string, string | string[] | undefined>>;

/** v1.2: public-first. Guests get Explore, Detail and Chat AI with the public projection; signing in
 *  with Google only adds saved programmes and stored history. Only a server-authorised admin gets
 *  the admin projection and shell. */
export default async function Home({ searchParams }: { searchParams: Search }) {
  const viewer = await currentViewer();
  const isAdmin = viewer !== null && isAdminPreview(viewer.email);
  const db = getDb();
  let saved: string[] = [];
  if (viewer && db) {
    try {
      saved = (await listSaved(db, viewer.id)).map((s: { programmeId: string }) => s.programmeId);
    } catch {
      saved = [];
    }
  }
  const sp = await searchParams;
  const signinProblem = sp.signin === "unavailable" ? "unavailable" : typeof sp.error === "string" ? "denied" : null;
  const loginAvailable = Boolean(process.env.GOOGLE_CLIENT_ID && process.env.GOOGLE_CLIENT_SECRET && db);
  const mode = chatMode();
  const provider = mode === "provider" ? getChatProvider() : null;
  // V12-SEC-01: without a valid (and, when deployed, owner-approved) publication manifest, no
  // HUST metadata is sent to a non-admin visitor at all.
  let snapshot: Snapshot;
  try {
    snapshot = loadSnapshot(isAdmin);
  } catch (error) {
    if (!(error instanceof PublicationUnavailable)) throw error;
    return (
      <main className="signin">
        <section className="card stack">
          <h1>ScholarLens · HUST</h1>
          <p>Bản công khai đang chờ phê duyệt dữ liệu xuất bản. Vui lòng quay lại sau.</p>
          {process.env.K_SERVICE && loginAvailable && (
            <>
              {signinProblem && <p role="alert">Đăng nhập chưa hoàn tất. Vui lòng thử lại.</p>}
              {viewer ? <a href="/api/auth/signout">Đăng xuất</a> : <a href="/api/auth/signin">Đăng nhập Google</a>}
            </>
          )}
        </section>
      </main>
    );
  }
  const showDiagnostics =
    process.env.NODE_ENV === "development" || process.env.SARAG_SHOW_DIAGNOSTICS === "1";
  return (
    <R3App
      snapshot={snapshot}
      viewer={viewer ? { name: viewer.name, email: viewer.email, avatarUrl: viewer.avatarUrl } : null}
      isAdmin={isAdmin}
      loginAvailable={loginAvailable}
      chat={{ mode, model: provider?.model ?? null }}
      initialSaved={saved}
      signinProblem={signinProblem}
      showDiagnostics={showDiagnostics}
    />
  );
}
