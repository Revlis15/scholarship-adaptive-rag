import { citationTitle, locationSummary, markFacts, numberCitations, readableExcerpt, supportLine, technicalLocators } from "@/lib/r3/evidence.mjs";
import { TIER, dateText, docKindText, privacyText, textOrUnverified, type ChatBackend, type Doc } from "@/lib/r3/model";
import { API_SOURCE } from "./controller";
import { Btn, Ic, LinkState, Tag, TierTag, type ViewProps } from "./ui";

/** Plain words for the content-verification codes; any other code reads as "not recorded as verified". */
const CONTENT_TEXT: Record<string, string> = Object.freeze(Object.assign(Object.create(null), {
  CONTENT_VERIFIED: "Nội dung đã được đối chiếu với bản lưu trữ của nguồn.",
  DOWNLOAD_FAILED: "Chưa tải được tệp nguồn, nên nội dung chưa được đối chiếu.",
}));

function DrawerHead({ title, step }: { title: string; step?: { at: number; of: number } }) {
  return (
    <div className="drawer-head">
      <h2 id="dr-title">{title}</h2>
      <div>
        {step && step.of > 1 && <>
          <Btn a="cite-step" arg={-1} cls="icon-btn" aria-label="Nguồn trước" disabled={step.at === 1}><Ic n="prev" /></Btn>
          <Btn a="cite-step" arg={1} cls="icon-btn" aria-label="Nguồn sau" disabled={step.at === step.of}><Ic n="chev" /></Btn>
        </>}
        <button type="button" className="icon-btn" data-a="drawer-close" data-arg="" aria-label="Đóng nguồn tham khảo" id="dr-close"><Ic n="x" /></button>
      </div>
    </div>
  );
}

/** B08: one cited passage: the document's name, host and date, the passage with the answer's facts
 *  marked, and the official page. Codes and locators appear in diagnostics mode only. */
function ApiCitation({ ctl, m, showDiagnostics }: ViewProps & { showDiagnostics: boolean }) {
  const x = ctl.S.d;
  const turn = ctl.S.chat.turns.find((t) => String(t.id) === x?.loc);
  const c = turn && "api" in turn ? turn.api.citations.find((y) => y.label === x?.lb) : undefined;
  if (!turn || !("api" in turn) || !c) {
    return <><DrawerHead title="Nguồn tham khảo" /><div className="notice neutral"><strong>Không thể mở trích dẫn</strong>Trích dẫn này không có trong câu trả lời của phiên hiện tại.</div></>;
  }
  const { order, numbers } = numberCitations(turn.api.answer ?? null, turn.api.citations);
  // PFR-03: the official link and publication date only where the API verified the source chain.
  const src = c.source ?? null;
  const excerpt = readableExcerpt(c.excerpt);
  return (
    <>
      <DrawerHead title={`Nguồn ${numbers.get(c.label)} trên ${order.length}`} step={{ at: numbers.get(c.label)!, of: order.length }} />
      {turn.api.labels.includes("SYNTHETIC_ONLY") && <p className="notice neutral"><strong>Nguồn mô phỏng</strong>Không phải tài liệu tuyển sinh của HUST.</p>}
      <div>
        <h3 className="drawer-title">{citationTitle(c, m.titles)}</h3>
        <p className="stamp">{[src?.host, src?.published ? "Công bố " + dateText(src.published) : "Chưa rõ ngày công bố", locationSummary(c.span_refs)].filter(Boolean).join(" · ")}</p>
      </div>
      <blockquote>{excerpt
        ? markFacts(excerpt, c.support?.facts).map((p, i) => (p.hit ? <mark key={i}>{p.text}</mark> : p.text))
        : "Phần đầu của đoạn được dùng chỉ gồm dữ liệu kỹ thuật của trang. Hãy mở nguồn để đọc nguyên văn."}</blockquote>
      {supportLine(c) && <p className="stamp">{supportLine(c)}</p>}
      {src?.url
        ? <>
            <div className="actions"><a className="btn primary" href={src.url} target="_blank" rel="noopener noreferrer">{src.url_kind === "LANDING_PAGE" ? "Mở trang thông báo" : "Mở thông báo gốc"} <Ic n="out" /><span className="sr-only"> (mở tab mới)</span></a></div>
            <p className="stamp">Đoạn trích giữ nguyên văn từ tài liệu. Hãy đọc thông báo gốc trước khi nộp hồ sơ.{src.url_kind === "LANDING_PAGE" ? " Liên kết mở trang thông báo có tài liệu đính kèm, không mở thẳng tệp." : ""}{src.version_note ? " Nội dung trang có thể đã được cập nhật sau khi ScholarLens thu thập." : ""}</p>
          </>
        : <p className="stamp">Chưa có liên kết gốc đã xác minh cho tài liệu này.</p>}
      {showDiagnostics && <details className="tech-details">
        <summary>Chi tiết kỹ thuật</summary>
        <dl className="meta">
          <dt>Mã tài liệu</dt><dd className="mono">{c.anchor.source_variant_id}</dd>
          <dt>Nhãn API</dt><dd className="mono">{c.label}</dd>
          <dt>Vị trí chính xác</dt><dd className="mono">{c.span_refs.length ? technicalLocators(c.span_refs).map((l, i) => <span key={i}>{i > 0 && <br />}{l}</span>) : "Chưa xác định vị trí"}</dd>
          <dt>Đoạn</dt><dd className="mono">{c.anchor.chunk_id}</dd>
        </dl>
      </details>}
    </>
  );
}

