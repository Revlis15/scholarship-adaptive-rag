// The learner frame (V3): one sidebar with the conversation list, and on narrow screens one top bar
// whose menu opens the same sidebar as a sheet. The admin frame is in Admin.tsx.
import { primaryOf, timeText } from "@/lib/r3/model";
import type { ViewerInfo } from "./App";
import { Avatar, Btn, Ic, type ViewProps } from "./ui";

type FrameProps = ViewProps & { viewer: ViewerInfo | null; loginAvailable: boolean };

export function TopBar({ ctl }: Pick<ViewProps, "ctl">) {
  const at = primaryOf(ctl.S.r);
  const to = (r: "chat" | "explore", label: string) => (
    <button type="button" data-a="nav" data-arg={r} aria-current={at === r ? "page" : undefined}>{label}</button>
  );
  return (
    <header className="topbar">
      <button type="button" className="icon-btn menu-btn" data-a="nav-open" data-arg="" aria-label="Mở menu, lịch sử và tài khoản" aria-expanded={ctl.S.nav}><Ic n="menu" /></button>
      <nav className="seg" aria-label="Điều hướng chính">{to("chat", "Chat")}{to("explore", "Khám phá")}</nav>
      <Btn a="new-chat" cls="icon-btn" aria-label="Cuộc trò chuyện mới" disabled={ctl.S.chat.pending}><Ic n="plus" /></Btn>
    </header>
  );
}

/** The account's stored conversations, or this page's own ones for a guest. */
function Conversations({ ctl }: Pick<ViewProps, "ctl">) {
  const c = ctl.S.chat, srv = c.server, stored = ctl.opts.signedIn;
  const onChat = ctl.S.r === "chat";
  const threads = srv.threads ?? [];
  const empty = stored ? !srv.loading && !srv.failed && !threads.length : !c.turns.length && !c.past.length;
  return (
    <section className="hist">
      <h2 tabIndex={-1}>{stored ? "Gần đây" : "Trong phiên này"}</h2>
      {stored && srv.loading && !threads.length && <p className="stamp" role="status">Đang tải lịch sử…</p>}
      {stored && srv.failed && <p className="stamp" role="status">Chưa tải được lịch sử. <Btn a="hist-reload" cls="link">Thử lại</Btn></p>}
      {empty && <p className="stamp">{stored ? "Chưa có cuộc trò chuyện nào." : "Câu hỏi của bạn hiện ở đây và mất khi tải lại trang."}</p>}
      <ul>
        {!stored && c.turns.length > 0 && <li><Btn a="nav" arg="chat" cls="hist-item" aria-current={onChat ? "true" : undefined}>{c.turns[0].ctx.q}</Btn></li>}
        {!stored && c.past.map((x) => <li key={x.id}><Btn a="hist-past" arg={x.id} cls="hist-item" disabled={c.pending}>{x.turns[0].ctx.q}</Btn></li>)}
        {stored && threads.map((x) => (
          <li key={x.id}>
            {srv.confirmDelete === x.id ? (
              <div className="hist-confirm" role="group" aria-label={"Xác nhận xóa: " + x.title}>
                <span>Xóa cuộc này?</span>
                <Btn a="hist-delete-yes" arg={x.id} cls="link">Xóa</Btn>
                <Btn a="hist-delete-no" arg={x.id} cls="link quiet">Hủy</Btn>
              </div>
            ) : <>
              <Btn a="hist-thread" arg={x.id} cls="hist-item" disabled={c.pending} title={x.title + " · " + timeText(x.updatedAt, true)} aria-current={onChat && x.id === c.threadId ? "true" : undefined}>{x.title}</Btn>
              <Btn a="hist-delete" arg={x.id} cls="icon-btn" aria-label={"Xóa cuộc trò chuyện: " + x.title}><Ic n="trash" /></Btn>
            </>}
          </li>
        ))}
      </ul>
      {!empty && (stored ? threads.length > 0 : true) && (srv.confirmClear ? (
        <div className="confirm" role="group" aria-label="Xác nhận xóa toàn bộ lịch sử">
          <p>{stored ? "Xóa mọi cuộc trò chuyện trong tài khoản? Không thể hoàn tác." : "Xóa các câu hỏi trong phiên này?"}</p>
          <div className="actions"><Btn a="hist-clear-yes" cls="btn danger">Xóa tất cả</Btn><Btn a="hist-clear-no">Hủy</Btn></div>
        </div>
      ) : <Btn a="hist-clear" cls="link quiet" disabled={c.pending}>Xóa toàn bộ lịch sử…</Btn>)}
    </section>
  );
}

