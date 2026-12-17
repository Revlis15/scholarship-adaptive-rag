import type { ReactNode } from "react";
import { INLINE_CITATION, type ApiAnswer, type ApiFailure } from "@/lib/r3/ask-client.mjs";
import { ALL_DATA_HINT, ANSWER_LABEL_TEXT, CAT, ERRORS, REASONS, chatBackend, citeArg, composerSentTo, promptHint, refText, scopeNote, scopeReachesBackend, scopeWords, type ChatBackend, type Turn } from "@/lib/r3/model";
import { provenanceOf } from "@/lib/chat/provenance.mjs";
import { API_SOURCE } from "./controller";
import type { ViewProps } from "./Learner";
import { Btn, Ic, Tag, TierTag } from "./ui";

/** One line of backend text with its inline [E…] markers as buttons. A marker repeated right after
 *  itself (only spaces between) is shown once; unknown labels stay plain text. */
function Inline({ text, t, labels }: { text: string; t: Turn; labels: Set<string> }) {
  const out: ReactNode[] = [];
  let last: string | null = null;
  text.split(INLINE_CITATION).forEach((part, i) => {
    const m = /^\[(E\d+)\]$/.exec(part);
    if (m && labels.has(m[1])) {
      if (last === m[1]) return;
      last = m[1];
      out.push(<Btn key={i} a="cite" arg={`${API_SOURCE}|${t.id}|${m[1]}`} cls="cite" aria-label={"Mở trích dẫn " + m[1]}>{m[1]}</Btn>);
      return;
    }
    if (part.trim()) last = null;
    if (part) out.push(<span key={i}>{part}</span>);
  });
  return <>{out}</>;
}

const BULLET = /^\s*[-*•]\s+/, NUMBERED = /^\s*\d+[.)]\s+/;
const TABLE_ROW = /^\s*\|.*\|\s*$/, TABLE_RULE = /^\s*\|?(\s*:?-{3,}:?\s*\|)+\s*:?-*:?\s*\|?\s*$/;
const cells = (row: string) => row.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());

/** Paragraphs and real lists from plain answer text. Only backend citations become buttons: a
 *  provider answer has no citation labels, so any "[E1]" it writes stays plain text. Markdown
 *  emphasis markers from a model are dropped for reading; the words are never changed or cut. */