function SourceBody({ ctl, m }: ViewProps) {
  const S = ctl.S, x = S.d;
  const d: Doc | undefined = x ? m.byDoc[x.src] : undefined;
  if (!x || !d) return null;
  const ref = x.loc ? m.refLookup(x.src, x.loc) : null;
  const related = m.D.docs.filter((o) => o.pid === d.pid && o.id !== d.id && o.adm === "ADMITTED").slice(0, 4);
  const sup = m.supersededBy(d.id);
  const locTxt = x.loc ? x.loc + (ref?.name ? ", " + ref.name : "") + (d.fmt === "HTML" ? " · nguồn HTML không có số trang" : "") : "Chưa chọn vị trí cụ thể";
  const locState = !x.loc ? "Không áp dụng" : ref?.ok ? "Đã đối chiếu thủ công với tệp lưu trữ" : "Theo mục tham khảo, chưa đối chiếu thủ công";
  return (
    <>
      <div className="tags"><TierTag t={d.tier} />{ctl.canAdmin && <Tag cls="neutral">{d.id}</Tag>}</div>
      {ctl.canAdmin && (
        <p className="tiers">
          <span className="sr-only">Phân loại nguồn: </span>
          {["hust", "reg", "partner"].map((t, i) => (
            <span key={t}>{i > 0 && " · "}{t === d.tier ? <b>{TIER[t]}<span className="sr-only"> (nguồn này)</span></b> : TIER[t]}</span>
          ))}
        </p>
      )}
      <p className="drawer-title">{d.title}</p>
      {sup && <div className="notice neutral">Tài liệu đã được thay thế{m.byDoc[sup] ? " bởi " + m.byDoc[sup].title : ""}. Chỉ để tham khảo lịch sử.</div>}
      <dl className="meta">
        <dt>Đơn vị ban hành</dt><dd>{textOrUnverified(d.issuer)}</dd>
        <dt>Loại văn bản</dt><dd>{docKindText(d)}</dd>
        <dt>Ngày công bố</dt><dd>{dateText(d.pub)}</dd>
        {d.eff && <><dt>Ngày hiệu lực</dt><dd>{dateText(d.eff)}</dd></>}
        <dt>Kỳ tuyển</dt><dd>{m.cycleOf(d)}</dd>
      </dl>
      {S.access === "restricted" ? (
        <div className="notice neutral"><strong>Nguồn bị hạn chế truy cập</strong>Bạn chưa có quyền xem nội dung nguồn này. Yêu cầu quyền từ đơn vị quản lý trước khi đối chiếu.</div>
      ) : S.access === "broken" ? (
        <div className="notice neutral"><strong>Không thể mở trích dẫn</strong>Liên kết hoặc vị trí trích dẫn không còn khả dụng. Không dùng nội dung này để xác nhận một điều kiện.</div>
      ) : (
        <>
          <p className="excerpt">Trang này không lưu đoạn trích. Hãy đọc trong thông báo gốc.</p>
          <dl className="meta">
            <dt>Vị trí trong tài liệu</dt><dd>{locTxt}</dd>
            {x.loc && <><dt>Đối chiếu vị trí</dt><dd>{locState}</dd></>}
          </dl>
          {d.url ? (
            <div className="actions"><a className="btn" href={d.url} target="_blank" rel="noopener noreferrer">Mở nguồn gốc <Ic n="out" /><span className="sr-only"> (mở tab mới)</span></a><LinkState audit={d.linkAudit} /></div>
          ) : <p className="stamp">Liên kết gốc không hiển thị trong bản này.</p>}
        </>
      )}
      {d.ver === null && <p className="stamp">Trạng thái đối chiếu nội dung không thuộc dữ liệu công khai của bản này.</p>}
      <details className="trust-list">
        <summary>Phạm vi và độ tin cậy</summary>
        <ul>
          <li><strong>Loại nguồn</strong>{d.tier === "partner" ? "Tài liệu của đơn vị đối tác, không phải văn bản của HUST." : "Văn bản do HUST ban hành hoặc đăng tải."}</li>
          {d.ver !== null && <li><strong>Nội dung</strong>{CONTENT_TEXT[d.ver] ?? "Chưa được ghi nhận là đã xác minh nội dung."}</li>}
          <li><strong>Kỳ tuyển</strong>Chỉ áp dụng cho {m.cycleOf(d)}. Chưa xác minh còn áp dụng cho kỳ tuyển hiện tại.</li>
          <li><strong>Mâu thuẫn</strong>Chưa có mâu thuẫn đã được xác nhận để hiển thị cho người học.</li>
        </ul>
      </details>
      {ctl.canAdmin && <>
        {d.sha && <p className="mono">SHA-256 {d.sha}…</p>}
        {d.ver && <span>Xác minh nội dung: {d.ver} · Admission: {d.adm}</span>}
      </>}
      {ctl.canAdmin && <label className="field sim">Kiểm thử quyền truy cập (mô phỏng, chỉ đổi cách hiển thị)
        <select id="dr-access" data-f="dr-access" value={S.access} onChange={ctl.field}>
          <option value="available">Nguồn có thể xem</option>
          <option value="restricted">Nguồn bị hạn chế</option>
          <option value="broken">Liên kết không khả dụng</option>
        </select>
      </label>}
      {related.length > 0 && (
        <div>
          <h3>Nguồn khác cùng chương trình</h3>
          {related.map((o) => (
            <div className="row" key={o.id}>
              <div className="row-main"><span className="tags"><TierTag t={o.tier} /></span><small>{o.title} · {m.cycleOf(o)}</small></div>
              <Btn a="cite" arg={o.id + "||"} aria-label={"Mở " + o.title}>Mở</Btn>
            </div>
          ))}
        </div>
      )}
    </>
  );
}