function Account({ ctl, viewer, loginAvailable }: Omit<FrameProps, "m">) {
  const A = ctl.S.acct;
  if (!viewer) {
    return (
      <div className="account">
        {loginAvailable
          ? <Btn a="signin" cls="btn signin-btn">Đăng nhập bằng Google</Btn>
          : <span className="stamp">Đăng nhập tạm thời không khả dụng.</span>}
        <p className="stamp">Không bắt buộc. Đăng nhập để lưu lịch sử và chương trình.{loginAvailable && <> Khi đăng nhập, bạn đồng ý với <a href="/terms" target="_blank" rel="noopener">Điều khoản</a> và <a href="/privacy" target="_blank" rel="noopener">Chính sách quyền riêng tư</a>.</>}</p>
      </div>
    );
  }
  return (
    <div className="account">
      {A.open && (
        <div className="acct-menu" id="acct-menu">
          <p className="stamp">{viewer.email}</p>
          <Btn a="signout" cls="nav-item">Đăng xuất</Btn>
          {A.confirmDelete ? (
            <div className="confirm" role="group" aria-label="Xác nhận xóa tài khoản">
              <p>Xóa vĩnh viễn tài khoản cùng chương trình đã lưu và lịch sử trò chuyện? Không thể hoàn tác.</p>
              <div className="actions">
                <Btn a="acct-delete-yes" cls="btn danger" disabled={A.busy}>{A.busy ? "Đang xóa…" : "Xóa vĩnh viễn"}</Btn>
                <Btn a="acct-delete-no" disabled={A.busy}>Hủy</Btn>
              </div>
            </div>
          ) : <Btn a="acct-delete" cls="nav-item danger-text">Xóa tài khoản và dữ liệu…</Btn>}
        </div>
      )}
      <Btn a="acct-toggle" cls="nav-item" aria-label={"Tài khoản: " + (viewer.name ?? viewer.email)} aria-expanded={A.open} aria-controls={A.open ? "acct-menu" : undefined}>
        <Avatar viewer={viewer} /><span>{viewer.name ?? viewer.email}</span><Ic n="updown" />
      </Btn>
    </div>
  );
}

export function Sidebar({ ctl, viewer, loginAvailable }: Omit<FrameProps, "m">) {
  const S = ctl.S;
  return (
    <div className="side">
      <button type="button" className="brand" data-a="nav" data-arg="chat" aria-label="ScholarLens, về Chat AI">
        <span className="brand-mark"><Ic n="cap" /></span><span>Scholar<b>Lens</b></span>
      </button>
      <Btn a="new-chat" cls="btn new-chat" disabled={S.chat.pending}><Ic n="plus" />Cuộc trò chuyện mới</Btn>
      <nav aria-label="Danh mục">
        <Btn a="nav" arg="explore" cls="nav-item" aria-current={S.r === "explore" || S.r === "detail" ? "page" : undefined}><Ic n="compass" /><span>Khám phá chương trình</span></Btn>
        <Btn a="nav" arg="saved" cls="nav-item" aria-current={S.r === "saved" ? "page" : undefined}><Ic n="mark" /><span>Đã lưu</span>{S.ex.saved.length > 0 && <span className="nav-count">{S.ex.saved.length}</span>}</Btn>
      </nav>
      <Conversations ctl={ctl} />
      <Btn a="help" arg="top" cls="nav-item"><Ic n="help" /><span>Trợ giúp và quyền riêng tư</span></Btn>
      {ctl.canAdmin && <Btn a="nav" arg="sources" cls="nav-item"><Ic n="shield" /><span>Không gian quản trị</span></Btn>}
      <Account ctl={ctl} viewer={viewer} loginAvailable={loginAvailable} />
    </div>
  );
}
