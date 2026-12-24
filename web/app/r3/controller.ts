// Session state and interaction rules of R3 (INTERACTION_SPEC_R3.md), ported from the prototype.
// The URL hash keeps the shared context (p, c, s, e, l, lb), so any state can be linked and
// reloaded. A guest's conversations live in this page only. v1.2: in provider mode `ask` goes to
// /api/chat (Gemini); a signed-in account's history and saved programmes go through the account
// APIs, which take the account from the server session, never from this code.
import { askBackend, type AskOutcome } from "@/lib/r3/ask-client.mjs";
import { account, guestHistory, sendChat, type ChatOutcome } from "@/lib/chat/chat-client.mjs";
import { copyText, numberCitations } from "@/lib/r3/evidence.mjs";
import { labelsFor } from "@/lib/chat/provenance.mjs";
import { DEFAULT_ROUTE, MOVED_ROUTES, PROMPT_TEXT, ROUTES, type ChatBackend, type Model, type PromptKind, type Turn, type TurnCtx } from "@/lib/r3/model";

export const API_SOURCE = "API";
const NAV_OPENER = '[data-a="nav-open"]';
type StoredMessage = {
  role: string;
  content: string;
  provider: string | null;
  programmeId: string | null;
  cycleId: string | null;
  truncated: boolean;
  sources?: { label: string; source: string }[];
};
type FocusTarget = HTMLElement | string | null;

export type State = {
  r: string; p: string | null; c: string | null; s: string;
  d: { src: string; loc: string | null; lb: string } | null;
  nav: boolean; help: boolean; collapsed: boolean; access: string;
  ex: { tab: string; q: string; country: string; level: string; cycle: string; tier: string; saved: string[]; open: boolean };
  /** `past` holds earlier conversations of this page only: nothing is stored, a reload clears it. */
  /** `prompt`: the suggestion that filled the composer, while its text is unedited (F-02, F-06). */
  chat: {
    turns: Turn[]; input: string; pending: boolean; prompt: PromptKind | null; /** This page has sent a question, so its reader has seen the full data notice. */
    sent: boolean; scopeOpen: boolean; pendingQ: string; past: { id: number; turns: Turn[] }[];
    /** F02: a reply that arrived while the reader was scrolled up; a button jumps to it. */
    newReply: number | null;
    /** v1.2, signed in: the stored thread of the current conversation, and the stored thread list. */
    threadId: string | null;
    server: { loading: boolean; threads: { id: string; title: string; updatedAt: string }[] | null; failed: boolean; confirmClear: boolean; confirmDelete: string | null };
  };
  /** v1.2 account menu; `saveInvite` is the programme whose "Lưu" a guest pressed. */
  acct: { open: boolean; confirmDelete: boolean; busy: boolean };
  saveInvite: string | null;
  /** One short status line (copy result), read by a polite live region. */
  note: string;
  checks: Record<string, Record<string, boolean>>;
  reg: { q: string; pid: string; cycle: string; tier: string; type: string; adm: string; page: number };
  ap: { role: string; decision: string; reason: string; confirm: boolean; record: string };
};

/** `backend`: which Chat backend answers (model.ts chatBackend), for texts that depend on it. */
export type ControllerOptions = { mode: "provider" | "r3"; signedIn: boolean; saved: string[]; backend?: ChatBackend; /** The chat model whose data notice the page shows. */ model?: string | null };

export class Controller {
  S: State;
  private uid = 1;
  private started = false;
  private focusMain = false;
  private ret: FocusTarget = null;
  private dRet: FocusTarget = null;
  private helpRet: FocusTarget = null;
  /** Explore keeps its list position while a learner reads a detail page. */
  private exY = 0;
  private restoreY: number | null = null;
  private routeRet: string | null = null;
  private retFallback: string | null = null;
  /** Programme whose card opened the current detail page; null when it was opened by a link. */
  private previousList = "explore";
  private detailFrom: string | null = null;
  private threadRead?: AbortController;
  private threadLoading?: string;
  private lifetime = new AbortController();
  private listRead?: AbortController;
  private noteTimer: ReturnType<typeof setTimeout> | null = null;
  private focusTurn: number | null = null;
  /** F02: the new reply whose start is brought to the top of the view after the render. */
  private anchorTurn: number | null = null;
  private hFocused = false;
  private dFocused = false;
  private nFocused = false;
  /** Set by the React wrapper; bumps the render counter. */
  render: () => void = () => {};

  constructor(private m: Model, readonly canAdmin: boolean, readonly opts: ControllerOptions = { mode: "r3", signedIn: false, saved: [] }) {
    this.S = {
      r: DEFAULT_ROUTE, p: null, c: null, s: m.D.ui.defaultSource, d: null, nav: false, help: false, collapsed: false, access: "available",
      ex: { tab: "all", q: "", country: "", level: "", cycle: "", tier: "", saved: opts.signedIn ? opts.saved.filter((id) => m.byProg[id]) : [], open: false },
      chat: { turns: [], input: "", pending: false, prompt: null, sent: false, scopeOpen: false, pendingQ: "", past: [], newReply: null, threadId: null, server: { loading: false, threads: null, failed: false, confirmClear: false, confirmDelete: null } },
      acct: { open: false, confirmDelete: false, busy: false },
      saveInvite: null,
      note: "",
      checks: {},
      reg: { q: "", pid: "", cycle: "", tier: "", type: "", adm: "", page: 1 },
      ap: { role: "", decision: "HOLD", reason: "", confirm: false, record: "" },
    };
  }

