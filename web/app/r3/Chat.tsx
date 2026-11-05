import type { ReactNode } from "react";
import { INLINE_CITATION, locatorsText, type ApiAnswer, type ApiFailure } from "@/lib/r3/ask-client.mjs";
import { CAT, ERRORS, REASONS, citeArg, refText, type Turn } from "@/lib/r3/model";
import { API_SOURCE } from "./controller";
import { ScopeBar, type ViewProps } from "./Learner";
import { Btn, Ic, Tag, TierTag } from "./ui";

function AnswerText({ t, api }: { t: Turn; api: ApiAnswer }) {
  const labels = new Set(api.citations.map((c) => c.label));
  return (
    <p className="answer">
      {(api.answer ?? "").split(INLINE_CITATION).map((part, i) => {
        const m = /^\[(E\d+)\]$/.exec(part);
        return m && labels.has(m[1])
          ? <Btn key={i} a="cite" arg={`${API_SOURCE}|${t.id}|${m[1]}`} cls="cite" aria-label={"Mở trích dẫn tổng hợp " + m[1]}>{m[1]}</Btn>
          : <span key={i}>{part}</span>;
      })}
    </p>
  );
}

function Provenance({ api }: { api: ApiAnswer }) {
  return (
    <>
      <div className="tags">{api.labels.map((l) => <Tag key={l} cls="synthetic">{l}</Tag>)}</div>
      <p className="stamp">Từ backend STAGING trên dữ liệu tổng hợp, không phải từ nguồn HUST của phạm vi đã chọn.</p>
    </>
  );
}

