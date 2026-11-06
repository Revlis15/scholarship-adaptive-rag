import { invitedEmail, isAdminPreview, isLocalPreview } from "@/lib/auth";
import { loadSnapshot } from "@/lib/r3/snapshot";
import R3App from "./r3/App";

export const dynamic = "force-dynamic";

export default async function Home() {
  const email = await invitedEmail();
  if (!email) {
    // No HUST metadata before sign-in: the snapshot is only loaded for an invited account.
    return (
      <main className="signin">
        <div className="strip" role="note">
          <span><strong>STAGING</strong> · PROTOTYPE HỌC THUẬT ĐỘC LẬP, không phải dịch vụ chính thức của HUST.</span>
        </div>
        <section className="card stack">
          <h1>ScholarLens · HUST</h1>
          <p>Bản thử nghiệm chỉ dành cho người dùng được mời.</p>
          <div className="actions">
            <a className="btn primary" href="/api/auth/signin/google">Đăng nhập bằng Google</a>
          </div>
        </section>
      </main>
    );
  }
  const isAdmin = isAdminPreview(email);
  const showDiagnostics =
    process.env.NODE_ENV === "development" || process.env.SARAG_SHOW_DIAGNOSTICS === "1";
  return (
    <R3App
      snapshot={loadSnapshot(isAdmin)}
      email={email}
      isAdmin={isAdmin}
      isLocal={isLocalPreview(email)}
      showDiagnostics={showDiagnostics}
    />
  );
}