  /* Routing */
  private qs(o: Record<string, string | null | undefined>) {
    const k = Object.keys(o).filter((x) => o[x] != null && o[x] !== "");
    return k.length ? "?" + k.map((x) => x + "=" + encodeURIComponent(o[x] as string)).join("&") : "";
  }
  private scopeKeys(r: string) {
    const S = this.S, o: Record<string, string | null> = {};
    if (!ROUTES[r].admin) { o.p = S.p; o.c = S.c; } else if (r !== "sources") { o.s = S.s; }
    return o;
  }
  private hashFor(r: string) { return "#/" + r + this.qs(this.scopeKeys(r)); }
  private go(hash: string) {
    this.focusMain = true;
    if (location.hash !== hash) { location.hash = hash; return; }
    this.apply(hash);
  }
  private setHash() {
    const h = this.hashFor(this.S.r);
    if (location.hash !== h) { location.hash = h; return; }
    this.apply(h);
  }
  private knownSource(src: string, loc: string | null) {
    if (src === API_SOURCE) return this.S.chat.turns.some((t) => String(t.id) === loc);
    return Boolean(this.m.byDoc[src]);
  }
  apply(hash: string) {
    const S = this.S, m = /^#\/([a-z]+)(?:\?(.*))?$/.exec(hash || "") || [];
    const asked = MOVED_ROUTES[m[1]] ?? m[1];
    let r = ROUTES[asked] ? asked : DEFAULT_ROUTE;
    if (ROUTES[r].admin && !this.canAdmin) r = DEFAULT_ROUTE; // the admin shell is server-authorised
    const q = Object.create(null) as Record<string, string>;
    (m[2] || "").split("&").forEach((kv) => {
      const i = kv.indexOf("=");
      if (i <= 0) return;
      try { q[kv.slice(0, i)] = decodeURIComponent(kv.slice(i + 1)); } catch { /* malformed link: ignored */ }
    });
    const prevR = S.r, wasD = !!S.d, wasNav = S.nav, wasHelp = S.help;
    S.r = r;
    if (!ROUTES[r].admin) {
      S.p = this.m.byProg[q.p] ? q.p : null;
      S.c = this.m.byCycle[q.c] && this.m.byCycle[q.c].pid === S.p ? q.c : null;
    } else if (q.s && this.m.byDoc[q.s]) { S.s = q.s; }
    if (r === "detail" && !S.p) r = S.r = "explore"; // a detail link without a known programme
    // An old link opens the page that now holds its content, under that page's own address.
    if (asked !== m[1] && m[1] && typeof window.history !== "undefined") window.history.replaceState(null, "", this.hashFor(r) + (q.e ? (this.hashFor(r).includes("?") ? "&" : "?") + (m[2] || "").split("&").filter((kv) => /^(e|l|lb)=/.test(kv)).join("&") : ""));
    if (wasD && !q.e && prevR === r) this.rememberReading();
    S.d = q.e && this.knownSource(q.e, q.l || null) ? { src: q.e, loc: q.l || null, lb: q.lb || "" } : null;
    this.threadRead?.abort();
    S.nav = false; S.help = false;
    if (prevR !== r) { S.acct.open = false; S.acct.confirmDelete = false; S.saveInvite = null; }
    if (prevR !== r) {
      if (prevR === "explore" || prevR === "saved") this.exY = window.scrollY;
      if (prevR === "detail" && r !== "explore" && r !== "saved") this.detailFrom = null;
      window.scrollTo(0, 0);
      S.ap.confirm = false;
      // Back from a detail page (button or browser Back) returns to the same place in the list.
      const back = this.started && prevR === "detail" && (r === "explore" || r === "saved");
      if (this.routeRet || back) {
        this.focusMain = false;
        const from = back ? this.detailFrom ?? S.p : null;
        this.ret = this.routeRet || (from ? `[data-a="detail"][data-arg="${from}"]` : "main h1");
        // The card may be gone (another filter, or a detail opened from a link): then the heading.
        this.retFallback = "main h1";
        this.routeRet = null;
        if (back) { this.restoreY = this.exY; this.detailFrom = null; }
      } else if (this.started) this.focusMain = true;
    } else if (!this.focusMain && !this.ret) {
      if (wasD && !S.d) this.ret = this.dRet || "main h1";
      else if (wasNav) this.ret = NAV_OPENER;
      else if (wasHelp) this.ret = this.helpRet;
    }
    this.render();
  }
  private closeDrawerHash() { return "#/" + this.S.r + this.qs(this.scopeKeys(this.S.r)); }

  unmount() {
    this.lifetime.abort();
    this.threadRead?.abort();
    this.listRead?.abort();
    if (this.noteTimer) clearTimeout(this.noteTimer);
  }

  mount() {
    if (this.lifetime.signal.aborted) this.lifetime = new AbortController();
    this.apply(location.hash || "#/" + DEFAULT_ROUTE);
    this.started = true;
    if (this.storedHistory) void this.loadThreads();
  }

