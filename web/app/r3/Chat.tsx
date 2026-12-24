import { useEffect, useLayoutEffect, useState, useRef, type ReactNode } from "react";
import { INLINE_CITATION, type ApiAnswer, type ApiFailure } from "@/lib/r3/ask-client.mjs";
import { CAT, ERRORS, REASONS, chatBackend, citeArg, composerSentTo, dateText, scopeNote, scopeStamp, scopeWords, shortNotice, type ChatBackend, type Turn } from "@/lib/r3/model";
import { premiseLines, PREMISE_REST_UNCHECKED } from "@/lib/r3/premise.mjs";
import { answerDeadline, deadlineLines } from "@/lib/r3/deadline.mjs";
import { citationNotes, citationTitle, numberCitations, supportedFacts } from "@/lib/r3/evidence.mjs";
import { provenanceOf } from "@/lib/chat/provenance.mjs";
import { API_SOURCE } from "./controller";
import { Btn, Ic, Tag, TierTag, type ViewProps } from "./ui";

/** A citation as it appears in the text: its number, and the panel link when there is one to open. */
type Mark = { n: number; arg: string | null; name: string };
type Marks = ReadonlyMap<string, Mark>;

/** `open`: the panel argument now shown, so its number reads as pressed. */
function CiteMark({ mark, open }: { mark: Mark; open: string | null }) {
  return mark.arg
    ? <Btn a="cite" arg={mark.arg} cls="cite" aria-pressed={open === mark.arg} aria-label={`Nguồn ${mark.n}: ${mark.name}`}>{mark.n}</Btn>
    : <span className="cite" title={mark.name}><span className="sr-only">Nguồn </span>{mark.n}</span>;
}

/** One line of backend text with its inline [E…] markers as numbers. A marker repeated right after
 *  itself (only spaces between) is shown once; unknown labels stay plain text. */
function Inline({ text, marks, open }: { text: string; marks: Marks; open: string | null }) {
  const out: ReactNode[] = [];
  let last: string | null = null;
  text.split(INLINE_CITATION).forEach((part, i) => {
    const label = /^\[(E\d+)\]$/.exec(part)?.[1], mark = label && marks.get(label);
    if (label && mark) {
      if (last === label) return;
      last = label;
      out.push(<CiteMark key={i} mark={mark} open={open} />);
      return;
    }
    if (part.trim()) last = null;
    if (part) out.push(<span key={i}>{part.split(/(\*\*[^*\n]+\*\*|\*[^*\n]+\*|(?<!\w)_[^_\n]+_(?!\w))/g).map((v, j) =>
      j % 2 === 0 ? v : v.startsWith("**") ? <strong key={j}>{v.slice(2,-2)}</strong> : <em key={j}>{v.slice(1,-1)}</em>
    )}</span>);
  });
  return <>{out}</>;
}

const BULLET = /^\s*[-*•]\s+/, NUMBERED = /^\s*\d+[.)]\s+/;
const TABLE_ROW = /^\s*\|.*\|\s*$/, TABLE_RULE = /^\s*\|?(\s*:?-{3,}:?\s*\|)+\s*:?-*:?\s*\|?\s*$/;
const cells = (row: string) => row.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());

function AnswerTable({ children }: { children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  const [wide, setWide] = useState(false);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const observer = new ResizeObserver(() => setWide(el.scrollWidth > el.clientWidth + 1));
    observer.observe(el);
    if (el.firstElementChild) observer.observe(el.firstElementChild);
    return () => observer.disconnect();
  }, []);
  return <>
    {wide && <small className="table-hint">Cuộn ngang để xem các cột còn lại</small>}
    <div ref={ref} className="answer-table" role="region" aria-label="Bảng trong câu trả lời" tabIndex={0}>{children}</div>
  </>;
}

