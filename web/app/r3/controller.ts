// Session state and interaction rules of R3 (INTERACTION_SPEC_R3.md), ported from the prototype.
// The URL hash keeps the shared context (p, c, s, e, l, lb), so any state can be linked and
// reloaded. Nothing is persisted; only `ask` leaves the browser, through the /api/ask BFF.
import { askBackend, type AskOutcome } from "@/lib/r3/ask-client.mjs";
import { DEFAULT_ROUTE, PROMPT_TEXT, ROUTES, SYN, type Model, type PromptKind, type Turn, type TurnCtx } from "@/lib/r3/model";

export const API_SOURCE = "API";
const NAV_OPENER = '[data-a="nav-open"]';
type FocusTarget = HTMLElement | string | null;

export type State = {
  r: string; p: string | null; c: string | null; s: string;
  d: { src: string; loc: string | null; lb: string } | null;
  nav: boolean; help: boolean; hist: boolean; collapsed: boolean; access: string;
  ex: { tab: string; q: string; country: string; level: string; cycle: string; tier: string; saved: string[]; open: boolean };
  /** `past` holds earlier conversations of this page only: nothing is stored, a reload clears it. */
  /** `prompt`: the suggestion that filled the composer, while its text is unedited (F-02, F-06). */
  chat: { turns: Turn[]; input: string; pending: boolean; prompt: PromptKind | null; menu: number | null; past: { id: number; turns: Turn[] }[] };
  /** One short status line (copy result), read by a polite live region. */
  note: string;
  checks: Record<string, Record<string, boolean>>;
  reg: { q: string; pid: string; cycle: string; tier: string; type: string; adm: string; page: number };
  ap: { role: string; decision: string; reason: string; confirm: boolean; record: string };
};

export class Controller {
  S: State;
  private uid = 1;
  private started = false;
  private focusMain = false;
  private ret: FocusTarget = null;
  private dRet: FocusTarget = null;
  private helpRet: FocusTarget = null;
  private histRet: FocusTarget = null;
  /** Explore keeps its list position while a learner reads a detail page. */
  private exY = 0;
  private restoreY: number | null = null;
  private routeRet: string | null = null;
  private retFallback: string | null = null;
  /** Programme whose card opened the current detail page; null when it was opened by a link. */
  private detailFrom: string | null = null;
  private noteTimer: ReturnType<typeof setTimeout> | null = null;
  private stFocused = false;
  private focusTurn: number | null = null;
  private hFocused = false;
  private dFocused = false;
  private nFocused = false;
  /** Set by the React wrapper; bumps the render counter. */
  render: () => void = () => {};

  constructor(private m: Model, readonly canAdmin: boolean) {
    this.S = {
      r: DEFAULT_ROUTE, p: null, c: null, s: m.D.ui.defaultSource, d: null, nav: false, help: false, hist: false, collapsed: false, access: "available",
      ex: { tab: "all", q: "", country: "", level: "", cycle: "", tier: "", saved: [], open: false },
      chat: { turns: [], input: "", pending: false, prompt: null, menu: null, past: [] },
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
    return Boolean(SYN[src] || this.m.byDoc[src]);
  }
  apply(hash: string) {
    const S = this.S, m = /^#\/([a-z]+)(?:\?(.*))?$/.exec(hash || "") || [];
    let r = ROUTES[m[1]] ? m[1] : DEFAULT_ROUTE;
    if (ROUTES[r].admin && !this.canAdmin) r = DEFAULT_ROUTE; // the admin shell is server-authorised
    const q = Object.create(null) as Record<string, string>;
    (m[2] || "").split("&").forEach((kv) => {
      const i = kv.indexOf("=");
      if (i <= 0) return;
      try { q[kv.slice(0, i)] = decodeURIComponent(kv.slice(i + 1)); } catch { /* malformed link: ignored */ }
    });
    const prevR = S.r, wasD = !!S.d, wasNav = S.nav, wasHelp = S.help, wasHist = S.hist;
    S.r = r;
    if (!ROUTES[r].admin) {
      S.p = this.m.byProg[q.p] ? q.p : null;
      S.c = this.m.byCycle[q.c] && this.m.byCycle[q.c].pid === S.p ? q.c : null;
    } else if (q.s && this.m.byDoc[q.s]) { S.s = q.s; }
    if (r === "detail" && !S.p) r = S.r = "explore"; // a detail link without a known programme
    S.d = q.e && this.knownSource(q.e, q.l || null) ? { src: q.e, loc: q.l || null, lb: q.lb || "" } : null;
    S.nav = false; S.help = false; S.hist = false; S.chat.menu = null;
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
      else if (wasHist) this.ret = this.histRet;
    }
    this.render();
  }
  private closeDrawerHash() { return "#/" + this.S.r + this.qs(this.scopeKeys(this.S.r)); }