  /* Focus, in order: a newly opened dialog; a route's heading; an explicit return target; an in-page result. */
  private helpAt = "";
  splitSource = false;
  private readingAnchor?: { node: HTMLElement; y: number };
  rememberReading() {
    const box = document.querySelector(".conversation");
    if (!box) return;
    const top = box.getBoundingClientRect().top;
    const node = Array.from(box.querySelectorAll<HTMLElement>(".q,.answer p,.answer li,.answer tr,.src-item"))
      .find(e => e.getBoundingClientRect().bottom > top);
    if (node) this.readingAnchor = { node, y: node.getBoundingClientRect().top };
  }
  afterRender() {
    const anchor = this.readingAnchor;
    this.readingAnchor = undefined;
    const box = document.querySelector(".conversation");
    if (anchor?.node.isConnected && box) box.scrollTop += anchor.node.getBoundingClientRect().top - anchor.y;
    const S = this.S, R = ROUTES[S.r];
    document.title = R.t + " · ScholarLens HUST";
    document.body.classList.toggle("modal-open", !!((S.d && !this.splitSource) || S.help || S.nav));
    const opening = S.help && !this.hFocused ? "hp-close" : S.d && !this.dFocused ? "dr-close" : S.nav && !this.nFocused ? "nav-close" : null;
    this.hFocused = S.help; this.dFocused = !!S.d; this.nFocused = S.nav;
    if (opening) {
      this.ret = null; this.focusMain = false;
      document.getElementById(opening)?.focus();
      // The composer's "Quyền riêng tư" link opens Help at its privacy section.
      if (opening === "hp-close" && this.helpAt === "privacy") document.getElementById("hp-privacy")?.scrollIntoView({ block: "start" });
      return;
    }
    const top = this.topDialog();
    if (this.focusMain && this.started && !top) {
      this.focusMain = false; this.ret = null; this.focusTurn = null;
      if (this.focusOn("main h1")) return;
    }
    this.focusMain = false;
    if (this.restoreY != null && !top) { window.scrollTo(0, this.restoreY); this.restoreY = null; }
    const fallback = this.retFallback;
    this.retFallback = null;
    if (this.ret) { const r = this.ret; this.ret = null; if (this.focusOn(r) || this.focusOn(fallback)) return; }
    if (this.focusTurn && !top) { const ft = this.focusTurn; this.focusTurn = null; this.focusOn(`.turn[data-t="${ft}"]`); }
    if (this.anchorTurn != null && !top) { const at = this.anchorTurn; this.anchorTurn = null; showTurnStart(at); }
  }
  private topDialog() {
    const list = document.querySelectorAll('[role="dialog"]');
    for (let i = list.length - 1; i >= 0; i--) if (!list[i].closest("[inert]")) return list[i] as HTMLElement;
    return null;
  }
  private usable(el: Element) { return !el.closest("[inert]") && el.getClientRects().length > 0; }
  private focusOn(target: FocusTarget) {
    if (!target) return false;
    const el = typeof target === "string"
      ? Array.from(document.querySelectorAll<HTMLElement>(target)).find((x) => this.usable(x))
      : target.isConnected && this.usable(target) ? target : null;
    el?.focus();
    return !!el;
  }

