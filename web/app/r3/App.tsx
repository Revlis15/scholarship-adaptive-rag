"use client";

import { useEffect, useLayoutEffect, useReducer, useRef, useState } from "react";
import { ROUTES, chatBackend, createModel, primaryOf, type Model, type Snapshot } from "@/lib/r3/model";
import { Controller } from "./controller";
import { Approval, Builds, SourceDetail, Sources } from "./Admin";
import { Chat, History } from "./Chat";
import { Avatar, Drawer, Help, NavList } from "./Dialogs";
import { Checklist, Conflict, Detail, Eligibility, Explore } from "./Learner";
import { Ic } from "./ui";

export type ViewerInfo = { name: string | null; email: string; avatarUrl: string | null };
type Props = {
  snapshot: Snapshot; viewer: ViewerInfo | null; isAdmin: boolean; loginAvailable: boolean;
  chat: { mode: "provider" | "r3"; model: string | null }; initialSaved: string[]; syntheticData: boolean;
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


/** A3: the details that used to fill the disclosure strip, now in Help (Giới thiệu). */
function aboutLines(m: Model, mode: "provider" | "r3", model: string | null) {
  const backend = chatBackend(mode, model);
  const data = m.D.publicationPending
    ? "Dữ liệu chương trình đang được cập nhật và chưa được công bố."
    : `Khám phá và Chi tiết: ${m.D.ui.learnerStripSnapshot}, tĩnh, không qua backend; không dùng để nộp hồ sơ.`;
  const chat = backend === "rag" ? "Chat AI dùng AdaptiveRAG: câu trả lời được tạo từ các nguồn đã lập chỉ mục và kèm trích dẫn; vẫn là bản thử nghiệm, hãy đối chiếu nguồn chính thức."
    : backend === "synthetic" ? "Chat AI dùng synthetic-double (TEST DOUBLE) trên dữ liệu thử nghiệm hư cấu: câu trả lời không đến từ mô hình AI thật, không dùng để nộp hồ sơ."
    : backend === "gemini" ? "Chat AI dùng Google Gemini ở chế độ thử nghiệm: câu trả lời chưa được đối chiếu với nguồn HUST, không dùng để nộp hồ sơ."
    : "Chat AI dùng backend STAGING trên dữ liệu tổng hợp, mô hình thử nghiệm (TEST_DOUBLE, NON_BENCHMARK). Không phải nội dung HUST, không dùng để nộp hồ sơ.";
  return ["Đồ án độc lập, không phải kênh thông tin chính thức của HUST.", data, chat];
}

const SIGNIN_PROBLEM = {
  unavailable: "Chưa đăng nhập được: chức năng tài khoản tạm thời không khả dụng. Bạn vẫn có thể khám phá và dùng Chat AI.",
  denied: "Chưa đăng nhập được. Chỉ tài khoản Google có email đã xác minh mới đăng nhập được. Bạn vẫn có thể khám phá và dùng Chat AI.",
  failed: "Đăng nhập Google chưa hoàn tất: bạn đã hủy hoặc Google báo lỗi. Vui lòng thử lại.",
} as const;

export default function R3App({ snapshot, viewer, isAdmin, loginAvailable, chat, initialSaved, syntheticData, signinProblem, showDiagnostics }: Props) {
  const holder = useRef<{ ctl: Controller; m: Model } | null>(null);
  if (!holder.current) {
    const m = createModel(snapshot);
    holder.current = { m, ctl: new Controller(m, isAdmin, { mode: chat.mode, signedIn: viewer !== null, saved: initialSaved, backend: chatBackend(chat.mode, chat.model) }) };
  }
  const { ctl, m } = holder.current;
  const [wide, setWide] = useState(false);
  useLayoutEffect(() => {
    const query = window.matchMedia("(min-width: 1200px)");
    const resize = () => setWide(query.matches);
    resize();
    query.addEventListener("change", resize);
    return () => query.removeEventListener("change", resize);
  }, []);
  const [, bump] = useReducer((n: number) => n + 1, 0);
  ctl.render = bump;

  useLayoutEffect(() => { ctl.afterRender(); });
  useLayoutEffect(() => {
    ctl.mount();
    document.documentElement.dataset.mounted = "1";
    const onHash = () => ctl.apply(location.hash);
    window.addEventListener("hashchange", onHash);
    return () => { window.removeEventListener("hashchange", onHash); ctl.unmount(); };
  }, [ctl]);
  useEffect(() => {
    document.addEventListener("keydown", ctl.keydown);
    return () => document.removeEventListener("keydown", ctl.keydown);
  }, [ctl]);

  const S = ctl.S, R = ROUTES[S.r], admin = R.admin;
  ctl.splitSource = wide && !!S.d && S.r === "chat";
  const modal = !!((S.d && !ctl.splitSource) || S.help || S.nav || S.hist);
  const primary = primaryOf(S.r);
  return (
    <div id="app" className={admin ? undefined : "student" + (ctl.splitSource ? " split-source" : "")} onClick={ctl.click}>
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
              <span className="pill">{syntheticData ? "STAGING" : "BETA"}</span>
              {!admin && !viewer && loginAvailable && <button type="button" className="btn small signin-top" data-a="signin" data-arg="">Đăng nhập</button>}
              {!admin && viewer && <button type="button" className="icon-btn avatar-btn" data-a="nav-open" data-arg="" aria-label={"Tài khoản: " + (viewer.name ?? viewer.email)}><Avatar viewer={viewer} /></button>}
              {admin && <span lang="vi"><span aria-hidden="true">VI</span><span className="sr-only">Ngôn ngữ: tiếng Việt</span></span>}
              <button type="button" className="icon-btn" data-a="help" data-arg="top" aria-label="Trợ giúp"><Ic n="help" /></button>
            </div>
          </header>
          {(admin || syntheticData) && <div className="strip" role="note">
            <Ic n="flask" />
            {/* A3: one short line; the details are in Help → Giới thiệu. Admin screens keep their snapshot line. */}
            <span><strong>ScholarLens</strong> — Đồ án nghiên cứu độc lập. Không phải kênh thông tin chính thức của HUST.
              {admin ? ` ${m.D.admin?.adminStripSnapshot}; không có quyền quản trị thực.` : null}
              {!admin && syntheticData && <> <span className="strip-tag">Dữ liệu thử nghiệm</span></>}
              {" "}<button type="button" className="strip-more" data-a="help" data-arg="about">Giới thiệu</button></span>
          </div>}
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
          <div className="overlay" data-a="nav-close" data-arg="" inert={S.help || (!!S.d && !ctl.splitSource)} />
          <div className="sheet" role="dialog" aria-modal="true" aria-label="Điều hướng" inert={S.help || (!!S.d && !ctl.splitSource)}>
            <button type="button" className="icon-btn sheet-close" data-a="nav-close" data-arg="" aria-label="Đóng điều hướng" id="nav-close"><Ic n="x" /></button>
            <NavList ctl={ctl} m={m} where="sheet" viewer={viewer} loginAvailable={loginAvailable} />
          </div>
        </>
      )}
      <Drawer ctl={ctl} m={m} />
      {S.hist && <History ctl={ctl} m={m} />}
      {S.help && <Help backend={chatBackend(chat.mode, chat.model)} model={chat.model} about={aboutLines(m, chat.mode, chat.model)} synthetic={syntheticData} />}
      {/* v1.2: one status line for the whole app (copy, save, history), outside the inert shell. */}
      {S.note && <p className="toast" role="status">{S.note}</p>}
    </div>
  );
}