export function Drawer({ ctl, m, showDiagnostics }: ViewProps & { showDiagnostics: boolean }) {
  const S = ctl.S;
  if (!S.d) return null;
  return (
    <>
      {!ctl.splitSource && <div className="overlay" data-a="drawer-close" data-arg="" inert={S.help} />}
      <div key={JSON.stringify(S.d)} className="drawer evidence" role={ctl.splitSource ? "complementary" : "dialog"}
        inert={S.help || S.nav} aria-modal={ctl.splitSource ? undefined : true} aria-labelledby="dr-title" tabIndex={-1}>
        {S.d.src === API_SOURCE
          ? <ApiCitation ctl={ctl} m={m} showDiagnostics={showDiagnostics} />
          : <><DrawerHead title="Nguồn tham khảo" /><SourceBody ctl={ctl} m={m} /></>}
      </div>
    </>
  );
}

/** Help: about the project (A3), how to read answers and sources, and the privacy statement, which
 *  follows the real data path of the configured backend (model.ts privacyText). */
export function Help({ backend, model, about, synthetic }: { backend: ChatBackend; model: string | null; about: string[]; synthetic: boolean }) {
  // G-06: the glossary follows the data this build shows; each answer's own labels say the rest.
  const src = synthetic ? "dữ liệu tổng hợp" : "các nguồn đã lập chỉ mục";
  const mode = backend === "r3" ? "r3" : "provider";
  return (
    <>
      <div className="overlay" data-a="help-close" data-arg="" />
      <div className="drawer" role="dialog" aria-modal="true" aria-labelledby="hp-title" tabIndex={-1}>
        <div className="drawer-head">
          <h2 id="hp-title">Giới thiệu và cách xác minh</h2>
          <button type="button" className="icon-btn" data-a="help-close" data-arg="" aria-label="Đóng trợ giúp" id="hp-close"><Ic n="x" /></button>
        </div>
        <section className="notice neutral about" id="hp-about" aria-labelledby="hp-about-title">
          <strong id="hp-about-title">ScholarLens — Đồ án nghiên cứu độc lập</strong>
          <p>Không phải kênh thông tin chính thức hay dịch vụ của HUST. Mọi thông tin cần được đối chiếu với nguồn chính thức trước khi nộp hồ sơ.</p>
          {about.map((line) => <p key={line}>{line}</p>)}
        </section>
        <h3>Trạng thái câu trả lời trong Chat AI</h3>
        <dl className="meta">
          {backend !== "gemini" && <><dt>Chế độ thử nghiệm</dt><dd>Câu trả lời từ dữ liệu tổng hợp hoặc mô hình giả lập.</dd></>}
          {backend === "gemini" && <><dt>GEMINI · Thử nghiệm</dt><dd>Câu trả lời do Google Gemini tạo. Chưa được đối chiếu với nguồn HUST và không có trích dẫn; hãy kiểm tra lại trong nguồn chính thức.</dd></>}
          <dt>Có câu trả lời</dt><dd>Có dẫn chứng từ {src} của hệ thống.{synthetic ? "" : " Nhãn trên từng câu trả lời cho biết dữ liệu là thật hay tổng hợp."}</dd>
          <dt>Cần thêm thông tin</dt><dd>Thiếu chương trình hoặc chu kỳ, hoặc hệ thống cần câu hỏi rõ hơn.</dd>
          <dt>Chưa đủ bằng chứng</dt><dd>{synthetic ? "Dữ liệu tổng hợp" : "Các nguồn đã lập chỉ mục"} chưa đủ để trả lời. Không nói gì về quy định HUST.</dd>
          <dt>Lỗi dịch vụ</dt><dd>Lỗi hệ thống, không liên quan đến bằng chứng. Có thể thử lại.</dd>
          <dt>Số trích dẫn</dt><dd>Trích dẫn do hệ thống trả về, trên {src}.</dd>
          <dt>Gợi ý đọc thêm</dt><dd>Nơi đọc trong nguồn HUST, tra từ metadata, không do hệ thống hay AI tạo.</dd>
        </dl>
        <h3>Trạng thái dữ liệu nguồn</h3>
        <dl className="meta">
          <dt>Chưa rõ</dt><dd>Chưa có tiêu chí đã trích và duyệt. Không có nghĩa là không đạt.</dd>
          <dt>Một phần</dt><dd>Nguồn chỉ bao phủ một phần.</dd>
          <dt>Chưa thấy trong nguồn</dt><dd>Chưa tìm thấy trong nguồn của phạm vi. Không có nghĩa là không có quy định.</dd>
          <dt>Thiếu tài liệu</dt><dd>Thiếu tài liệu cho nhóm thông tin này.</dd>
          <dt>Chưa xác minh</dt><dd>Chưa có đủ căn cứ để hiển thị như số liệu đã xác minh.</dd>
          <dt>Dữ liệu mô phỏng</dt><dd>Ví dụ mẫu hoặc dữ liệu tổng hợp, không phải dữ liệu HUST.</dd>
          <dt>Mô hình giả lập</dt><dd>Mô hình thử nghiệm của hệ thống, không phải mô hình ngôn ngữ thật.</dd>
        </dl>
        {mode === "provider" ? (
          <>
            <h3 id="hp-privacy">Quyền riêng tư</h3>
            <ul className="privacy-list">
              <li>{privacyText(backend, model)}</li>
              <li>Không đăng nhập: hội thoại chỉ nằm trong trang đang mở và mất khi tải lại trang. ScholarLens chỉ lưu bộ đếm lượt hỏi để chống lạm dụng, không lưu nội dung câu hỏi hay địa chỉ IP gốc.</li>
              <li>Đăng nhập bằng Google (không bắt buộc): ScholarLens lưu tên, email, ảnh đại diện, chương trình đã lưu và lịch sử Chat AI vào tài khoản. Không yêu cầu quyền Gmail, danh bạ hay Google Drive.</li>
              <li>Bạn có thể xóa từng cuộc trò chuyện, toàn bộ lịch sử, hoặc xóa tài khoản cùng mọi dữ liệu trong menu tài khoản.</li>
            </ul>
            <p className="stamp">Khám phá và Chi tiết đọc snapshot metadata công khai đã được lọc; nguồn chưa được phép công khai không hiển thị liên kết.</p>
            <LegalLinks />
          </>
        ) : (
          <>
            <h3 id="hp-privacy">Quyền riêng tư</h3>
            <p className="stamp">{privacyText(backend, model)} Danh mục dùng bản dữ liệu đã lưu.</p>
            <LegalLinks />
          </>
        )}
      </div>
    </>
  );
}

/** /privacy and /terms open in a new tab: a guest conversation lives only in this page. */
function LegalLinks() {
  return (
    <p className="stamp legal-links">
      <a href="/privacy" target="_blank" rel="noopener">Chính sách quyền riêng tư</a>
      <a href="/terms" target="_blank" rel="noopener">Điều khoản sử dụng</a>
    </p>
  );
}