  /* Scope is frozen per turn. Only the legacy /api/ask path sends the question alone. */
  private addTurn(turn: Omit<Turn, "id">) {
    const t = { ...turn, id: this.uid++ } as Turn;
    this.S.chat.turns.push(t);
    return t;
  }
  private fromOutcome(ctx: TurnCtx, out: AskOutcome | ChatOutcome, retryOf: number | null) {
    if (out.kind === "error") return this.addTurn({ ctx, retryOf, state: "ERROR", err: out } as Omit<Turn, "id">);
    if ("provider" in out.answer) {
      if (this.opts.signedIn && out.answer.threadId) this.S.chat.threadId = out.answer.threadId;
      return this.addTurn({ ctx, retryOf, state: "GEMINI", gen: out.answer } as Omit<Turn, "id">);
    }
    // Phase 8: a RAG chat answer is shown like an /api/ask answer and keeps the stored thread.
    if ("threadId" in out.answer && this.opts.signedIn && out.answer.threadId) this.S.chat.threadId = out.answer.threadId;
    const state = out.answer.action === "CLARIFY" ? "BACKEND_CLARIFY" : out.answer.action;
    return this.addTurn({ ctx, retryOf, state, api: out.answer } as Omit<Turn, "id">);
  }
  private async send(ctx: TurnCtx, retryOf: number | null, opener?: string) {
    const c = this.S.chat;
    // D2 UAT-2: a source pane left open belongs to an earlier answer; close it for the new one.
    if (this.S.d?.src === API_SOURCE) { this.S.d = null; window.history.replaceState(null, "", this.closeDrawerHash()); }
    this.threadRead?.abort();
    const { signal } = this.lifetime;
    const focusAtSend = document.activeElement;
    // B03: a question the reader sends is always brought into view, wherever they had scrolled to.
    // The automatic retry after a cold start is not theirs: it follows only a reader at the end.
    const automatic = retryOf != null && c.turns.some((t) => t.id === retryOf && t.state === "ERROR" && t.err.code === "PROVIDER_WARMING" && t.retryOf == null);
    const follow = !automatic || readerAtEnd();
    c.pending = true; c.sent = true; c.pendingQ = ctx.q; this.render();
    if (follow) requestAnimationFrame(() => document.querySelector(".pending-turn")?.scrollIntoView({ block: "start" }));
    const out = this.opts.mode === "provider" ? await this.askProvider(ctx) : await askBackend(ctx.q);
    if (signal.aborted) return;
    const a = document.activeElement as HTMLElement | null;
    const atEnd = readerAtEnd();
    const t = this.fromOutcome(ctx, out, retryOf);
    if (atEnd) { this.anchorTurn = t.id; c.newReply = null; } else c.newReply = t.id;
    if (retryOf != null) {
      const failed = c.turns.find((x) => x.id === retryOf);
      if (failed) failed.retried = true;
    }
    c.pending = false;
    // D2 UAT: a first question after a cold start can run out of time before the model is called
    // (PROVIDER_WARMING, nothing charged). The API is warm now: retry it once, automatically.
    if (out.kind === "error" && out.code === "PROVIDER_WARMING" && retryOf == null) queueMicrotask(() => this.retry(t));
    // The result takes focus unless the user moved elsewhere during the request. Some browsers do
    // not focus a clicked button, so "has not moved" is compared with the focus at send time.
    if (atEnd && opener && (a === document.body || a === focusAtSend || a?.dataset?.a === opener)) this.focusTurn = t.id;
    this.render();
    if (this.storedHistory && out.kind === "answer") void this.loadThreads(); // the list names the new conversation
  }
  /** v1.2: the question, the scope IDs (the server builds the context from public metadata) and, for
   *  a guest only, this page's earlier answers. A signed-in account's history is read on the server. */
  private askProvider(ctx: TurnCtx) {
    const c = this.S.chat, signedIn = this.opts.signedIn;
    const pairs = c.turns.flatMap((t) => (t.state === "GEMINI" ? [{ q: t.ctx.q, a: t.gen.answer }]
      : t.state === "ANSWER" && t.api.answer ? [{ q: t.ctx.q, a: t.api.answer, ref: t.api.historyRef }] : []));
    return sendChat({
      message: ctx.q,
      threadId: signedIn ? c.threadId : null,
      programmeId: ctx.pid,
      cycleId: ctx.pid ? ctx.cid : null,
      ...(signedIn ? {} : { history: guestHistory(pairs) }),
    }, this.opts.model ?? null);
  }
  ask(q: string, cat?: string) {
    const S = this.S, c = S.chat;
    if (!q.trim() || c.pending) return;
    c.input = ""; c.newReply = null;
    if (this.opts.mode === "provider" || (S.p && S.c)) c.scopeOpen = false;
    const ctx = this.m.makeCtx(q, S.p, S.c, cat);
    // The provider chat answers general questions too; R3 needs a programme and a cycle first.
    if (this.opts.mode === "provider") { void this.send(ctx, null); return; }
    if (!ctx.pid || !ctx.cid) {
      // Never guessed and never sent: R3 asks for the programme or cycle first, with the picker open.
      c.scopeOpen = true;
      this.addTurn({ ctx, retryOf: null, state: "CLARIFY", need: ctx.pid ? "cycle" : "programme" } as Omit<Turn, "id">);
      this.render();
      return;
    }
    void this.send(ctx, null);
  }
  /* Retry sends the failed turn's stored question. It never reads the scope bar or the draft. */
  private retry(failed: Turn | undefined) {
    if (!failed || this.S.chat.pending || failed.retried) return;
    void this.send(failed.ctx, failed.id, "retry");
  }
  /** Puts a suggestion into the composer. Nothing is sent until the learner sends it. */
  private prefill(kind: PromptKind) {
    const S = this.S;
    S.chat.input = PROMPT_TEXT[kind].q; S.chat.prompt = kind;
    // R3 cannot send without a programme and a cycle (it asks CLARIFY), so the missing picker comes first.
    const target = !S.p ? "#scope-p" : !S.c ? "#scope-c" : "#chat-input";
    if (target !== "#chat-input") S.chat.scopeOpen = true;
    if (S.r !== "chat") { this.routeRet = target; this.go(this.hashFor("chat")); return; }
    this.ret = target;
  }
  /** Sends the composer. An unedited suggestion keeps its own topic; edited text is classified anew. */
  private sendComposer() {
    const c = this.S.chat, kind = c.prompt;
    const cat = kind && c.input === PROMPT_TEXT[kind].q ? PROMPT_TEXT[kind].cat ?? undefined : undefined;
    if (!c.input.trim() || c.pending) return;
    c.prompt = null;
    this.ask(c.input, cat);
  }
  private setNote(text: string) {
    this.S.note = text;
    if (this.noteTimer) clearTimeout(this.noteTimer);
    this.noteTimer = setTimeout(() => { this.S.note = ""; this.render(); }, 4000);
    this.render();
  }
  /** Copies what the turn shows: the answer and, with `withSources`, its backend citations. */
  private copy(turnId: string, withSources: boolean) {
    const t = this.S.chat.turns.find((u) => String(u.id) === turnId);
    if (t && "gen" in t) {
      const cited = (t.gen.sources ?? []).map((s) => ({ label: s.label, source_label: s.source, anchor: { source_variant_id: s.source } }));
      this.writeClip(copyText(t.gen.answer, cited, withSources ? this.m.titles : null));
      return;
    }
    if (!t || !("api" in t)) return;
    const a = t.api;
    const synthetic = a.labels.includes("SYNTHETIC_ONLY") ? "\n\nDữ liệu tổng hợp để thử nghiệm, không phải nguồn HUST." : "";
    this.writeClip(copyText(a.answer ?? null, a.citations, withSources ? this.m.titles : null) + synthetic);
  }
  /** B08: the next or previous source of the same answer, in the order of the numbers. The link that
   *  opened the panel stays the place the focus returns to. */
  private stepSource(by: number) {
    const d = this.S.d, t = this.S.chat.turns.find((x) => String(x.id) === d?.loc);
    if (d?.src !== API_SOURCE || !t || !("api" in t)) return;
    const { order } = numberCitations(t.api.answer ?? null, t.api.citations);
    const lb = order[order.indexOf(d.lb) + by];
    if (!lb) return;
    d.lb = lb;
    window.history.replaceState(null, "", "#/" + this.S.r + this.qs({ ...this.scopeKeys(this.S.r), e: d.src, l: d.loc, lb }));
    this.ret = [`[data-a="cite-step"][data-arg="${by}"]:not(:disabled)`, "#dr-close"].find((x) => document.querySelector(x)) ?? null;
    this.render();
    document.querySelector(".drawer.evidence")?.scrollTo(0, 0);
  }
  private writeClip(text: string) {
    const clip = typeof navigator !== "undefined" ? navigator.clipboard : undefined;
    if (!clip?.writeText) { this.setNote("Trình duyệt không cho phép sao chép tự động."); return; }
    clip.writeText(text).then(() => this.setNote("Đã sao chép câu trả lời."), () => this.setNote("Không sao chép được: trình duyệt đã chặn quyền sao chép."));
  }
  /** Starts an empty conversation. The current one stays in this page's history until a reload. */
  private newChat() {
    const c = this.S.chat;
    if (c.pending) return;
    this.threadRead?.abort();
    // A signed-in account finds earlier conversations in its stored history instead.
    if (c.turns.length && !this.storedHistory) c.past.unshift({ id: this.uid++, turns: c.turns });
    c.turns = []; c.prompt = null; c.threadId = null; c.newReply = null;
    this.ret = "#chat-input";
  }
  private openPast(id: string) {
    const c = this.S.chat, i = c.past.findIndex((x) => String(x.id) === id);
    if (i < 0 || c.pending) return;
    const [chosen] = c.past.splice(i, 1);
    if (c.turns.length) c.past.unshift({ id: this.uid++, turns: c.turns });
    c.turns = chosen.turns; c.newReply = null;
    this.S.nav = false;
    const last = chosen.turns[chosen.turns.length - 1];
    if (last) {
      this.S.p = last.ctx.pid; this.S.c = last.ctx.cid;
    }
    this.showChat(last ? `.turn[data-t="${last.id}"]` : "#chat-input");
  }
  /** Opens the Chat page for the conversation now in state, with the focus on `target`. */
  private showChat(target: string) {
    if (this.S.r !== "chat") { this.routeRet = target; this.go(this.hashFor("chat")); return; }
    if (typeof window !== "undefined") window.history?.replaceState(null, "", this.hashFor("chat"));
    this.ret = target;
  }
  /* v1.2 account features */
  private get storedHistory() { return this.opts.mode === "provider" && this.opts.signedIn; }
  private async loadThreads() {
    const srv = this.S.chat.server;
    this.listRead?.abort();
    const { signal } = this.listRead = new AbortController();
    srv.loading = true; srv.failed = false; this.render();
    const r = await account("/api/threads", "GET", undefined, fetch, signal);
    if (signal.aborted) return;
    srv.loading = false;
    if (r.ok && Array.isArray(r.data.threads)) srv.threads = r.data.threads; else srv.failed = true;
    this.render();
  }
  /** Older histories may contain incomplete turns. Only adjacent pairs are safe to replay. */
  private restoreTurns(threadId: string, messages: StoredMessage[]): Turn[] {
    const turns: Turn[] = [];
    for (let i = 0; i + 1 < messages.length; i++) {
      const question = messages[i], answer = messages[i + 1];
      if (question.role !== "user" || answer.role !== "assistant") continue;
      const { programmeId, cycleId } = question;
      const pid = programmeId && this.m.byProg[programmeId] ? programmeId : null;
      const cid = pid && cycleId && this.m.byCycle[cycleId]?.pid === pid ? cycleId : null;
      turns.push({
        id: this.uid++,
        ctx: this.m.makeCtx(question.content, pid, cid),
        retryOf: null,
        state: "GEMINI",
        gen: {
          provider: answer.provider ?? "unknown",
          model: null,
          labels: labelsFor(answer.provider ?? "") ?? [],
          answer: answer.content,
          truncated: answer.truncated,
          threadId,
          saved: true,
          sources: answer.sources ?? [],
        },
      });
      i++;
    }
    return turns;
  }

