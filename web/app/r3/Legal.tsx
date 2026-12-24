// /privacy and /terms: static pages, readable without signing in and without JavaScript.
// Every statement is checked against the running system (D2, 19/12/2026): lib/auth.ts (scope,
// 8-hour session), lib/server/store.mjs (stored data, 200-thread cap, ON DELETE CASCADE),
// lib/server/ratelimit.mjs (counters, reservations), lib/chat/guest-ref.mjs (no guest storage),
// the API log lines (no question text), Cloud Logging _Default (30 days) and Cloud SQL backups
// (7 automated). Change the text when the system changes, not the other way round.
import Link from "next/link";

export const LEGAL_UPDATED = "24/12/2026";

/** No contact channel has been confirmed by the owner yet; the pages say so instead of inventing one. */
export const LEGAL_CONTACT: string | null = null;

export function ContactText() {
  return LEGAL_CONTACT ? (
    <p>Liên hệ về quyền riêng tư hoặc điều khoản: <a href={"mailto:" + LEGAL_CONTACT}>{LEGAL_CONTACT}</a>.</p>
  ) : (
    <p>
      Kênh liên hệ chính thức của đồ án sẽ được công bố trên trang này. Trong thời gian chờ, bạn có thể tự xóa hội thoại
      hoặc tài khoản ngay trong ứng dụng, không cần gửi yêu cầu.
    </p>
  );
}

export function LegalPage({ title, current, children }: { title: string; current: "privacy" | "terms"; children: React.ReactNode }) {
  return (
    <div className="legal">
      <header className="legal-head">
        <Link href="/" className="legal-brand">ScholarLens</Link>
        <nav aria-label="Trang pháp lý">
          <Link href="/privacy" aria-current={current === "privacy" ? "page" : undefined}>Quyền riêng tư</Link>
          <Link href="/terms" aria-current={current === "terms" ? "page" : undefined}>Điều khoản sử dụng</Link>
        </nav>
      </header>
      <main className="legal-body">
        <h1>{title}</h1>
        <p className="stamp">Cập nhật lần cuối: {LEGAL_UPDATED}</p>
        {children}
        <p className="legal-back"><Link href="/">← Quay lại ScholarLens</Link></p>
      </main>
    </div>
  );
}
