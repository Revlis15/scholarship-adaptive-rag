"use client";

import { useEffect, useLayoutEffect, useReducer, useRef } from "react";
import { ROUTES, createModel, primaryOf, type Model, type Snapshot } from "@/lib/r3/model";
import { Controller } from "./controller";
import { Approval, Builds, SourceDetail, Sources } from "./Admin";
import { Chat, History } from "./Chat";
import { Avatar, Drawer, Help, NavList } from "./Dialogs";
import { Checklist, Conflict, Detail, Eligibility, Explore } from "./Learner";
import { Ic } from "./ui";

export type ViewerInfo = { name: string | null; email: string; avatarUrl: string | null };
type Props = {
  snapshot: Snapshot; viewer: ViewerInfo | null; isAdmin: boolean; loginAvailable: boolean;
  chat: { mode: "provider" | "r3"; model: string | null }; initialSaved: string[];
  signinProblem: "unavailable" | "denied" | "failed" | null; showDiagnostics: boolean;
};

function Screen({ ctl, m, showDiagnostics, model }: { ctl: Controller; m: Model; showDiagnostics: boolean; model: string | null }) {
  switch (ctl.S.r) {
    case "explore": return <Explore ctl={ctl} m={m} savedOnly={false} />;
    case "saved": return <Explore ctl={ctl} m={m} savedOnly />;
    case "detail": return <Detail ctl={ctl} m={m} />;
    case "chat": return <Chat ctl={ctl} m={m} showDiagnostics={showDiagnostics} model={model} />;
    case "eligibility": return <Eligibility ctl={ctl} m={m} />;
    case "checklist": return <Checklist ctl={ctl} m={m} />;
    case "conflict": return <Conflict ctl={ctl} m={m} />;
    case "sources": return <Sources ctl={ctl} m={m} />;
    case "source": return <SourceDetail ctl={ctl} m={m} />;
    case "approval": return <Approval ctl={ctl} m={m} />;
    case "builds": return <Builds m={m} />;
    default: return <Chat ctl={ctl} m={m} showDiagnostics={showDiagnostics} model={model} />;
  }
}

const SYNTHETIC_MODEL = /^synthetic-double/;
const RAG_MODEL = /^adaptive-rag\//;

function stripText(route: string, m: Model, mode: "provider" | "r3", model: string | null) {
  if (ROUTES[route].admin) return `${m.D.admin?.adminStripSnapshot}; không có quyền quản trị thực.`;
  if (m.D.publicationPending) return "Dữ liệu chương trình đang được cập nhật và chưa được công bố.";
  if (route === "chat" && mode === "provider" && model && RAG_MODEL.test(model)) return "Chat AI dùng AdaptiveRAG: câu trả lời được tạo từ các nguồn đã lập chỉ mục và kèm trích dẫn; vẫn là bản thử nghiệm, hãy đối chiếu nguồn chính thức.";
  if (route === "chat" && mode === "provider" && model && SYNTHETIC_MODEL.test(model)) return "Chat AI dùng synthetic-double (TEST DOUBLE) trên dữ liệu thử nghiệm hư cấu: câu trả lời không đến từ mô hình AI thật, không dùng để nộp hồ sơ.";
  if (route === "chat" && mode === "provider") return "Chat AI dùng Google Gemini ở chế độ THỬ NGHIỆM: câu trả lời chưa được đối chiếu với nguồn HUST, không dùng để nộp hồ sơ.";
  if (route === "chat") return "Câu trả lời đến từ backend STAGING: dữ liệu TỔNG HỢP, mô hình TEST_DOUBLE, NON_BENCHMARK. Không phải nội dung HUST, không dùng để nộp hồ sơ.";
  return `${m.D.ui.learnerStripSnapshot}, tĩnh, không qua backend; không dùng để nộp hồ sơ.`;
}

const SIGNIN_PROBLEM = {
  unavailable: "Chưa đăng nhập được: chức năng tài khoản tạm thời không khả dụng. Bạn vẫn có thể khám phá và dùng Chat AI.",
  denied: "Chưa đăng nhập được. Chỉ tài khoản Google có email đã xác minh mới đăng nhập được. Bạn vẫn có thể khám phá và dùng Chat AI.",
  failed: "Đăng nhập Google chưa hoàn tất: bạn đã hủy hoặc Google báo lỗi. Vui lòng thử lại.",
} as const;