  /** Opens a stored conversation: question/answer pairs become turns again, with HUST pointers
   *  recomputed from the current public metadata for the scope stored with the question. */
  private async openThread(id: string) {
    const c = this.S.chat;
    if (c.pending) return;
    this.threadRead?.abort();
    this.threadLoading = id;
    const { signal } = this.threadRead = new AbortController();
    const r = await account("/api/threads/" + encodeURIComponent(id), "GET", undefined, fetch, signal);
    if (signal.aborted) return;
    this.threadLoading = undefined;
    if (!r.ok || !r.data.thread) { this.setNote("Không mở được cuộc trò chuyện này."); return; }
    const turns = this.restoreTurns(id, r.data.thread.messages);
    c.turns = turns; c.threadId = id; c.prompt = null;
    this.S.nav = false;
    const last = turns[turns.length - 1];
    if (last) { this.S.p = last.ctx.pid; this.S.c = last.ctx.cid; }
    this.showChat(last ? `.turn[data-t="${last.id}"]` : "#chat-input");
    this.render();
  }
  private async deleteThread(id: string) {
    this.threadRead?.abort();
    const { signal } = this.lifetime;
    const r = await account("/api/threads/" + encodeURIComponent(id), "DELETE");
    if (signal.aborted) return;
    if (!r.ok) { this.setNote("Không xóa được cuộc trò chuyện."); return; }
    if (this.threadLoading === id) this.threadRead?.abort();
    if (this.S.chat.threadId === id) { this.S.chat.turns = []; this.S.chat.threadId = null; }
    this.S.chat.server.confirmDelete = null;
    this.ret = ".hist h2";
    this.setNote("Đã xóa cuộc trò chuyện.");
    await this.loadThreads();
  }
  private async clearHistory() {
    const c = this.S.chat;
    this.threadRead?.abort();
    const { signal } = this.lifetime;
    const r = await account("/api/threads", "DELETE");
    if (signal.aborted) return;
    c.server.confirmClear = false;
    if (!r.ok) { this.setNote("Không xóa được lịch sử."); return; }
    this.threadRead?.abort();
    this.listRead?.abort();
    c.server.loading = false;
    c.turns = []; c.threadId = null; c.past = []; c.server.threads = [];
    this.ret = ".hist h2";
    this.setNote("Đã xóa toàn bộ lịch sử trò chuyện.");
  }
  /** Saving needs an account; a guest gets a light invitation instead, and keeps exploring. */
  private async toggleSaved(pid: string) {
    const S = this.S;
    if (!this.opts.signedIn) {
      S.saveInvite = S.saveInvite === pid ? null : pid;
      if (S.saveInvite) this.ret = "#save-invite";
      this.render();
      return;
    }
    const was = S.ex.saved.includes(pid);
    S.ex.saved = was ? S.ex.saved.filter((x) => x !== pid) : [...S.ex.saved, pid];
    this.render();
    const cycleId = !was && S.p === pid && S.c && this.m.byCycle[S.c]?.pid === pid ? S.c : null;
    const r = await account("/api/saved", was ? "DELETE" : "POST", was ? { programmeId: pid } : { programmeId: pid, cycleId });
    if (r.ok && Array.isArray(r.data.saved)) {
      S.ex.saved = r.data.saved.map((x: { programmeId: string }) => x.programmeId).filter((id: string) => this.m.byProg[id]);
      this.setNote(was ? "Đã bỏ lưu chương trình." : "Đã lưu chương trình vào tài khoản.");
    } else {
      S.ex.saved = was ? [...S.ex.saved, pid] : S.ex.saved.filter((x) => x !== pid);
      this.setNote(!r.ok && r.code === "LIMIT_REACHED" ? "Đã đạt số chương trình lưu tối đa." : "Không lưu được, vui lòng thử lại.");
    }
  }
  private signingIn = false;
  private async signIn() {
    if (this.signingIn) return;
    this.signingIn = true;
    this.setNote("Đang chuyển đến Google…");
    try {
      const { signIn } = await import("next-auth/react");
      await signIn("google", { callbackUrl: location.pathname + location.hash });
    } catch { this.setNote("Không mở được đăng nhập. Vui lòng thử lại."); }
    finally { this.signingIn = false; }
  }
  private async signOut(after = "/") {
    const { signOut } = await import("next-auth/react");
    await signOut({ callbackUrl: after });
  }
  private async deleteAccount() {
    const A = this.S.acct;
    if (A.busy) return;
    A.busy = true; this.render();
    const r = await account("/api/account", "DELETE", { confirm: "DELETE" });
    if (r.ok) { await this.signOut("/?account=deleted"); return; }
    A.busy = false; A.confirmDelete = false;
    this.setNote("Không xóa được tài khoản, vui lòng thử lại.");
  }