  mount() {
    this.apply(location.hash || "#/" + DEFAULT_ROUTE);
    this.started = true;
  }

  /* Focus, in order: a newly opened dialog; a route's heading; an explicit return target; an in-page result. */
  afterRender() {
    const S = this.S, R = ROUTES[S.r];
    document.title = R.t + " · ScholarLens HUST";
    document.body.classList.toggle("modal-open", !!(S.d || S.help || S.nav || S.hist));
    const opening = S.help && !this.hFocused ? "hp-close" : S.d && !this.dFocused ? "dr-close" : S.hist && !this.stFocused ? "hist-close" : S.nav && !this.nFocused ? "nav-close" : null;
    this.hFocused = S.help; this.dFocused = !!S.d; this.nFocused = S.nav; this.stFocused = S.hist;
    if (opening) {
      this.ret = null; this.focusMain = false;
      document.getElementById(opening)?.focus();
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

  /* Chat: scope is frozen per turn, and only the question is sent to the backend. */
  private addTurn(turn: Omit<Turn, "id">) {
    const t = { ...turn, id: this.uid++ } as Turn;
    this.S.chat.turns.push(t);
    return t;
  }
  private fromOutcome(ctx: TurnCtx, out: AskOutcome, retryOf: number | null) {
    if (out.kind === "error") return this.addTurn({ ctx, retryOf, state: "ERROR", err: out } as Omit<Turn, "id">);
    const state = out.answer.action === "CLARIFY" ? "BACKEND_CLARIFY" : out.answer.action;
    return this.addTurn({ ctx, retryOf, state, api: out.answer } as Omit<Turn, "id">);
  }
  private async send(ctx: TurnCtx, retryOf: number | null, opener?: string) {
    const c = this.S.chat;
    const focusAtSend = document.activeElement;
    c.pending = true; this.render();
    const out = await askBackend(ctx.q);
    const a = document.activeElement as HTMLElement | null;
    const t = this.fromOutcome(ctx, out, retryOf);
    if (retryOf != null) {
      const failed = c.turns.find((x) => x.id === retryOf);
      if (failed) failed.retried = true;
    }
    c.pending = false;
    // The result takes focus unless the user moved elsewhere during the request. Some browsers do
    // not focus a clicked button, so "has not moved" is compared with the focus at send time.
    if (opener && (a === document.body || a === focusAtSend || a?.dataset?.a === opener)) this.focusTurn = t.id;
    this.render();
  }
  ask(q: string, cat?: string) {
    const S = this.S, c = S.chat;
    if (!q.trim() || c.pending) return;
    c.input = "";
    const ctx = this.m.makeCtx(q, S.p, S.c, cat);
    if (!ctx.pid || !ctx.cid) {
      // Never guessed and never sent: R3 asks for the programme or cycle first.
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
    if (!t || !("api" in t)) return;
    const a = t.api;
    let text = a.answer ?? "";
    if (withSources && a.citations.length) {
      text += "\n\nNguồn (dữ liệu tổng hợp của backend STAGING, không phải nguồn HUST):\n" + a.citations.map((c) => c.label + ": " + c.source_label).join("\n");
    }
    const clip = typeof navigator !== "undefined" ? navigator.clipboard : undefined;
    if (!clip?.writeText) { this.setNote("Trình duyệt không cho phép sao chép tự động."); return; }
    clip.writeText(text).then(() => this.setNote("Đã sao chép câu trả lời."), () => this.setNote("Không sao chép được: trình duyệt đã chặn quyền sao chép."));
  }
  /** Starts an empty conversation. The current one stays in this page's history until a reload. */
  private newChat() {
    const c = this.S.chat;
    if (c.pending) return;
    if (c.turns.length) c.past.unshift({ id: this.uid++, turns: c.turns });
    c.turns = []; c.input = ""; c.prompt = null; c.menu = null;
    this.ret = "#chat-input";
  }
  private openPast(id: string) {
    const c = this.S.chat, i = c.past.findIndex((x) => String(x.id) === id);
    if (i < 0 || c.pending) return;
    const [chosen] = c.past.splice(i, 1);
    if (c.turns.length) c.past.unshift({ id: this.uid++, turns: c.turns });
    c.turns = chosen.turns; c.menu = null;
    this.S.hist = false;
    const last = chosen.turns[chosen.turns.length - 1];
    this.ret = last ? `.turn[data-t="${last.id}"]` : "#chat-input";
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
    if (a === "nav") { S.nav = false; this.go(this.hashFor(arg)); }
    else if (a === "nav-open") { S.nav = true; }
    else if (a === "nav-close") { S.nav = false; this.ret = NAV_OPENER; }
    else if (a === "collapse") { S.collapsed = !S.collapsed; this.ret = S.collapsed ? ".expand-btn" : '.sidebar [data-a="collapse"]'; }
    else if (a === "help") { this.helpRet = t; S.help = true; }
    else if (a === "help-close") { S.help = false; this.ret = this.helpRet; }
    else if (a === "cite") {
      const pr = arg.split("|");
      if (!S.d) this.dRet = t;
      S.access = "available"; this.dFocused = false;
      const h = "#/" + S.r + this.qs({ ...this.scopeKeys(S.r), e: pr[0], l: pr[1] || null, lb: pr[2] || null });
      if (location.hash !== h) { location.hash = h; return; }
      this.apply(h);
      return;
    }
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
      this.detailFrom = arg; // the list's own state, not the hash, says which card to return to (F-04)
      this.go(this.hashFor("detail"));
    }
    else if (a === "detail-back") { this.go(this.hashFor("explore")); }
    else if (a === "find-level") { S.ex.open = true; this.routeRet = "#ex-level"; this.go(this.hashFor("explore")); }
    else if (a === "prefill") {
      if (arg === "eligibility" || arg === "compare") this.prefill(arg);
      else return;
    }
    else if (a === "scope-clear") { S.p = null; S.c = null; this.ret = "#scope-p"; this.render(); this.setHash(); return; }
    else if (a === "new-chat") { this.newChat(); }
    else if (a === "hist-open") { this.histRet = t; S.hist = true; }
    else if (a === "hist-close") { S.hist = false; this.ret = this.histRet; }
    else if (a === "hist-past") { this.openPast(arg); }
    else if (a === "hist-turn") { S.hist = false; this.ret = `.turn[data-t="${arg}"]`; }
    else if (a === "copy") { this.copy(arg, false); return; }
    else if (a === "copy-src") { S.chat.menu = null; this.ret = `[data-a="more"][data-arg="${arg}"]`; this.copy(arg, true); return; }
    else if (a === "more") { const n = Number(arg); S.chat.menu = S.chat.menu === n ? null : n; if (S.chat.menu != null) this.ret = `#more-${n} button`; }
    else if (a === "ex-save") { const i = S.ex.saved.indexOf(arg); if (i < 0) S.ex.saved.push(arg); else S.ex.saved.splice(i, 1); }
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
    else if (a === "sample") { const sp = arg.split("|"); this.ask(sp[1], sp[0]); return; }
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
    else if (f === "scope-c") { S.c = v || null; this.ret = "#scope-c"; this.render(); this.setHash(); return; }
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
    const dlg = this.topDialog();
    if (!dlg && ev.key === "Escape" && this.S.chat.menu != null) {
      const n = this.S.chat.menu;
      this.S.chat.menu = null; this.ret = `[data-a="more"][data-arg="${n}"]`; this.render();
      return;
    }
    if (!dlg) return;
    if (ev.key === "Escape") {
      ev.preventDefault();
      (dlg.querySelector('[data-a="drawer-close"],[data-a="help-close"],[data-a="hist-close"],[data-a="nav-close"]') as HTMLElement | null)?.click();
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