/** Only validated citation labels become buttons. Model output remains React text. */
const NO_MARKS: Marks = new Map();
function AnswerText({ text, marks = NO_MARKS, open = null }: { text: string; marks?: Marks; open?: string | null }) {
  const blocks: { start?: number; kind: "p" | "ul" | "ol" | "heading" | "table"; lines: string[] }[] = [];
  // Do not infer a table header when the delimiter is missing.
  const lines = text.split(/\r?\n/);
  for (const [i, raw] of lines.entries()) {
    if (/^#{1,6}\s+/.test(raw)) {
      blocks.push({kind: "heading", lines: [raw.replace(/^#{1,6}\s+/, "")]});
      continue;
    }
    if (!raw.trim()) { blocks.push({ kind: "p", lines: [] }); continue; }
    const table = blocks.at(-1);
    if (table?.kind === "table" && TABLE_RULE.test(raw) && table.lines.length === 1 && !TABLE_RULE.test(lines[i - 1])) continue;
    if (TABLE_ROW.test(raw) && (table?.kind === "table" || TABLE_RULE.test(lines[i + 1] ?? ""))) {
      if (table?.kind === "table") table.lines.push(raw);
      else blocks.push({ kind: "table", lines: [raw] });
      continue;
    }
    const kind = BULLET.test(raw) ? "ul" : NUMBERED.test(raw) ? "ol" : "p";
    const line = kind === "ul" ? raw.replace(BULLET, "") : kind === "ol" ? raw.replace(NUMBERED, "") : raw;
    const prev = blocks[blocks.length - 1];
    if (prev && prev.kind === kind && (kind !== "p" || prev.lines.length)) prev.lines.push(line);
    else blocks.push({ kind, lines: [line], start: kind === "ol" ? parseInt(raw, 10) : undefined });
  }
  return (
    <div className="answer">
      {blocks.filter((b) => b.lines.length).map((b, i) => {
        if (b.kind === "heading") return <h3 key={i}><Inline text={b.lines[0]} marks={marks} open={open}/></h3>;
        if (b.kind === "p") return <p key={i}>{b.lines.map((l, j) => <span key={j}>{j > 0 && <br />}<Inline text={l} marks={marks} open={open} /></span>)}</p>;
        if (b.kind === "table") {
          const rows = b.lines.map(cells);
          const columns = rows[0].length;
          if (rows.length < 2 || rows.some(row => row.length !== columns)) {
            return <p key={i}>{b.lines.map((line, j) => <span key={j}><Inline text={line} marks={marks} open={open}/><br/></span>)}</p>;
          }
          return (
            <AnswerTable key={i}>
              <table>
                <thead><tr>{rows[0].map((c, j) => <th key={j} scope="col"><Inline text={c} marks={marks} open={open} /></th>)}</tr></thead>
                <tbody>{rows.slice(1).map((r, k) => <tr key={k}>{r.map((c, j) => <td key={j}><Inline text={c} marks={marks} open={open} /></td>)}</tr>)}</tbody>
              </table>
            </AnswerTable>
          );
        }
        const items = b.lines.map((l, j) => <li key={j}><Inline text={l} marks={marks} open={open} /></li>);
        return b.kind === "ul" ? <ul key={i}>{items}</ul> : <ol key={i} start={b.start}>{items}</ol>;
      })}
    </div>
  );
}

/** Test-mode labels that mark an answer as not a real one (A1): synthetic data or a test double. */
const TRIAL = ["SYNTHETIC_ONLY", "TEST_DOUBLE"];
const isTrial = (labels: readonly string[]) => labels.some((l) => TRIAL.includes(l));

/** Preserve trial attribution without exposing diagnostic codes. */
function TrialBadge({ labels }: { labels: readonly string[] }) {
  if (!isTrial(labels)) return null;
  return (
    <details className="trial">
      <summary><Ic n="flask" /><span>Chế độ thử nghiệm</span><Ic n="chev" /></summary>
      <div className="trial-body">
        <p>{labels.includes("SYNTHETIC_ONLY") ? "Câu trả lời này đến từ dữ liệu tổng hợp, không phải từ nguồn HUST của phạm vi đã chọn." : "Câu trả lời này đến từ môi trường thử nghiệm."}</p>
        {labels.includes("TEST_DOUBLE") && <p>Phản hồi được mô phỏng, không dùng để nộp hồ sơ.</p>}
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
      <span className="stamp">Chỉ dẫn đọc tài liệu, không do AI tạo. Hãy mở nguồn để đọc nguyên văn.</span>
      <ul>
        {cite.refs.map((r, i) => {
          const lb = "N" + (i + 1), d = m.byDoc[r.src];
          return (
            <li className="ref-line" key={i}>
              <Btn a="cite" arg={citeArg(r, lb)} cls="link" aria-label={"Đọc " + (d?.title ?? "tài liệu tham khảo") + " " + (r.loc ?? "")}>Đọc</Btn>
              {d && <TierTag t={d.tier} />}
              <span className="pointer-label">{d?.title}{r.loc && " · " + r.loc}</span>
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

function Actions({ t }: { t: Turn }) {
  const cited = "api" in t ? t.api.citations.length > 0 : "gen" in t && !!t.gen.sources?.length;
  if (!("gen" in t) && !("api" in t && t.api.answer)) return null;
  return (
    <div className="acts">
      <Btn a="copy" arg={t.id} cls="act"><Ic n="copy" />Sao chép</Btn>
      {cited && <Btn a="copy-src" arg={t.id} cls="act"><Ic n="file" />Sao chép kèm nguồn</Btn>}
    </div>
  );
}

/** B07: one line per document, with every number that points into it, its name and publication date. */
function Sources({ items, open }: { items: { nums: number[]; title: string; date: string | null; arg: string | null }[]; open: string | null }) {
  if (!items.length) return null;
  return (
    <section className="sources" aria-label="Nguồn của câu trả lời">
      <h3>Nguồn</h3>
      <ul>{items.map((s) => {
        const row = <><span>{s.nums.join(", ")}</span><span className="src-title">{s.title}</span>{s.date && <span className="stamp"><span className="sr-only">Công bố </span>{s.date}</span>}</>;
        return <li key={s.nums[0]}>{s.arg ? <Btn a="cite" arg={s.arg} cls="src-item" aria-current={open === s.arg || undefined}>{row}</Btn> : <div className="src-item">{row}</div>}</li>;
      })}</ul>
    </section>
  );
}

function ErrorBody({ t, err }: { t: Turn; err: ApiFailure }) {
  return (
    <div className="a err">
      <strong>Không thể trả lời lúc này</strong>
      <p>{ERRORS[err.code] ?? "Dịch vụ tạm thời chưa sẵn sàng."} Đây là lỗi hệ thống, không phải thiếu bằng chứng.{err.code !== "UNAUTHENTICATED" && " Câu hỏi của bạn vẫn được giữ."}</p>
      {err.code === "UNAUTHENTICATED" && <Btn a="signin" cls="btn">Đăng nhập lại</Btn>}
      {t.retried
        ? <p className="stamp">Đã thử lại câu hỏi này ở lượt bên dưới.</p>
        : err.code === "PROVIDER_WARMING" && t.retryOf == null
        ? <p className="stamp" role="status">Đang tự động thử lại câu hỏi này…</p>
        : <div className="actions"><Btn a="retry" arg={t.id} cls="btn primary" aria-label={"Thử lại câu hỏi: " + t.ctx.q}>Thử lại</Btn></div>}
    </div>
  );
}

/** The panel argument of the source now open, to mark its number; null when the panel is closed. */
const openArg = (ctl: ViewProps["ctl"]) => { const d = ctl.S.d; return d ? `${d.src}|${d.loc ?? ""}|${d.lb}` : null; };
const knownDate = (v: string | null | undefined) => (v && /^\d{4}-\d{2}-\d{2}$/.test(v) ? dateText(v) : null);

/** v1.2: an answer generated by the chat provider. Labelled experimental, no citations of its own;
 *  the HUST pointers below it come from the metadata, separately. */
function GeminiBody({ t, ctl, m }: ViewProps & { t: Extract<Turn, { state: "GEMINI" }> }) {
  const signedIn = ctl.opts.signedIn;
  if (t.gen.provider === "adaptive-rag") {
    // Phase 8: a RAG answer reopened from the stored history. It keeps labels and source IDs only, so
    // a number opens the document's own record when the catalogue has one, and is plain text otherwise.
    const cited = (t.gen.sources ?? []).map((s) => ({ label: s.label, source_label: s.source, anchor: { source_variant_id: s.source } }));
    const { numbers, documents } = numberCitations(t.gen.answer, cited);
    const argOf = (id: string) => (m.byDoc[id] ? id + "||" : null);
    const marks: Marks = new Map(cited.map((c) => [c.label, { n: numbers.get(c.label)!, arg: argOf(c.anchor.source_variant_id), name: citationTitle(c, m.titles) }]));
    return (
      <div className="a">
        <AnswerText text={t.gen.answer} marks={marks} open={openArg(ctl)} />
        <Sources open={openArg(ctl)} items={documents.map((d) => ({ nums: d.labels.map((l) => numbers.get(l)!), title: citationTitle(d.first, m.titles), date: knownDate(m.byDoc[d.id]?.pub), arg: argOf(d.id) }))} />
        {documents.length > 0 && <p className="stamp">Câu trả lời đã lưu chỉ giữ tên nguồn, không giữ đoạn trích. Hỏi lại để xem đoạn trích.</p>}
        <HustPointers t={t} m={m} />
        <Actions t={t} />
      </div>
    );
  }
  // C7: the provenance of the provider that answered (server-verified live, stored on reopen).
  const p = provenanceOf(t.gen.provider);
  const tag = t.gen.provider === "gemini" ? <Tag cls="gemini">GEMINI · Thử nghiệm</Tag>
    : t.gen.provider === "openai" ? <Tag>OPENAI · Thử nghiệm</Tag>
      : p.trial ? <Tag cls="neutral">Dữ liệu mô phỏng</Tag>
        : <Tag cls="neutral">AI · Chưa rõ nguồn tạo</Tag>;
  const by = p.vendor
    ? "Do " + p.vendor + " tạo ở chế độ thử nghiệm, không có trích dẫn và có thể sai. Hãy kiểm tra điều kiện, hạn nộp và mức tài trợ trong nguồn chính thức."
    : p.trial
      ? "Câu trả lời mẫu của dữ liệu mô phỏng, không phải mô hình AI thật và không dựa trên nguồn HUST."
      : "Không xác định được dịch vụ đã tạo câu trả lời này. Hãy coi nó là chưa kiểm chứng và kiểm tra trong nguồn chính thức.";
  return (
    <div className="a">
      <div className="a-tags">{tag}<TrialBadge labels={t.gen.labels} /></div>
      <AnswerText text={t.gen.answer} />
      {t.gen.truncated && <p className="stamp">Câu trả lời đã bị cắt vì vượt giới hạn độ dài.</p>}
      <div className="provenance">
        <div className="tags"><Tag cls="neutral">CHƯA ĐỐI CHIẾU NGUỒN HUST</Tag></div>
        <p className="stamp">{by}</p>
        {signedIn && !t.gen.saved && <p className="stamp">Lượt này chưa được lưu vào lịch sử tài khoản.</p>}
      </div>
      <HustPointers t={t} m={m} />
      <Actions t={t} />
    </div>
  );
}

function TurnView({ t, ctl, m, showDiagnostics, backend }: ViewProps & { t: Turn; showDiagnostics: boolean; backend: ChatBackend }) {
  const scope = t.ctx.pid ? [m.byProg[t.ctx.pid]?.name, t.ctx.cid && m.byCycle[t.ctx.cid]?.label].filter(Boolean).join(" · ") : "";
  let body: ReactNode;
  if (t.state === "GEMINI") {
    body = <GeminiBody t={t} ctl={ctl} m={m} />;
  } else if (t.state === "CLARIFY" && t.need === "programme") {
    body = (
      <div className="a">
        <strong>Cần thêm thông tin</strong>
        <p>Bạn muốn hỏi chương trình nào? Chọn ở ô “{scopeWords(backend).label}”, hoặc tìm trong Khám phá. Không có quy tắc chung cho mọi chương trình.</p>
        <div className="actions"><Btn a="nav" arg="explore">Mở Khám phá</Btn></div>
      </div>
    );
  } else if (t.state === "CLARIFY") {
    const p = m.byProg[t.ctx.pid as string];
    body = (
      <div className="a">
        <strong>Cần thêm thông tin</strong>
        <p>Chương trình này có {p.cycles.length} chu kỳ trong nguồn. Bạn muốn hỏi chu kỳ nào?</p>
        <div className="actions">{p.cycles.map((id) => <Btn key={id} a="clarify" arg={t.id + "|" + id}>{m.byCycle[id].label}</Btn>)}</div>
        <small className="stamp">Chỉ cần chọn chu kỳ. Chương trình đã chọn được giữ nguyên. Câu hỏi chưa được gửi.</small>
      </div>
    );
  } else if (t.state === "ERROR") {
    body = <ErrorBody t={t} err={t.err} />;
  } else if (t.state === "ANSWER") {
    const { numbers, documents } = numberCitations(t.api.answer ?? null, t.api.citations);
    const marks: Marks = new Map(t.api.citations.map((c) => [c.label, { n: numbers.get(c.label)!, arg: `${API_SOURCE}|${t.id}|${c.label}`, name: citationTitle(c, m.titles) }]));
    body = (
      <div className="a">
        <TrialBadge labels={t.api.labels} />
        <AnswerText text={t.api.answer ?? ""} marks={marks} open={openArg(ctl)} />
        <DeadlineNotice q={t.ctx.q} answer={t.api.answer ?? null} supported={supportedFacts(t.api.citations)} />
        <Sources open={openArg(ctl)} items={documents.map((d) => ({ nums: d.labels.map((l) => numbers.get(l)!), title: citationTitle(d.first, m.titles), date: knownDate(d.first.source?.published ?? m.byDoc[d.id]?.pub), arg: `${API_SOURCE}|${t.id}|${d.labels[0]}` }))} />
        {[scopeStamp(t.api.scope), ...premiseLines(t.api.scope), ...citationNotes(t.api.answer, t.api.citations)].filter(Boolean).map((line) => <p className="stamp" key={line}>{line}</p>)}
        <HustPointers t={t} m={m} />
        {showDiagnostics && <Diagnostics api={t.api} />}
        <Actions t={t} />
      </div>
    );
  } else {
    const code = t.api.reason_code;
    const premise = code === "PREMISE_CONFLICT" ? premiseLines(t.api.scope) : [];
    body = (
      <div className="a">
        <div className="a-tags"><Tag>{premise.length ? "Cần làm rõ" : t.state === "ABSTAIN" ? "Chưa đủ bằng chứng" : "Cần thêm thông tin"}</Tag><TrialBadge labels={t.api.labels} /></div>
        {premise.length ? (
          <>
            <h3>Cần làm rõ câu hỏi</h3>
            {premise.map((line) => <p key={line}>{line}</p>)}
            <p className="stamp">{PREMISE_REST_UNCHECKED}</p>
          </>
        ) : (
          <>
            <h3>{t.api.labels.includes("SYNTHETIC_ONLY") ? "Dữ liệu mô phỏng chưa đủ để trả lời" : "Hãy kiểm tra thông báo chính thức"}</h3>
            <p>{(code && REASONS[code]) || "Hệ thống không đưa ra câu trả lời."} Điều này không nói lên gì về quy định của HUST; hãy kiểm tra với đơn vị ban hành.</p>
          </>
        )}
        {!premise.length && scopeStamp(t.api.scope) && <p className="stamp">{scopeStamp(t.api.scope)}</p>}
        {code !== "PREMISE_CONFLICT" && <DeadlineNotice q={t.ctx.q} answer={null} />}
        <HustPointers t={t} m={m} />
        {showDiagnostics && <Diagnostics api={t.api} />}
        <Actions t={t} />
      </div>
    );
  }
  return (
    <div className="turn" tabIndex={-1} data-t={t.id}>
      <p className="q">{t.ctx.q}</p>
      {(scope || t.retryOf != null) && <p className="stamp turn-scope">
        {scopeWords(backend).turn}: {t.ctx.pid ? scope : scopeWords(backend).none}
        {t.retryOf != null && " · Thử lại lượt bị lỗi, giữ nguyên câu hỏi và phạm vi gốc"}
      </p>}
      {body}
    </div>
  );
}

/** D2-03: the deadline state of a turn, from the shared rule (today in Vietnam, at render time). */
function DeadlineNotice({ q, answer, supported = null }: { q: string; answer: string | null; supported?: string[] | null }) {
  const lines = deadlineLines(answerDeadline({ question: q, answer, supported }));
  return lines.length ? <div className="notice neutral deadline-notice" role="note" aria-label="Lưu ý về hạn nộp">{lines.map((line) => <p key={line}>{line}</p>)}</div> : null;
}

/** D2-07: after a few seconds a first question may be waiting for the service to start (cold
 *  start, about 40 s); say so, so the page does not look stuck. */
function SlowStart() {
  const [slow, setSlow] = useState(0);
  useEffect(() => {
    const a = setTimeout(() => setSlow(1), 6000);
    const b = setTimeout(() => setSlow(2), 30000);
    return () => { clearTimeout(a); clearTimeout(b); };
  }, []);
  if (!slow) return null;
  return <p className="stamp" role="status">{slow === 1 ? "Hệ thống đang khởi động sau một thời gian không hoạt động. Câu hỏi đầu tiên có thể mất tới khoảng 1 phút; vui lòng không tải lại trang." : "Vẫn đang xử lý. Câu trả lời sẽ hiện ở đây khi sẵn sàng."}</p>;
}

const SAMPLES: [string, string][] = [["eligibility", "Ai thuộc đối tượng của chương trình này?"], ["documents", "Hồ sơ của chương trình này nêu ở đâu?"], ["process", "Nộp hồ sơ theo hình thức nào?"], ["deadlines", "Mốc thời gian được nêu ở đâu?"], ["benefits", "Học bổng và quyền lợi được nêu ở đâu?"], ["credit", "Tín chỉ có được công nhận không?"]];

/** At most two follow-ups, only after a response in a full scope, never repeating the last topic. */
function FollowUps({ ctl }: Pick<ViewProps, "ctl">) {
  const S = ctl.S, last = S.chat.turns[S.chat.turns.length - 1];
  if (!last || S.chat.pending || !S.p || !S.c || !(last.state === "ANSWER" || last.state === "ABSTAIN" || last.state === "GEMINI")) return null;
  const picks = SAMPLES.filter((s) => s[0] !== last.ctx.cat).slice(0, 2);
  return (
    <div className="followups" role="group" aria-label="Hỏi tiếp">
      {picks.map((s) => <button key={s[0]} type="button" className="chip" data-a="suggest" data-arg={s[1]}>{s[1]}</button>)}
    </div>
  );
}

/** The question scope: a button in the composer that opens two pickers. Default: every programme.
 *  The note says what the backend really does with it. */
function ScopeButton({ ctl, m, backend }: Pick<ViewProps, "ctl" | "m"> & { backend: ChatBackend }) {
  const S = ctl.S, p = S.p ? m.byProg[S.p] : null, open = S.chat.scopeOpen;
  const cycle = p && (S.c ? m.byCycle[S.c]?.label : "Chọn kỳ");
  return (
    <button type="button" className={"scope-btn" + (p ? " on" : "")} id="scope-toggle" data-a="scope-toggle" data-arg="" aria-expanded={open} aria-controls={open ? "scope-panel" : undefined}
      title={p?.name} aria-label={p ? `${scopeWords(backend).label}: ${p.name}, ${cycle}. Đổi` : "Chọn chương trình để hỏi"}>
      <Ic n="lib" /><span>{p ? p.name : "Chương trình"}</span>{p && <b>{cycle}</b>}
    </button>
  );
}

function ScopePanel({ ctl, m, backend }: Pick<ViewProps, "ctl" | "m"> & { backend: ChatBackend }) {
  const S = ctl.S, p = S.p ? m.byProg[S.p] : null, w = scopeWords(backend);
  return (
    <section id="scope-panel" className="scope-panel" aria-label={w.label}>
      <div className="scope-row">
        <label className="field">{w.hint ? w.label : "Chương trình đang hỏi"}
          <select data-f="scope-p" id="scope-p" value={S.p ?? ""} onChange={ctl.field}>
            <option value="">{w.none}</option>
            {m.D.programmes.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </select>
        </label>
        <label className="field">Kỳ tuyển
          <select data-f="scope-c" id="scope-c" value={S.c ?? ""} onChange={ctl.field} disabled={!p}>
            <option value="">Chưa chọn</option>
            {p?.cycles.map((id) => <option key={id} value={id}>{m.byCycle[id].label}</option>)}
          </select>
        </label>
      </div>
      <p className="stamp">{scopeNote(backend)}</p>
      <div className="actions">
        <Btn a="scope-toggle">Xong</Btn>
        {p && <Btn a="scope-clear" cls="link">{w.clear}</Btn>}
      </div>
    </section>
  );
}

const GENERAL = [
  "Có những chương trình trao đổi nào tại Nhật Bản?",
  "Chương trình nào hỗ trợ học phí và sinh hoạt phí?",
  "Tôi cần chuẩn bị những giấy tờ gì để ứng tuyển?",
];
export const CONTEXTUAL = [
  "Điều kiện tham gia là gì?",
  "Cần chuẩn bị giấy tờ nào?",
  "Được hỗ trợ khoản nào?",
];

export function Chat({ ctl, m, showDiagnostics, model }: ViewProps & { showDiagnostics: boolean; model: string | null }) {
  const c = ctl.S.chat, started = c.turns.length > 0 || c.pending;
  const backend = chatBackend(ctl.opts.mode, model);
  const programme = ctl.S.p ? m.byProg[ctl.S.p] : null;
  const input = useRef<HTMLTextAreaElement>(null);
  // One row until the text needs more, up to five; also after the pane changes width.
  useLayoutEffect(() => {
    const el = input.current;
    if (!el) return;
    const fit = () => { el.style.height = "auto"; el.style.height = Math.min(148, Math.max(44, el.scrollHeight)) + "px"; };
    fit();
    let width = el.clientWidth;
    const observer = new ResizeObserver(() => { if (el.clientWidth !== width) { width = el.clientWidth; fit(); } });
    observer.observe(el);
    return () => observer.disconnect();
  }, [c.input, started]);
  const unavailable = !!m.D.publicationPending;
  // Fixed slots keep the composer mounted between the landing and the conversation, so focus stays.
  return (
    <div className={"chat" + (started ? " started" : " landing")}>
      {started ? (
        <h1 className="sr-only" tabIndex={-1}>Chat AI</h1>
      ) : (
        <header className="hero">
          <h1 tabIndex={-1}>{programme ? "Hỏi về " + programme.name : "Bạn muốn tìm cơ hội nào?"}</h1>
          <p>{programme
            ? scopeNote(backend)
            : "Học bổng và chương trình trao đổi quốc tế dành cho sinh viên HUST, trả lời kèm nguồn."}</p>
        </header>
      )}

      {started ? (
        <section className="conversation" aria-label="Hội thoại">
          <div aria-live="polite">
            {c.turns.map((t) => <TurnView key={t.id} t={t} ctl={ctl} m={m} showDiagnostics={showDiagnostics} backend={backend} />)}
            {c.pending && (
              <div className="turn pending-turn">
                <p className="q">{c.pendingQ}</p>
                <p role="status" className="stamp pending"><span className="dots" aria-hidden="true"><i /><i /><i /></span>{backend === "gemini" ? "Đang tạo câu trả lời bằng Gemini…" : "Đang tìm trong nguồn và tạo câu trả lời…"}</p>
                <SlowStart />
              </div>
            )}
          </div>
          <FollowUps ctl={ctl} />
        </section>
      ) : null}
      {c.newReply != null && <Btn a="new-reply" cls="btn new-reply">Có câu trả lời mới <Ic n="arrow" /></Btn>}
      {unavailable && (
        <p className="notice" role="status" id="chat-unavailable">Chat AI chưa khả dụng: dữ liệu chương trình đang được cập nhật và chưa được công bố. Vui lòng quay lại sau.</p>
      )}
      <form className="composer" data-form="chat" onSubmit={ctl.submit}>
        <label className="sr-only" htmlFor="chat-input">Câu hỏi cho ScholarLens</label>
        {c.scopeOpen && !unavailable && <ScopePanel ctl={ctl} m={m} backend={backend} />}
        <div className="composer-box">
          {!unavailable && <ScopeButton ctl={ctl} m={m} backend={backend} />}
          <textarea id="chat-input" data-f="chat-input" rows={1} ref={input} maxLength={1000} value={c.input} onChange={ctl.field} placeholder={started ? "Hỏi tiếp…" : "Đặt câu hỏi…"} aria-describedby="composer-help" disabled={unavailable} />
          <button type="submit" className="send" aria-label="Gửi câu hỏi" onMouseDown={(e) => e.preventDefault()} disabled={unavailable || !c.input.trim() || c.pending}><Ic n="up" /></button>
        </div>
        {/* D1a: the full notice stands until this page has sent a question, also in a reopened conversation. */}
        <p className="note" id="composer-help">{c.sent ? shortNotice(backend, model) : composerSentTo(backend, model)} <Btn a="help" arg="privacy" cls="link" aria-label="Chi tiết về quyền riêng tư">Chi tiết</Btn></p>
      </form>
      {started || unavailable ? null : (
        <ul className="prompts" aria-label="Câu hỏi gợi ý">
          {(programme ? CONTEXTUAL : GENERAL).map((label) => <li key={label}><Btn a="suggest" arg={label} cls="">{label}<Ic n="arrow" /></Btn></li>)}
        </ul>
      )}
    </div>
  );
}