  private clarify(turnId: string, cycle: string) {
    const S = this.S, turn = S.chat.turns.find((u) => String(u.id) === turnId);
    if (!turn || S.chat.pending) return;
    S.p = turn.ctx.pid; S.c = cycle;
    this.setHash();
    void this.send(this.m.makeCtx(turn.ctx.q, turn.ctx.pid, cycle, turn.ctx.cat), null, "clarify");
  }

  /* Delegated events keep the R3 data-a contract, which the browser suite also relies on. */
  click = (ev: { target: EventTarget | null; preventDefault(): void }) => {
    const t = (ev.target as Element | null)?.closest?.("[data-a]") as (HTMLElement & { disabled?: boolean }) | null;
    if (!t) return;
    const S = this.S, a = t.dataset.a, arg = t.dataset.arg ?? "";
    if (a === "skip") { ev.preventDefault(); document.getElementById("main-content")?.focus(); return; }
    if (t.disabled) return;
    // The desktop source pane is non-modal. Do not leave a previous turn open across threads.
    if (this.splitSource && (a === "new-chat" || a === "hist-thread" || a === "hist-past")) {
      this.rememberReading();
      S.d = null;
      window.history.replaceState(null, "", this.closeDrawerHash());
    }
    if (a === "nav") { S.nav = false; S.acct.open = false; this.go(this.hashFor(arg)); }
    else if (a === "nav-open") { S.nav = true; }
    else if (a === "nav-close") { S.nav = false; this.ret = NAV_OPENER; }
    else if (a === "collapse") { S.collapsed = !S.collapsed; this.ret = S.collapsed ? ".expand-btn" : '.sidebar [data-a="collapse"]'; }
    else if (a === "help") { this.helpRet = t; this.helpAt = arg; S.help = true; }
    else if (a === "help-close") { S.help = false; this.ret = this.helpRet; }
    else if (a === "cite") {
      const pr = arg.split("|");
      if (!S.d) this.rememberReading();
      this.dRet = t;
      S.access = "available"; this.dFocused = false;
      const h = "#/" + S.r + this.qs({ ...this.scopeKeys(S.r), e: pr[0], l: pr[1] || null, lb: pr[2] || null });
      if (location.hash !== h) { location.hash = h; return; }
      this.apply(h);
      return;
    }
    else if (a === "cite-step") { this.stepSource(Number(arg)); return; }
    else if (a === "drawer-close") {
      this.ret = this.dRet || "main h1";
      const hh = this.closeDrawerHash();
      if (location.hash !== hh) { location.hash = hh; return; }
      this.apply(hh);
      return;
    }
    else if (a === "ex-tab") { S.ex.tab = arg; }
    else if (a === "ex-clear") { S.ex = { tab: "all", q: "", country: "", level: "", cycle: "", tier: "", saved: S.ex.saved, open: S.ex.open }; this.ret = "#ex-q"; }
    else if (a === "ex-filters") { S.ex.open = !S.ex.open; this.ret = S.ex.open ? "#ex-level" : '[data-a="ex-filters"]'; }
    else if (a === "detail") {
      const p = this.m.byProg[arg];
      if (!p) return;
      if (S.p !== arg) { S.p = arg; S.c = p.cycles.length === 1 ? p.cycles[0] : null; }
      this.previousList = S.r === "saved" ? "saved" : "explore";
      this.detailFrom = arg; // the list's own state, not the hash, says which card to return to (F-04)
      this.go(this.hashFor("detail"));
    }
    else if (a === "detail-back") { this.go(this.hashFor(this.detailFrom ? this.previousList : "explore")); }
    else if (a === "find-level") { S.ex.open = true; this.routeRet = "#ex-level"; this.go(this.hashFor("explore")); }
    else if (a === "suggest") {
      S.chat.input = (S.chat.input.trim() ? S.chat.input.trimEnd() + "\n" + arg : arg).slice(0, 1000);
      S.chat.prompt = null;
      this.ret = "#chat-input";
    }
    else if (a === "prefill") {
      if (arg === "eligibility" || arg === "documents") this.prefill(arg);
      else return;
    }
    else if (a === "scope-clear") { S.p = null; S.c = null; this.ret = S.chat.scopeOpen ? "#scope-p" : "#scope-toggle"; this.render(); this.setHash(); return; }
    else if (a === "scope-toggle") { S.chat.scopeOpen = !S.chat.scopeOpen; this.ret = S.chat.scopeOpen ? "#scope-p" : "#scope-toggle"; }
    else if (a === "new-chat") {
      S.nav = false; this.newChat();
      S.p = null; S.c = null; S.chat.scopeOpen = false; // a new conversation starts over every programme
      this.showChat("#chat-input");
    }
    else if (a === "new-reply") { const id = S.chat.newReply; S.chat.newReply = null; if (id != null) { this.anchorTurn = id; this.focusTurn = id; } }
    else if (a === "hist-reload") { void this.loadThreads(); return; }
    else if (a === "hist-thread") {
      // The conversation on the page keeps its excerpts; reading it again would lose them.
      if (arg === S.chat.threadId && S.chat.turns.length) { S.nav = false; this.go(this.hashFor("chat")); return; }
      void this.openThread(arg); return;
    }
    else if (a === "hist-delete") { S.chat.server.confirmDelete = arg; this.ret = '[data-a="hist-delete-yes"]'; }
    else if (a === "hist-delete-no") { S.chat.server.confirmDelete = null; this.ret = `[data-a="hist-delete"][data-arg="${arg}"]`; }
    else if (a === "hist-delete-yes") { void this.deleteThread(arg); return; }
    else if (a === "hist-clear") { S.chat.server.confirmClear = true; this.ret = '[data-a="hist-clear-yes"]'; }
    else if (a === "hist-clear-no") { S.chat.server.confirmClear = false; this.ret = '[data-a="hist-clear"]'; }
    else if (a === "hist-clear-yes") {
      if (this.storedHistory) { void this.clearHistory(); return; }
      S.chat.server.confirmClear = false;
      S.chat.turns = []; S.chat.past = []; S.chat.newReply = null; this.ret = ".hist h2";
    }
    else if (a === "signin") { void this.signIn(); return; }
    else if (a === "signout") { void this.signOut(); return; }
    else if (a === "acct-toggle") { S.acct.open = !S.acct.open; S.acct.confirmDelete = false; if (S.acct.open) this.ret = ".acct-menu button"; }
    else if (a === "acct-delete") { S.acct.confirmDelete = true; this.ret = '[data-a="acct-delete-no"]'; }
    else if (a === "acct-delete-no") { S.acct.confirmDelete = false; this.ret = '[data-a="acct-delete"]'; }
    else if (a === "acct-delete-yes") { void this.deleteAccount(); return; }
    else if (a === "invite-close") { const pid = S.saveInvite; S.saveInvite = null; this.ret = pid ? `[data-a="ex-save"][data-arg="${pid}"]` : null; }
    else if (a === "hist-past") { this.openPast(arg); }
    else if (a === "copy") { this.copy(arg, false); return; }
    else if (a === "copy-src") { this.copy(arg, true); return; }
    else if (a === "ex-save") { if (this.m.byProg[arg]) void this.toggleSaved(arg); return; }
    else if (a === "ask") {
      // Keep a cycle the learner already chose for this programme (F-03); never guess one among several.
      const p = this.m.byProg[arg];
      if (!p) return;
      const kept = S.p === arg && S.c && this.m.byCycle[S.c]?.pid === arg ? S.c : null;
      S.p = arg; S.c = kept ?? (p.cycles.length === 1 ? p.cycles[0] : null);
      this.go(this.hashFor("chat"));
    }
    else if (a === "pick-cycle") { S.c = arg; this.go(this.hashFor(S.r)); }
    else if (a === "clarify") { const x = arg.split("|"); this.clarify(x[0], x[1]); return; }
    else if (a === "retry") { this.retry(S.chat.turns.find((u) => String(u.id) === arg)); return; }
    else if (a === "check-reset") { if (S.c) delete S.checks[S.c]; }
    else if (a === "open-source") { S.s = arg; this.go(this.hashFor("source")); }
    else if (a === "reg-page") { S.reg.page = Number(arg); }
    else if (a === "ap-commit") {
      const d = this.m.byDoc[S.s], A = S.ap;
      A.record = A.decision + " · " + d.id + " · " + d.pid + " · " + this.m.cycleOf(d) + " · " + (A.role || "Chưa chọn vai trò") + " · " + A.reason.trim();
      A.confirm = false; A.reason = ""; this.ret = "#ap-reason";
    }
    else if (a === "ap-cancel") { S.ap.confirm = false; this.ret = "form[data-form=approval] button[type=submit]"; }
    else return;
    this.render();
  };