/** Pointers computed from the HUST metadata in the browser. The backend did not produce them. */
function HustPointers({ t, m }: { t: Turn; m: ViewProps["m"] }) {
  const cite = t.ctx.cite;
  if (!cite || !cite.refs.length || !t.ctx.cat) return null;
  return (
    <div className="notice neutral hust-pointers">
      <strong>Nơi đọc về {CAT[t.ctx.cat].toLowerCase()} trong nguồn HUST</strong>
      <span className="stamp">Tra từ metadata snapshot, không do backend trả lời. Nội dung yêu cầu chưa được trích; hãy mở nguồn để đọc nguyên văn.</span>
      <ul>
        {cite.refs.map((r, i) => {
          const lb = "N" + (i + 1), d = m.byDoc[r.src];
          return (
            <li className="ref-line" key={i}>
              <Btn a="cite" arg={citeArg(r, lb)} cls="cite" aria-label={"Mở nguồn HUST " + lb + ": " + refText(r)}>{lb}</Btn>
              {d && <TierTag t={d.tier} />}
              <span className="mono">{refText(r)}</span>
              {r.sub && <Tag cls="neutral">{r.sub}</Tag>}
              {cite.partial && <Tag cls="neutral">PARTIAL</Tag>}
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

function ErrorBody({ t, err }: { t: Turn; err: ApiFailure }) {
  return (
    <div className="a err">
      <div className="a-head"><strong>ScholarLens</strong><Tag>API ERROR · Lỗi hệ thống</Tag></div>
      <p>{ERRORS[err.code] ?? "Dịch vụ tạm thời chưa sẵn sàng."} Đây là lỗi hệ thống, không phải thiếu bằng chứng.{err.code !== "UNAUTHENTICATED" && " Câu hỏi của bạn vẫn được giữ."}</p>
      <span className="mono">{err.code}{err.traceId ? " · trace " + err.traceId : ""}</span>
      {err.code === "UNAUTHENTICATED" && <a className="btn" href="/api/auth/signin/google">Đăng nhập lại</a>}
      {t.retried
        ? <p className="stamp">Đã thử lại câu hỏi này ở lượt bên dưới.</p>
        : <div className="actions"><Btn a="retry" arg={t.id} aria-label={"Thử lại câu hỏi đã gửi lúc phạm vi là " + t.ctx.pid}>Thử lại</Btn></div>}
    </div>
  );
}

function TurnView({ t, ctl, m, showDiagnostics }: ViewProps & { t: Turn; showDiagnostics: boolean }) {
  const scope = m.scopeLabel(t.ctx.pid, t.ctx.cid);
  const sent = t.state !== "CLARIFY";
  let body: ReactNode;
  if (t.state === "CLARIFY" && t.need === "programme") {
    body = (
      <div className="a">
        <div className="a-head"><strong>ScholarLens</strong><Tag>CLARIFY · Cần làm rõ</Tag></div>
        <p>Bạn muốn hỏi chương trình nào? Chọn ở thanh Phạm vi phía trên. Không có quy tắc chung cho mọi chương trình.</p>
      </div>
    );
  } else if (t.state === "CLARIFY") {
    const p = m.byProg[t.ctx.pid as string];
    body = (
      <div className="a">
        <div className="a-head"><strong>ScholarLens</strong><Tag>CLARIFY · Cần làm rõ</Tag></div>
        <p>Chương trình này có {p.cycles.length} chu kỳ trong nguồn. Bạn muốn hỏi chu kỳ nào?</p>
        <div className="actions">{p.cycles.map((id) => <Btn key={id} a="clarify" arg={t.id + "|" + id}>{m.byCycle[id].label}</Btn>)}</div>
        <small style={{ color: "var(--muted)" }}>Chỉ cần chọn chu kỳ. Chương trình đã chọn được giữ nguyên. Câu hỏi chưa được gửi tới backend.</small>
      </div>
    );
  } else if (t.state === "ERROR") {
    body = <ErrorBody t={t} err={t.err} />;
  } else if (t.state === "ANSWER") {
    body = (
      <div className="a">
        <div className="a-head"><strong>ScholarLens</strong><Tag>ANSWER · Có dẫn chứng</Tag></div>
        <Provenance api={t.api} />
        <AnswerText t={t} api={t.api} />
        <ul>
          {t.api.citations.map((c) => (
            <li className="ref-line" key={c.anchor.citation_id}>
              <Btn a="cite" arg={`${API_SOURCE}|${t.id}|${c.label}`} cls="cite" aria-label={"Mở trích dẫn tổng hợp " + c.label}>{c.label}</Btn>
              <Tag cls="synthetic">SYNTHETIC</Tag>
              <span className="mono">{c.source_label} · {locatorsText(c.span_refs)}</span>
            </li>
          ))}
        </ul>
        <HustPointers t={t} m={m} />
        {showDiagnostics && <Diagnostics api={t.api} />}
      </div>
    );
  } else {
    const code = t.api.reason_code;
    body = (
      <div className="a">
        <div className="a-head">
          <strong>ScholarLens</strong>
          {t.state === "ABSTAIN" ? <Tag cls="neutral">ABSTAIN · Chưa đủ bằng chứng</Tag> : <Tag>CLARIFY · Cần làm rõ</Tag>}
        </div>
        <Provenance api={t.api} />
        <h3>Backend chưa trả lời từ dữ liệu tổng hợp</h3>
        <p>{(code && REASONS[code]) || "Hệ thống không đưa ra câu trả lời."} Điều này không nói lên gì về quy định của HUST; hãy kiểm tra với đơn vị ban hành.</p>
        {code && <span className="mono">{code}</span>}
        <HustPointers t={t} m={m} />
        {showDiagnostics && <Diagnostics api={t.api} />}
      </div>
    );
  }
  return (
    <div className="turn" tabIndex={-1} data-t={t.id}>
      <p className="q">{t.ctx.q}</p>
      <p className="stamp">
        Phạm vi lượt này: {scope}
        {sent && " · Không gửi phạm vi tới backend"}
        {t.retryOf != null && " · Thử lại lượt bị lỗi, giữ nguyên câu hỏi và phạm vi gốc"}
      </p>
      {body}
    </div>
  );
}

const SAMPLES: [string, string][] = [["eligibility", "Ai thuộc đối tượng của chương trình này?"], ["documents", "Hồ sơ của chương trình này nêu ở đâu?"], ["process", "Nộp hồ sơ theo hình thức nào?"], ["deadlines", "Mốc thời gian được nêu ở đâu?"], ["benefits", "Học bổng và quyền lợi được nêu ở đâu?"], ["credit", "Tín chỉ có được công nhận không?"]];

export function Chat({ ctl, m, showDiagnostics }: ViewProps & { showDiagnostics: boolean }) {
  const c = ctl.S.chat;
  return (
    <>
      <header className="heading">
        <div className="eyebrow"><Ic n="chat" />Trợ lý · Backend STAGING tổng hợp</div>
        <h1 tabIndex={-1}>Hỏi trợ lý (bản demo dữ liệu tổng hợp)</h1>
        <p>Câu hỏi được gửi tới RAG thử nghiệm trên dữ liệu tổng hợp. Backend chưa đọc nguồn HUST và chưa nhận phạm vi chương trình.</p>
      </header>
      <ScopeBar ctl={ctl} m={m} chat />
      <div className="chat-grid">
        <section className="card" aria-label="Hội thoại">
          <div aria-live="polite">
            {c.turns.length ? c.turns.map((t) => <TurnView key={t.id} t={t} ctl={ctl} m={m} showDiagnostics={showDiagnostics} />) : <p className="empty">Chưa có câu hỏi trong phiên này.</p>}
            {c.pending && <p role="status" className="stamp" style={{ paddingTop: 12 }}>Đang truy xuất và tạo câu trả lời… Máy chủ miễn phí có thể mất khoảng một phút để khởi động.</p>}
          </div>
          <form className="composer" data-form="chat" onSubmit={ctl.submit}>
            <label className="sr-only" htmlFor="chat-input">Câu hỏi cho ScholarLens</label>
            <div className="composer-row">
              <textarea id="chat-input" data-f="chat-input" rows={2} maxLength={1000} value={c.input} onChange={ctl.field} placeholder="Hỏi về đối tượng, hồ sơ, mốc nộp hoặc tín chỉ của phạm vi đang chọn..." />
              <button type="submit" className="btn primary" aria-label="Gửi câu hỏi" disabled={!c.input.trim() || c.pending}><Ic n="arrow" /></button>
            </div>
            <small>Enter để gửi, Shift+Enter xuống dòng. Không lưu hội thoại sau khi tải lại.</small>
          </form>
        </section>
        <aside className="rail" aria-label="Hỗ trợ">
          <section className="card">
            <h2>Cách đọc trạng thái</h2>
            <ul>
              <li><strong>ANSWER:</strong> có dẫn chứng từ dữ liệu tổng hợp của backend</li>
              <li><strong>CLARIFY:</strong> thiếu chương trình hoặc chu kỳ</li>
              <li><strong>ABSTAIN:</strong> dữ liệu tổng hợp chưa đủ, không nói gì về quy định HUST</li>
              <li><strong>API ERROR:</strong> lỗi hệ thống, không liên quan đến bằng chứng</li>
            </ul>
          </section>
          <section className="card">
            <h2>Câu hỏi gợi ý</h2>
            {SAMPLES.map((s) => <button key={s[0]} type="button" className="sample" data-a="sample" data-arg={s[0] + "|" + s[1]}>{s[1]}</button>)}
          </section>
          <section className="card">
            <h2>Nguồn của câu trả lời</h2>
            <p className="stamp">E1, E2: trích dẫn từ backend, dữ liệu tổng hợp, mô hình TEST_DOUBLE, NON_BENCHMARK.</p>
            <p className="stamp" style={{ marginTop: 6 }}>N1, N2: vị trí đọc trong nguồn HUST, tra từ metadata, không do backend tạo.</p>
          </section>
        </aside>
      </div>
    </>
  );
}