function AnswerText({ t, text, labels }: { t: Turn; text: string; labels: Set<string> }) {
  const blocks: { kind: "p" | "ul" | "ol" | "table"; lines: string[] }[] = [];
  // F09: model markdown (bold, headings, tables) is shown as structure, never as raw markers; all of
  // it stays React text, so nothing from the model becomes HTML.
  const plain = text.replace(/\*\*([^*\n]+)\*\*/g, "$1").replace(/^#{1,6}\s+/gm, "");
  for (const raw of plain.split(/\r?\n/)) {
    if (!raw.trim()) { blocks.push({ kind: "p", lines: [] }); continue; }
    if (TABLE_ROW.test(raw)) {
      if (TABLE_RULE.test(raw)) continue;
      const prev = blocks[blocks.length - 1];
      if (prev && prev.kind === "table") prev.lines.push(raw); else blocks.push({ kind: "table", lines: [raw] });
      continue;
    }
    const kind = BULLET.test(raw) ? "ul" : NUMBERED.test(raw) ? "ol" : "p";
    const line = kind === "ul" ? raw.replace(BULLET, "") : kind === "ol" ? raw.replace(NUMBERED, "") : raw;
    const prev = blocks[blocks.length - 1];
    if (prev && prev.kind === kind && (kind !== "p" || prev.lines.length)) prev.lines.push(line);
    else blocks.push({ kind, lines: [line] });
  }
  return (
    <div className="answer">
      {blocks.filter((b) => b.lines.length).map((b, i) => {
        if (b.kind === "p") return <p key={i}>{b.lines.map((l, j) => <span key={j}>{j > 0 && <br />}<Inline text={l} t={t} labels={labels} /></span>)}</p>;
        if (b.kind === "table") {
          const rows = b.lines.map(cells);
          return (
            <div className="answer-table" key={i}>
              <table>
                <thead><tr>{rows[0].map((c, j) => <th key={j} scope="col"><Inline text={c} t={t} labels={labels} /></th>)}</tr></thead>
                <tbody>{rows.slice(1).map((r, k) => <tr key={k}>{r.map((c, j) => <td key={j}><Inline text={c} t={t} labels={labels} /></td>)}</tr>)}</tbody>
              </table>
            </div>
          );
        }
        const items = b.lines.map((l, j) => <li key={j}><Inline text={l} t={t} labels={labels} /></li>);
        return b.kind === "ul" ? <ul key={i}>{items}</ul> : <ol key={i}>{items}</ol>;
      })}
    </div>
  );
}

/** Test-mode labels that mark an answer as not a real one (A1): synthetic data or a test double. */
const TRIAL = ["SYNTHETIC_ONLY", "TEST_DOUBLE"];
const isTrial = (labels: readonly string[]) => labels.some((l) => TRIAL.includes(l));

/** A1: the technical labels as one badge, "Chế độ thử nghiệm", whose explanation opens with a
 *  click, a tap or Enter/Space (native <details>). Every label stays listed with its code, so a
 *  synthetic or test-double answer is always recognisable (API answers and, C7, direct answers of
 *  the synthetic test double); answers without such labels get no badge. */
function TrialBadge({ labels }: { labels: readonly string[] }) {
  if (!isTrial(labels)) return null;
  return (
    <details className="trial">
      <summary><Ic n="flask" /><span>Chế độ thử nghiệm</span><Ic n="chev" /></summary>
      <div className="trial-body">
        <p>{labels.includes("SYNTHETIC_ONLY") ? "Câu trả lời này đến từ dữ liệu tổng hợp, không phải từ nguồn HUST của phạm vi đã chọn." : "Câu trả lời này đến từ môi trường thử nghiệm."}</p>
        <ul>{labels.map((l) => <li key={l}><code>{l}</code> {ANSWER_LABEL_TEXT[l] ?? ""}</li>)}</ul>
      </div>
    </details>
  );
}

/** Pointers computed from the HUST metadata in the browser. Neither the backend nor the AI produced them. */
function HustPointers({ t, m }: { t: Turn; m: ViewProps["m"] }) {
  const cite = t.ctx.cite;
  if (!cite || !cite.refs.length || !t.ctx.cat) return null;
  return (
    <div className="notice neutral hust-pointers">
      <strong>Nơi đọc về {CAT[t.ctx.cat].toLowerCase()} trong nguồn HUST</strong>
      <span className="stamp">Tra từ metadata snapshot của ScholarLens, không do backend hay AI tạo. Nội dung yêu cầu chưa được trích; hãy mở nguồn để đọc nguyên văn.</span>
      <ul>
        {cite.refs.map((r, i) => {
          const lb = "N" + (i + 1), d = m.byDoc[r.src];
          return (
            <li className="ref-line" key={i}>
              <Btn a="cite" arg={citeArg(r, lb)} cls="cite" aria-label={"Mở nguồn HUST " + lb + ": " + refText(r)}>{lb}</Btn>
              {d && <TierTag t={d.tier} />}
              <span className="mono">{refText(r)}</span>
              {r.sub && <Tag cls="neutral">{r.sub}</Tag>}
              {cite.partial && <Tag cls="neutral">Một phần</Tag>}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function Diagnostics({ api }: { api: ApiAnswer }) {
  return (
    <details>
      <summary>Chẩn đoán kỹ thuật (dev)</summary>
      <pre className="diag">{JSON.stringify({ trace_id: api.trace_id, build_id: api.build_id, ...api.diagnostics }, null, 2)}</pre>
    </details>
  );
}

/** Copy, plus one "…" menu for what is rarely needed. */
function Actions({ t, ctl }: ViewProps & { t: Turn }) {
  const open = ctl.S.chat.menu === t.id;
  const hasText = ("api" in t && !!t.api.answer) || "gen" in t;
  return (
    <div className="a-actions">
      {hasText && <Btn a="copy" arg={t.id} cls="btn small">Sao chép</Btn>}
      <div className="more">
        <Btn a="more" arg={t.id} cls="btn small" aria-label="Thao tác khác" aria-expanded={open} aria-controls={"more-" + t.id}>···</Btn>
        {open && (
          <div className="more-menu" id={"more-" + t.id}>
            {hasText && "api" in t && t.api.citations.length > 0 && <Btn a="copy-src" arg={t.id} cls="more-item">Sao chép kèm danh sách nguồn</Btn>}
            <Btn a="help" arg="answer" cls="more-item">Cách đọc trạng thái và nguồn</Btn>
          </div>
        )}
      </div>
    </div>
  );
}

function ErrorBody({ t, err }: { t: Turn; err: ApiFailure }) {
  return (
    <div className="a err">
      <div className="a-head"><strong>ScholarLens</strong><Tag>API ERROR · Lỗi hệ thống</Tag></div>
      <p>{ERRORS[err.code] ?? "Dịch vụ tạm thời chưa sẵn sàng."} Đây là lỗi hệ thống, không phải thiếu bằng chứng.{err.code !== "UNAUTHENTICATED" && " Câu hỏi của bạn vẫn được giữ."}</p>
      <span className="mono">{err.code}{err.traceId ? " · trace " + err.traceId : ""}</span>
      {err.code === "UNAUTHENTICATED" && <Btn a="signin" cls="btn">Đăng nhập lại</Btn>}
      {t.retried
        ? <p className="stamp">Đã thử lại câu hỏi này ở lượt bên dưới.</p>
        : <div className="actions"><Btn a="retry" arg={t.id} cls="btn primary" aria-label={"Thử lại câu hỏi đã gửi lúc phạm vi là " + t.ctx.pid}>Thử lại</Btn></div>}
    </div>
  );
}

/** v1.2: an answer generated by the chat provider. Labelled experimental, no citations of its own;
 *  the HUST pointers below it come from the metadata, separately. */
function GeminiBody({ t, ctl, m }: ViewProps & { t: Extract<Turn, { state: "GEMINI" }> }) {
  const signedIn = ctl.opts.signedIn;
  if (t.gen.provider === "adaptive-rag") {
    // Phase 8: a RAG answer reopened from the stored history (text and cited sources only).
    const sources = t.gen.sources ?? [];
    return (
      <div className="a">
        <div className="a-head"><strong>ScholarLens</strong><Tag>RAG · Đã lưu</Tag></div>
        <AnswerText t={t} text={t.gen.answer} labels={new Set()} />
        {sources.length > 0 && (
          <div className="sources">
            <h3 className="sources-title">Nguồn đã trích khi trả lời</h3>
            <ul>{sources.map((s) => <li className="ref-line" key={s.label}><span className="mono">{s.label} · {s.source}</span></li>)}</ul>
          </div>
        )}
        <div className="provenance"><p className="stamp">Câu trả lời RAG đã lưu trong lịch sử; mở lại không tải lại vị trí trích dẫn chi tiết.</p></div>
        <HustPointers t={t} m={m} />
        <Actions t={t} ctl={ctl} m={m} />
      </div>
    );
  }
  // C7: the provenance of the provider that answered (server-verified live, stored on reopen).
  const p = provenanceOf(t.gen.provider);
  const model = p.vendor && t.gen.model ? " (" + t.gen.model + ")" : "";
  const tag = t.gen.provider === "gemini" ? <Tag cls="gemini">GEMINI · Thử nghiệm</Tag>
    : t.gen.provider === "openai" ? <Tag>OPENAI · Thử nghiệm</Tag>
      : p.trial ? <Tag cls="neutral">SYNTHETIC · Bộ thử nghiệm</Tag>
        : <Tag cls="neutral">AI · Chưa rõ nguồn tạo</Tag>;
  const by = p.vendor
    ? "Do " + p.vendor + model + " tạo ở chế độ thử nghiệm, không có trích dẫn và có thể sai. Hãy kiểm tra điều kiện, hạn nộp và mức tài trợ trong nguồn chính thức."
    : p.trial
      ? "Câu trả lời mẫu của bộ thử nghiệm tổng hợp (synthetic-double), không phải mô hình AI thật và không dựa trên nguồn HUST."
      : "Không xác định được dịch vụ đã tạo câu trả lời này. Hãy coi nó là chưa kiểm chứng và kiểm tra trong nguồn chính thức.";
  return (
    <div className="a">
      <div className="a-head"><strong>ScholarLens</strong><span className="a-tags">{tag}<TrialBadge labels={t.gen.labels} /></span></div>
      <AnswerText t={t} text={t.gen.answer} labels={new Set()} />
      {t.gen.truncated && <p className="stamp">Câu trả lời đã bị cắt vì vượt giới hạn độ dài.</p>}
      <div className="provenance">
        <div className="tags"><Tag cls="neutral">CHƯA ĐỐI CHIẾU NGUỒN HUST</Tag></div>
        <p className="stamp">{by}</p>
        {signedIn && !t.gen.saved && <p className="stamp">Lượt này chưa được lưu vào lịch sử tài khoản.</p>}
      </div>
      <HustPointers t={t} m={m} />
      <Actions t={t} ctl={ctl} m={m} />
    </div>
  );
}

function TurnView({ t, ctl, m, showDiagnostics, backend }: ViewProps & { t: Turn; showDiagnostics: boolean; backend: ChatBackend }) {
  const scope = m.scopeLabel(t.ctx.pid, t.ctx.cid);
  const sent = t.state !== "CLARIFY";
  let body: ReactNode;
  if (t.state === "GEMINI") {
    body = <GeminiBody t={t} ctl={ctl} m={m} />;
  } else if (t.state === "CLARIFY" && t.need === "programme") {
    body = (
      <div className="a">
        <div className="a-head"><strong>ScholarLens</strong><Tag>CLARIFY · Cần làm rõ</Tag></div>
        <p>Bạn muốn hỏi chương trình nào? Chọn ở ô “{scopeWords(backend).label}”, hoặc tìm trong Khám phá. Không có quy tắc chung cho mọi chương trình.</p>
        <div className="actions"><Btn a="nav" arg="explore">Mở Khám phá</Btn></div>
      </div>
    );
  } else if (t.state === "CLARIFY") {
    const p = m.byProg[t.ctx.pid as string];
    body = (
      <div className="a">
        <div className="a-head"><strong>ScholarLens</strong><Tag>CLARIFY · Cần làm rõ</Tag></div>
        <p>Chương trình này có {p.cycles.length} chu kỳ trong nguồn. Bạn muốn hỏi chu kỳ nào?</p>
        <div className="actions">{p.cycles.map((id) => <Btn key={id} a="clarify" arg={t.id + "|" + id}>{m.byCycle[id].label}</Btn>)}</div>
        <small className="stamp">Chỉ cần chọn chu kỳ. Chương trình đã chọn được giữ nguyên. Câu hỏi chưa được gửi tới backend.</small>
      </div>
    );
  } else if (t.state === "ERROR") {
    body = <ErrorBody t={t} err={t.err} />;
  } else if (t.state === "ANSWER") {
    body = (
      <div className="a">
        <div className="a-head"><strong>ScholarLens</strong><span className="a-tags"><Tag>ANSWER · Có dẫn chứng</Tag><TrialBadge labels={t.api.labels} /></span></div>
        <AnswerText t={t} text={t.api.answer ?? ""} labels={new Set(t.api.citations.map((c) => c.label))} />
        <div className="sources">
          <h3 className="sources-title">Nguồn của câu trả lời</h3>
          <ul>
            {t.api.citations.map((c) => (
              <li className="ref-line" key={c.anchor.citation_id}>
                <Btn a="cite" arg={`${API_SOURCE}|${t.id}|${c.label}`} cls="cite" aria-label={"Mở trích dẫn " + c.label}>{c.label}</Btn>
                <span>{c.source_label} · {c.span_refs.length > 1 ? c.span_refs.length + " vị trí trong tài liệu" : "1 vị trí trong tài liệu"}</span>
              </li>
            ))}
          </ul>
        </div>
        <HustPointers t={t} m={m} />
        {showDiagnostics && <Diagnostics api={t.api} />}
        <Actions t={t} ctl={ctl} m={m} />
      </div>
    );
  } else {
    const code = t.api.reason_code;
    body = (
      <div className="a">
        <div className="a-head">
          <strong>ScholarLens</strong>
          <span className="a-tags">{t.state === "ABSTAIN" ? <Tag cls="neutral">ABSTAIN · Chưa đủ bằng chứng</Tag> : <Tag>CLARIFY · Cần làm rõ</Tag>}<TrialBadge labels={t.api.labels} /></span>
        </div>
        <h3>{t.api.labels.includes("SYNTHETIC_ONLY") ? "Backend chưa trả lời từ dữ liệu tổng hợp" : "Chưa trả lời từ các nguồn đã lập chỉ mục"}</h3>
        <p>{(code && REASONS[code]) || "Hệ thống không đưa ra câu trả lời."} Điều này không nói lên gì về quy định của HUST; hãy kiểm tra với đơn vị ban hành.</p>
        {code && <span className="mono">{code}</span>}
        <HustPointers t={t} m={m} />
        {showDiagnostics && <Diagnostics api={t.api} />}
        <Actions t={t} ctl={ctl} m={m} />
      </div>
    );
  }
  return (
    <div className="turn" tabIndex={-1} data-t={t.id}>
      <p className="q">{t.ctx.q}</p>
      <p className="stamp turn-scope">
        {scopeWords(backend).turn}: {t.ctx.pid ? scope : scopeWords(backend).none}
        {sent && t.ctx.pid && scopeReachesBackend(backend) && " · Gửi kèm mã chương trình để AI biết ngữ cảnh"}
        {t.retryOf != null && " · Thử lại lượt bị lỗi, giữ nguyên câu hỏi và phạm vi gốc"}
      </p>
      {body}
    </div>
  );
}

const SAMPLES: [string, string][] = [["eligibility", "Ai thuộc đối tượng của chương trình này?"], ["documents", "Hồ sơ của chương trình này nêu ở đâu?"], ["process", "Nộp hồ sơ theo hình thức nào?"], ["deadlines", "Mốc thời gian được nêu ở đâu?"], ["benefits", "Học bổng và quyền lợi được nêu ở đâu?"], ["credit", "Tín chỉ có được công nhận không?"]];

/** At most two follow-ups, only after a response in a full scope, never repeating the last topic. */
function FollowUps({ ctl }: Pick<ViewProps, "ctl">) {
  const S = ctl.S, last = S.chat.turns[S.chat.turns.length - 1];
  if (!last || S.chat.pending || !S.p || !S.c || !(last.state === "ANSWER" || last.state === "ABSTAIN" || last.state === "GEMINI")) return null;
  const picks = SAMPLES.filter((s) => s[0] !== last.ctx.cat).slice(0, 2);
  return (
    <div className="followups" role="group" aria-label="Hỏi tiếp">
      {picks.map((s) => <button key={s[0]} type="button" className="chip" data-a="sample" data-arg={s[0] + "|" + s[1]}>{s[1]}</button>)}
    </div>
  );
}

/** A2: the question scope as one line that opens into the two pickers. Default: every programme.
 *  The note says what the backend really does with it (only Gemini and the synthetic double get it). */
function ScopePicker({ ctl, m, backend }: Pick<ViewProps, "ctl" | "m"> & { backend: ChatBackend }) {
  const S = ctl.S, p = S.p ? m.byProg[S.p] : null, cycles = p ? p.cycles : [], open = S.chat.scopeOpen;
  const cycle = p && S.c ? m.byCycle[S.c]?.label : null;
  const w = scopeWords(backend);
  return (
    <section className={"scope-pick" + (open ? " open" : "")} aria-label={w.label}>
      <div className="scope-line">
        <span className="scope-label">{w.label}</span>
        <span className="scope-value">{p ? <>{cycle ? <span className="scope-cycle">{cycle}</span> : null}<strong>{p.name}</strong></> : <strong>{w.none}</strong>}</span>
        <span className="scope-acts">
          <Btn a="scope-toggle" cls="btn small ghost" id="scope-toggle" aria-expanded={open} aria-controls="scope-panel">{open ? "Xong" : p ? "Đổi" : "Chọn chương trình"}</Btn>
          {p && <Btn a="scope-clear" cls="btn small ghost scope-clear" aria-label={w.clear}>Bỏ</Btn>}
        </span>
      </div>
      {w.hint && <p className="scope-hint">{w.hint}</p>}
      {open && (
        <div id="scope-panel" className="scope-panel">
          <div className="scope-row">
            <label className="field">{w.hint ? w.label : "Chương trình đang hỏi"}
              <select data-f="scope-p" id="scope-p" value={S.p ?? ""} onChange={ctl.field}>
                <option value="">{w.none}</option>
                {m.D.programmes.map((x) => <option key={x.id} value={x.id}>{x.name} · {x.id}</option>)}
              </select>
            </label>
            <label className="field cycle-field">Kỳ tuyển
              <select data-f="scope-c" id="scope-c" value={S.c ?? ""} onChange={ctl.field} disabled={!p}>
                <option value="">Chưa chọn kỳ tuyển</option>
                {cycles.map((id) => <option key={id} value={id}>{m.byCycle[id].label}</option>)}
              </select>
            </label>
          </div>
          <p className="scope-note">{scopeNote(backend)}</p>
        </div>
      )}
    </section>
  );
}

const PROMPTS: [string, string, string][] = [
  ["find-level", "", "Tìm chương trình phù hợp với tôi"],
  ["prefill", "eligibility", "Tôi có đáp ứng điều kiện của chương trình này không?"],
  ["prefill", "documents", "Hồ sơ đăng ký gồm những gì?"],
];

export function Chat({ ctl, m, showDiagnostics, model }: ViewProps & { showDiagnostics: boolean; model: string | null }) {
  const c = ctl.S.chat, started = c.turns.length > 0 || c.pending;
  const provider = ctl.opts.mode === "provider";
  const backend = chatBackend(ctl.opts.mode, model);
  const help = composerSentTo(backend, model) + " " +
    (provider && ctl.opts.signedIn ? "Hội thoại được lưu vào tài khoản của bạn; xóa được trong Lịch sử." : "Hội thoại chỉ giữ trong trang này, mất khi tải lại trang.");
  const hint = promptHint(c.prompt, !!ctl.S.p, !!ctl.S.c, scopeReachesBackend(backend) ? "Chương trình đang hỏi" : scopeWords(backend).label);
  const unavailable = !!m.D.publicationPending;
  // Fixed slots keep the composer mounted between the landing and the conversation, so focus stays.
  return (
    <div className={"chat" + (started ? " started" : " landing")}>
      {started ? (
        <header className="chat-bar">
          <h1 tabIndex={-1}>Chat AI</h1>
          <div className="actions">
            <Btn a="hist-open" cls="btn ghost" aria-haspopup="dialog"><Ic n="clock" />Lịch sử</Btn>
            <Btn a="new-chat" cls="btn" disabled={c.pending}>+ Chat mới</Btn>
          </div>
        </header>
      ) : (
        <header className="hero">
          <h1 tabIndex={-1}>Tìm học bổng và chương trình trao đổi quốc tế</h1>
          <p>Dành cho sinh viên Bách khoa Hà Nội: khám phá các chương trình do HUST công bố và hỏi AI, kèm nguồn để tự kiểm tra.</p>
          {(c.past.length > 0 || (provider && ctl.opts.signedIn)) && <Btn a="hist-open" cls="btn ghost hero-hist" aria-haspopup="dialog"><Ic n="clock" />{c.past.length > 0 ? "Lịch sử (" + c.past.length + ")" : "Lịch sử"}</Btn>}
        </header>
      )}
      {started ? <ScopePicker ctl={ctl} m={m} backend={backend} /> : null}
      {started ? (
        <section className="conversation" aria-label="Hội thoại">
          <div aria-live="polite">
            {c.turns.map((t) => <TurnView key={t.id} t={t} ctl={ctl} m={m} showDiagnostics={showDiagnostics} backend={backend} />)}
            {c.pending && (
              <div className="turn pending-turn">
                <p className="q">{c.pendingQ}</p>
                <p role="status" className="stamp pending"><span className="dots" aria-hidden="true"><i /><i /><i /></span>{backend === "gemini" ? "Đang tạo câu trả lời bằng Gemini…" : "Đang tìm trong nguồn và tạo câu trả lời…"}</p>
              </div>
            )}
          </div>
          <FollowUps ctl={ctl} />
          {c.newReply != null && <Btn a="new-reply" cls="btn small new-reply" aria-label="Chuyển tới câu trả lời mới">Có câu trả lời mới <Ic n="arrow" /></Btn>}
        </section>
      ) : null}
      {unavailable && (
        <p className="notice neutral" role="status" id="chat-unavailable">Chat AI chưa khả dụng: dữ liệu chương trình đang được cập nhật và chưa được công bố. Vui lòng quay lại sau.</p>
      )}
      <form className="composer" data-form="chat" onSubmit={ctl.submit}>
        <label className="sr-only" htmlFor="chat-input">Câu hỏi cho ScholarLens</label>
        <div className="composer-row">
          <textarea id="chat-input" data-f="chat-input" rows={2} maxLength={1000} value={c.input} onChange={ctl.field} placeholder={started ? "Hỏi tiếp…" : "Hỏi về đối tượng, hồ sơ, hạn nộp hoặc quyền lợi…"} aria-describedby="composer-help" disabled={unavailable} />
          <button type="submit" className="btn primary send" aria-label="Gửi câu hỏi" onMouseDown={(e) => e.preventDefault()} disabled={unavailable || !c.input.trim() || c.pending}><Ic n="arrow" /></button>
        </div>
        {hint && <p className="composer-hint" role="note" id="composer-hint">{hint}</p>}
        {ctl.S.p && (
          // F05: the chosen cycle first, then the programme, next to the input; and what the AI searches.
          <p className="composer-scope" role="note">
            <span className="scope-cycle">{ctl.S.c ? m.byCycle[ctl.S.c]?.label : "Chưa chọn kỳ"}</span>
            <strong>{m.byProg[ctl.S.p]?.name}</strong>
            {!scopeReachesBackend(backend) && <span className="composer-scope-note">{ALL_DATA_HINT}</span>}
          </p>
        )}
        <small id="composer-help"><span className="kbd-hint">Enter để gửi, Shift+Enter xuống dòng. </span>{help} <Btn a="help" arg="privacy" cls="link">Quyền riêng tư</Btn></small>
      </form>
      {started || unavailable ? null : (
        <div className="landing-more">
          <div className="prompts" role="group" aria-label="Câu hỏi gợi ý">
            {PROMPTS.map(([a, arg, label]) => <Btn key={label} a={a} arg={arg} cls="chip">{label}</Btn>)}
          </div>
          <Btn a="nav" arg="explore" cls="link">Khám phá chương trình <Ic n="arrow" /></Btn>
        </div>
      )}
      {/* On the landing the picker follows the prompts, so the question and the three prompts come first. */}
      {started || unavailable ? null : <ScopePicker ctl={ctl} m={m} backend={backend} />}
    </div>
  );
}

/** A signed-in account's stored conversations, with delete and clear-all. */
function StoredHistory({ ctl }: Pick<ViewProps, "ctl">) {
  const c = ctl.S.chat, srv = c.server, list = srv.threads ?? [];
  return (
    <>
      {srv.loading && <p className="stamp" role="status">Đang tải lịch sử…</p>}
      {srv.failed && <p className="notice neutral" role="status">Không tải được lịch sử. Vui lòng thử lại sau.</p>}
      {!srv.loading && !srv.failed && list.length === 0 && <p className="empty small-empty">Chưa có cuộc trò chuyện nào được lưu.</p>}
      {list.length > 0 && (
        <section>
          <h3>Đã lưu trong tài khoản</h3>
          <ul className="hist-list">
            {list.map((x) => (
              <li key={x.id} className={"hist-row" + (x.id === c.threadId ? " current" : "")}>
                <Btn a="hist-thread" arg={x.id} cls="hist-item" disabled={c.pending} aria-current={x.id === c.threadId ? "true" : undefined}>
                  <span>{x.title}</span><small>{new Date(x.updatedAt).toLocaleString("vi-VN")}</small>
                </Btn>
                <Btn a="hist-delete" arg={x.id} cls="icon-btn" aria-label={"Xóa cuộc trò chuyện: " + x.title}><Ic n="x" /></Btn>
              </li>
            ))}
          </ul>
          {srv.confirmClear ? (
            <div className="acct-confirm" role="group" aria-label="Xác nhận xóa toàn bộ lịch sử">
              <p>Xóa toàn bộ lịch sử Chat AI trong tài khoản? Không thể hoàn tác.</p>
              <div className="actions"><Btn a="hist-clear-yes" cls="btn danger">Xóa toàn bộ</Btn><Btn a="hist-clear-no" cls="btn">Hủy</Btn></div>
            </div>
          ) : <Btn a="hist-clear" cls="btn">Xóa toàn bộ lịch sử…</Btn>}
        </section>
      )}
    </>
  );
}

/** Questions of this page's conversations (guest), or the account's stored ones (signed in). */
export function History({ ctl, m }: ViewProps) {
  const c = ctl.S.chat;
  const stored = ctl.opts.mode === "provider" && ctl.opts.signedIn;
  return (
    <>
      <div className="overlay" data-a="hist-close" data-arg="" />
      <div className="drawer" role="dialog" aria-modal="true" aria-labelledby="hist-title" tabIndex={-1}>
        <div className="drawer-head">
          <div>
            <div className="eyebrow"><Ic n="clock" />Trong Chat AI</div>
            <h2 id="hist-title">Lịch sử trò chuyện</h2>
            <p className="stamp">{stored ? "Lưu trong tài khoản của bạn. Bạn có thể xóa bất kỳ lúc nào." : "Chỉ trong trang này. Không lưu lên máy chủ hay trình duyệt; tải lại trang sẽ xóa."}</p>
          </div>
          <button type="button" className="icon-btn" data-a="hist-close" data-arg="" aria-label="Đóng lịch sử" id="hist-close"><Ic n="x" /></button>
        </div>
        {stored && <StoredHistory ctl={ctl} />}
        {!stored && c.turns.length === 0 && c.past.length === 0 && <p className="empty small-empty">Chưa có câu hỏi trong phiên này.</p>}
        {!stored && c.turns.length > 0 && (
          <section>
            <h3>Cuộc trò chuyện hiện tại</h3>
            <ul className="hist-list">
              {c.turns.map((t) => (
                <li key={t.id}><Btn a="hist-turn" arg={t.id} cls="hist-item"><span>{t.ctx.q}</span><small>{m.scopeLabel(t.ctx.pid, t.ctx.cid)}</small></Btn></li>
              ))}
            </ul>
          </section>
        )}
        {!stored && c.past.length > 0 && (
          <section>
            <h3>Trước đó</h3>
            <ul className="hist-list">
              {c.past.map((x) => (
                <li key={x.id}><Btn a="hist-past" arg={x.id} cls="hist-item" disabled={c.pending}><span>{x.turns[0].ctx.q}</span><small>{x.turns.length} lượt</small></Btn></li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </>
  );
}