  field = (ev: { target: EventTarget | null }) => {
    const t = ev.target as HTMLInputElement, f = t.dataset?.f;
    if (!f) return;
    const S = this.S, v = t.value;
    if (f === "chat-input") { S.chat.input = v; if (S.chat.prompt && v !== PROMPT_TEXT[S.chat.prompt].q) S.chat.prompt = null; }
    else if (f === "ap-reason") { S.ap.reason = v; S.ap.confirm = false; }
    else if (f === "scope-p") {
      S.p = v || null;
      const p = this.m.byProg[v];
      S.c = p && p.cycles.length === 1 ? p.cycles[0] : null;
      this.ret = "#scope-p"; this.focusMain = false;
      this.render(); this.setHash();
      return;
    }
    else if (f === "scope-c") {
      S.c = v || null;
      // F01: a complete scope closes the picker in a conversation, so the composer stays put.
      if (S.c && S.chat.turns.length) { S.chat.scopeOpen = false; this.ret = "#chat-input"; } else this.ret = "#scope-c";
      this.render(); this.setHash(); return;
    }
    else if (f === "check") {
      if (!S.c) return;
      const m = (S.checks[S.c] = S.checks[S.c] || {}), i = t.dataset.i as string;
      if (t.checked) m[i] = true; else delete m[i];
    }
    else if (f === "dr-access") S.access = v;
    else if (f === "ap-role") { S.ap.role = v; S.ap.confirm = false; }
    else if (f === "ap-decision") { S.ap.decision = v; S.ap.confirm = false; }
    else if (f.startsWith("ex-")) (S.ex as unknown as Record<string, string>)[f.slice(3)] = v;
    else if (f.startsWith("reg-")) { (S.reg as unknown as Record<string, string>)[f.slice(4)] = v; S.reg.page = 1; }
    this.render();
  };

