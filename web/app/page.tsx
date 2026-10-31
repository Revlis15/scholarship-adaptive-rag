import { invitedEmail } from "@/lib/auth";
import Chat from "./chat";

export const dynamic = "force-dynamic";

export default async function Home() {
  const email = await invitedEmail();
  const showDiagnostics =
    process.env.NODE_ENV === "development" || process.env.SARAG_SHOW_DIAGNOSTICS === "1";
  return (
    <main>
      <header className="banner" role="note">
        <strong>STAGING</strong> · dữ liệu TỔNG HỢP · mô hình TEST_DOUBLE · NON_BENCHMARK —
        câu trả lời chỉ minh hoạ luồng hệ thống, không phản ánh chất lượng truy xuất hay mô hình
        ngôn ngữ thật.
      </header>
      <h1>Trợ lý tra cứu học bổng</h1>
      {email ? (
        <>
          <p className="muted">
            Đăng nhập: {email} · <a href="/api/auth/signout">Đăng xuất</a>
          </p>
          <Chat showDiagnostics={showDiagnostics} />
        </>
      ) : (
        <section className="card">
          <p>Bản thử nghiệm chỉ dành cho người dùng được mời.</p>
          <a className="button" href="/api/auth/signin/google">
            Đăng nhập bằng Google
          </a>
        </section>
      )}
    </main>
  );
}