export default function R3App({ snapshot, viewer, isAdmin, loginAvailable, chat, initialSaved, signinProblem, showDiagnostics }: Props) {
  const holder = useRef<{ ctl: Controller; m: Model } | null>(null);
  if (!holder.current) {
    const m = createModel(snapshot);
    holder.current = { m, ctl: new Controller(m, isAdmin, { mode: chat.mode, signedIn: viewer !== null, saved: initialSaved }) };
  }
  const { ctl, m } = holder.current;
  const [, bump] = useReducer((n: number) => n + 1, 0);
  ctl.render = bump;

  useLayoutEffect(() => { ctl.afterRender(); });
  useLayoutEffect(() => {
    ctl.mount();
    const onHash = () => ctl.apply(location.hash);
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, [ctl]);
  useEffect(() => {
    document.addEventListener("keydown", ctl.keydown);
    return () => document.removeEventListener("keydown", ctl.keydown);
  }, [ctl]);

  const S = ctl.S, R = ROUTES[S.r], admin = R.admin, modal = !!(S.d || S.help || S.nav || S.hist);
  const primary = primaryOf(S.r);
  return (
    <div id="app" onClick={ctl.click}>
      <a className="skip" href="#main-content" data-a="skip" data-arg="" inert={modal}>Đến nội dung chính</a>
      <div className={"shell" + (S.collapsed ? " collapsed" : "") + (admin ? " admin" : " learner")} inert={modal}>
        <aside className="sidebar" aria-label="Thanh bên">
          <div className="sidebar-inner"><NavList ctl={ctl} m={m} where="sidebar" viewer={viewer} loginAvailable={loginAvailable} /></div>
        </aside>
        <div className="main-col">
          <header className="topbar">
            <button type="button" className="icon-btn menu-btn" data-a="nav-open" data-arg="" aria-label={admin ? "Mở điều hướng" : "Mở menu tài khoản và trợ giúp"} aria-expanded={S.nav}><Ic n="menu" /></button>
            <button type="button" className="icon-btn expand-btn" data-a="collapse" data-arg="" aria-label="Mở sidebar"><Ic n="panel" /></button>
            {admin ? (
              <div className="crumbs">
                <span className="crumb-root">Quản trị</span>
                <span className="crumb-sep"><Ic n="chev" /></span>
                <strong>{R.t}</strong>
              </div>
            ) : (
              <button type="button" className="brand mini" data-a="nav" data-arg="chat" aria-label="ScholarLens, về Chat AI">
                <span className="brand-mark"><Ic n="cap" /></span><span className="brand-name">ScholarLens</span>
              </button>
            )}
            <div className="top-right">
              <span className="pill">STAGING</span>
              {!admin && !viewer && loginAvailable && <button type="button" className="btn small signin-top" data-a="signin" data-arg="">Đăng nhập</button>}
              {!admin && viewer && <button type="button" className="icon-btn avatar-btn" data-a="nav-open" data-arg="" aria-label={"Tài khoản: " + (viewer.name ?? viewer.email)}><Avatar viewer={viewer} /></button>}
              <span lang="vi"><span aria-hidden="true">VI</span><span className="sr-only">Ngôn ngữ: tiếng Việt</span></span>
              <button type="button" className="icon-btn" data-a="help" data-arg="top" aria-label="Trợ giúp"><Ic n="help" /></button>
            </div>
          </header>
          <div className="strip" role="note">
            <Ic n="flask" />
            <span><strong>PROTOTYPE HỌC THUẬT ĐỘC LẬP</strong> — không phải dịch vụ chính thức của HUST. {stripText(S.r, m, chat.mode, chat.model)}</span>
          </div>
          {signinProblem && !viewer && <div className="notice neutral signin-problem" role="status">{SIGNIN_PROBLEM[signinProblem]}</div>}
          <main id="main-content" tabIndex={-1} className={"r-" + S.r}><Screen ctl={ctl} m={m} showDiagnostics={showDiagnostics} model={chat.model} /></main>
        </div>
      </div>
      {!admin && (
        <nav className="bottom-nav" aria-label="Điều hướng chính trên di động" inert={modal}>
          <button type="button" data-a="nav" data-arg="explore" aria-current={primary === "explore" ? "page" : undefined}><Ic n="compass" /><span>Khám phá</span></button>
          <button type="button" data-a="nav" data-arg="chat" aria-current={primary === "chat" ? "page" : undefined}><Ic n="chat" /><span>Chat AI</span></button>
        </nav>
      )}
      {S.nav && (
        <>
          <div className="overlay" data-a="nav-close" data-arg="" inert={S.help || !!S.d} />
          <div className="sheet" role="dialog" aria-modal="true" aria-label="Điều hướng" inert={S.help || !!S.d}>
            <button type="button" className="icon-btn sheet-close" data-a="nav-close" data-arg="" aria-label="Đóng điều hướng" id="nav-close"><Ic n="x" /></button>
            <NavList ctl={ctl} m={m} where="sheet" viewer={viewer} loginAvailable={loginAvailable} />
          </div>
        </>
      )}
      <Drawer ctl={ctl} m={m} />
      {S.hist && <History ctl={ctl} m={m} />}
      {S.help && <Help mode={chat.mode} />}
      {/* v1.2: one status line for the whole app (copy, save, history), outside the inert shell. */}
      {S.note && <p className="toast" role="status">{S.note}</p>}
    </div>
  );
}