  submit = (ev: { target: EventTarget | null; preventDefault(): void }) => {
    ev.preventDefault();
    const S = this.S, f = (ev.target as HTMLFormElement).dataset?.form;
    if (f === "chat") this.sendComposer();
    if (f === "approval" && S.ap.reason.trim().length >= 10) { S.ap.confirm = true; this.ret = '[data-a="ap-commit"]'; this.render(); }
  };

  keydown = (ev: KeyboardEvent) => {
    const target = ev.target as HTMLElement;
    if (target.id === "chat-input" && ev.key === "Enter" && !ev.shiftKey && !ev.isComposing && ev.keyCode !== 229) {
      ev.preventDefault(); this.sendComposer(); return;
    }
    if (ev.key === "Escape" && this.S.chat.scopeOpen && !this.topDialog() && target.closest(".composer")) {
      this.S.chat.scopeOpen = false;
      this.ret = "#scope-toggle";
      this.render();
      return;
    }
    if (ev.key === "Escape" && this.splitSource && !this.topDialog() && !this.S.acct.open) {
      document.getElementById("dr-close")?.click();
      return;
    }
    if ((ev.key === "ArrowLeft" || ev.key === "ArrowRight") && target.closest(".drawer.evidence")) { this.stepSource(ev.key === "ArrowLeft" ? -1 : 1); return; }
    const dlg = this.topDialog();
    if (!dlg && ev.key === "Escape" && (this.S.acct.open || this.S.saveInvite)) {
      if (this.S.acct.open) { this.S.acct.open = false; this.S.acct.confirmDelete = false; this.ret = '[data-a="acct-toggle"]'; }
      else { const pid = this.S.saveInvite; this.S.saveInvite = null; this.ret = `[data-a="ex-save"][data-arg="${pid}"]`; }
      this.render();
      return;
    }
    if (!dlg) return;
    if (ev.key === "Escape") {
      ev.preventDefault();
      (dlg.querySelector('[data-a="drawer-close"],[data-a="help-close"],[data-a="nav-close"]') as HTMLElement | null)?.click();
      return;
    }
    if (ev.key === "Tab") {
      const els = Array.from(dlg.querySelectorAll<HTMLElement>("a[href],button:not([disabled]),select:not([disabled]),textarea,input:not([disabled])")).filter((x) => x.getClientRects().length);
      if (!els.length) return;
      const first = els[0], last = els[els.length - 1], cur = document.activeElement;
      if (ev.shiftKey && cur === first) { ev.preventDefault(); last.focus(); }
      else if (!ev.shiftKey && cur === last) { ev.preventDefault(); first.focus(); }
      else if (!dlg.contains(cur)) { ev.preventDefault(); first.focus(); }
    }
  };
}

/** F02: whether the reader is at the end of the conversation (the scroller is the conversation pane
 *  when it scrolls on its own, otherwise the page). */
function readerAtEnd() {
  const el = document.querySelector<HTMLElement>(".conversation");
  if (el && el.scrollHeight > el.clientHeight + 1 && getComputedStyle(el).overflowY !== "visible") {
    return el.scrollHeight - el.scrollTop - el.clientHeight < 96;
  }
  const doc = document.scrollingElement || document.documentElement;
  return doc.scrollHeight - window.scrollY - window.innerHeight < 96;
}

/** F02: brings the start of a turn to the top of its scroller (pane or page). */
function showTurnStart(id: number) {
  document.querySelector(`.turn[data-t="${id}"]`)?.scrollIntoView({ block: "start" });
}
