import { locatorsText } from "@/lib/r3/ask-client.mjs";
import { SYN, TIER, dateText, docKindText, primaryOf, textOrUnverified, type Doc } from "@/lib/r3/model";
import { API_SOURCE } from "./controller";
import type { ViewProps } from "./Learner";
import { Btn, Ic, LinkState, Tag, TierTag } from "./ui";

/** Plain words for the content-verification codes; any other code reads as "not recorded as verified". */
const CONTENT_TEXT: Record<string, string> = Object.freeze(Object.assign(Object.create(null), {
  CONTENT_VERIFIED: "Nội dung đã được đối chiếu với bản lưu trữ của nguồn.",
  DOWNLOAD_FAILED: "Chưa tải được tệp nguồn, nên nội dung chưa được đối chiếu.",
}));

function DrawerHead({ lb }: { lb: string }) {
  return (
    <div className="drawer-head">
      <div>
        <div className="eyebrow"><Ic n="file" />Đối chiếu bằng chứng</div>
        <h2 id="dr-title">Thông tin trích dẫn{lb && <> <Tag>{lb}</Tag></>}</h2>
        <p className="stamp">Đọc nguồn trong ngữ cảnh, không rời trang đang xem.</p>
      </div>
      <button type="button" className="icon-btn" data-a="drawer-close" data-arg="" aria-label="Đóng thông tin trích dẫn" id="dr-close"><Ic n="x" /></button>
    </div>
  );
}

/** A citation returned by the backend: synthetic, with the provenance the API supplied. */
function ApiCitationBody({ ctl }: Pick<ViewProps, "ctl">) {
  const x = ctl.S.d;
  const turn = ctl.S.chat.turns.find((t) => String(t.id) === x?.loc);
  const c = turn && "api" in turn ? turn.api.citations.find((y) => y.label === x?.lb) : undefined;
  if (!turn || !("api" in turn) || !c) {
    return <div className="notice neutral"><strong>Không thể mở trích dẫn</strong>Trích dẫn này không có trong câu trả lời của phiên hiện tại.</div>;
  }
  return (
    <>
      <div className="tags"><Tag cls="synthetic">SYNTHETIC</Tag>{turn.api.labels.map((l) => <Tag key={l} cls="neutral">{l}</Tag>)}</div>
      <p className="drawer-title">{c.source_label}</p>
      <div className="notice neutral"><strong>Không phải nguồn HUST</strong>Đây là dữ liệu tổng hợp do backend STAGING trả về. Không dùng để suy ra điều kiện của bất kỳ chương trình hay chu kỳ nào.</div>
      <dl className="meta">
        <dt>Vị trí trích dẫn</dt><dd>{locatorsText(c.span_refs)}</dd>
        <dt>Citation ID</dt><dd className="mono">{c.anchor.citation_id}</dd>
        <dt>Chunk</dt><dd className="mono">{c.anchor.chunk_id}</dd>
        <dt>Build</dt><dd className="mono">{c.anchor.build_id}</dd>
        <dt>Trace</dt><dd className="mono">{turn.api.trace_id}</dd>
      </dl>
      <div className="excerpt"><strong>Đoạn trích</strong><p style={{ marginTop: 4 }}>{c.excerpt}</p></div>
    </>
  );
}

function SourceBody({ ctl, m }: ViewProps) {
  const S = ctl.S, x = S.d;
  const d: Doc | undefined = x ? SYN[x.src] || m.byDoc[x.src] : undefined;
  if (!x || !d) return null;
  const ref = x.loc ? m.refLookup(x.src, x.loc) : null;
  const related = d.synthetic ? [] : m.D.docs.filter((o) => o.pid === d.pid && o.id !== d.id && o.adm === "ADMITTED").slice(0, 4);
  const sup = d.synthetic ? null : m.supersededBy(d.id);
  const locTxt = x.loc ? x.loc + (ref?.name ? ", " + ref.name : "") + (d.fmt === "HTML" ? " · nguồn HTML không có số trang" : "") : d.synthetic ? "Mục mẫu" : "Chưa chọn vị trí cụ thể";
  const locState = d.synthetic || !x.loc ? "Không áp dụng" : ref?.ok ? "Đã đối chiếu thủ công với tệp lưu trữ" : "Theo coverage matrix · chưa đối chiếu thủ công";
  return (
    <>
      <div className="tags"><TierTag t={d.tier} /><Tag cls="neutral">{d.id}</Tag></div>
      {!d.synthetic && (
        <p className="tiers">
          <span className="sr-only">Phân loại nguồn: </span>
          {["hust", "reg", "partner"].map((t, i) => (
            <span key={t}>{i > 0 && " · "}{t === d.tier ? <b>{TIER[t]}<span className="sr-only"> (nguồn này)</span></b> : TIER[t]}</span>
          ))}
        </p>
      )}
      <p className="drawer-title">{d.title}</p>
      {sup && <div className="notice neutral"><strong>Đã được thay thế bởi {sup}</strong>Chỉ để tham khảo lịch sử.</div>}
      {S.access === "restricted" ? (
        <div className="notice neutral"><strong>Nguồn bị hạn chế truy cập</strong>Bạn chưa có quyền xem nội dung nguồn này. Yêu cầu quyền từ đơn vị quản lý trước khi đối chiếu.</div>
      ) : S.access === "broken" ? (
        <div className="notice neutral"><strong>Không thể mở trích dẫn</strong>Liên kết hoặc vị trí trích dẫn không còn khả dụng. Không dùng nội dung này để xác nhận một điều kiện.</div>
      ) : (
        <>
          <div className="excerpt"><strong>Đoạn trích</strong><p style={{ marginTop: 4 }}>{d.synthetic ? "Ví dụ mẫu, không có nội dung thật." : "Chưa có đoạn trích đã duyệt. Bản này chỉ hiển thị metadata của nguồn; backend chưa có contract trích dẫn cho nguồn HUST."}</p></div>
          {d.url ? (
            <div className="actions"><a className="btn" href={d.url} target="_blank" rel="noopener noreferrer">Mở nguồn gốc <Ic n="out" /><span className="sr-only"> (mở tab mới)</span></a><LinkState audit={d.linkAudit} /></div>
          ) : !d.synthetic && <p className="stamp">Liên kết gốc không hiển thị trong bản này.</p>}
        </>
      )}
      {!d.synthetic && (
        <section className="trust-list" aria-labelledby="dr-trust">
          <h3 id="dr-trust">Mức độ tin cậy của nguồn này</h3>
          <ul>
            <li><strong>Loại nguồn</strong>{d.tier === "partner" ? "Tài liệu của đơn vị đối tác, không phải văn bản của HUST." : "Văn bản do HUST ban hành hoặc đăng tải."}</li>
            <li><strong>Nội dung</strong>{CONTENT_TEXT[d.ver] ?? "Chưa được ghi nhận là đã xác minh nội dung."}</li>
            <li><strong>Kỳ tuyển</strong>Chỉ áp dụng cho {m.cycleOf(d)}. Chưa xác minh còn áp dụng cho kỳ tuyển hiện tại.</li>
            <li><strong>Mâu thuẫn</strong>Chưa có mâu thuẫn đã được xác nhận để hiển thị cho người học.</li>
          </ul>
        </section>
      )}
      <dl className="meta">
        <dt>Đơn vị ban hành</dt><dd>{textOrUnverified(d.issuer)}</dd>
        <dt>Loại văn bản</dt><dd>{docKindText(d)}</dd>
        <dt>Ngày công bố</dt><dd>{dateText(d.pub)}</dd>
        <dt>Ngày hiệu lực</dt><dd>{dateText(d.eff)}</dd>
        <dt>Chu kỳ áp dụng</dt><dd>{d.synthetic ? d.cycle : m.cycleOf(d)}</dd>
        <dt>Vị trí trích dẫn</dt><dd>{locTxt}</dd>
        <dt>Đối chiếu vị trí</dt><dd>{locState}</dd>
        {d.sha && <><dt>SHA-256</dt><dd className="mono">{d.sha}…</dd></>}
      </dl>
      {d.synthetic ? <Tag cls="synthetic">VÍ DỤ MẪU · SYNTHETIC</Tag> : (
        <div className="tags"><Tag cls="neutral">Xác minh nội dung: {d.ver}</Tag><Tag cls="neutral">Admission: {d.adm}</Tag><Tag cls="neutral">QA: NOT_VERIFIED</Tag><Tag cls="neutral">Chỉ mục: NOT_INDEXED</Tag></div>
      )}
      <label className="field sim">Kiểm thử quyền truy cập (mô phỏng, chỉ đổi cách hiển thị)
        <select id="dr-access" data-f="dr-access" value={S.access} onChange={ctl.field}>
          <option value="available">Nguồn có thể xem</option><option value="restricted">Nguồn bị hạn chế</option><option value="broken">Liên kết không khả dụng</option>
        </select>
      </label>
      {related.length > 0 && (
        <div>
          <h3 style={{ marginBottom: 4 }}>Nguồn khác cùng chương trình</h3>
          {related.map((o) => (
            <div className="row" key={o.id}>
              <div className="row-main"><span className="tags"><TierTag t={o.tier} /></span><small style={{ marginTop: 3 }}>{o.id} · {o.title} · {m.cycleOf(o)}</small></div>
              <Btn a="cite" arg={o.id + "||"} aria-label={"Mở " + o.id}>Mở</Btn>
            </div>
          ))}
        </div>
      )}
      {!d.synthetic && <div className="notice neutral"><strong>Đúng nguồn, đúng chu kỳ</strong>Nguồn này chỉ áp dụng cho {m.cycleOf(d)} của {d.pid}. Không dùng để suy ra điều kiện của chương trình hoặc chu kỳ khác.</div>}
    </>
  );
}

export function Drawer({ ctl, m }: ViewProps) {
  const S = ctl.S;
  if (!S.d) return null;
  return (
    <>
      <div className="overlay" data-a="drawer-close" data-arg="" inert={S.help} />
      <div className="drawer" role="dialog" inert={S.help} aria-modal="true" aria-labelledby="dr-title" tabIndex={-1}>
        <DrawerHead lb={S.d.lb} />
        {S.d.src === API_SOURCE ? <ApiCitationBody ctl={ctl} /> : <SourceBody ctl={ctl} m={m} />}
      </div>
    </>
  );
}

export function Help() {
  return (
    <>
      <div className="overlay" data-a="help-close" data-arg="" />
      <div className="drawer" role="dialog" aria-modal="true" aria-labelledby="hp-title" tabIndex={-1}>
        <div className="drawer-head">
          <h2 id="hp-title">Cách xác minh trong ScholarLens</h2>
          <button type="button" className="icon-btn" data-a="help-close" data-arg="" aria-label="Đóng trợ giúp" id="hp-close"><Ic n="x" /></button>
        </div>
        <h3>Trạng thái câu trả lời trong Chat AI</h3>
        <dl className="meta">
          <dt>ANSWER</dt><dd>Có dẫn chứng từ dữ liệu tổng hợp của backend.</dd>
          <dt>CLARIFY</dt><dd>Thiếu chương trình hoặc chu kỳ, hoặc backend cần câu hỏi rõ hơn.</dd>
          <dt>ABSTAIN</dt><dd>Dữ liệu tổng hợp chưa đủ để trả lời. Không nói gì về quy định HUST.</dd>
          <dt>API ERROR</dt><dd>Lỗi hệ thống, không liên quan đến bằng chứng. Có thể thử lại.</dd>
          <dt>E1, E2</dt><dd>Trích dẫn do backend trả về, trên dữ liệu tổng hợp.</dd>
          <dt>N1, N2</dt><dd>Nơi đọc trong nguồn HUST, tra từ metadata, không do backend tạo.</dd>
        </dl>
        <h3>Trạng thái dữ liệu nguồn</h3>
        <dl className="meta">
          <dt>UNKNOWN</dt><dd>Chưa có tiêu chí đã trích và duyệt. Không có nghĩa là không đạt.</dd>
          <dt>PARTIAL</dt><dd>Nguồn chỉ bao phủ một phần.</dd>
          <dt>NOT_FOUND</dt><dd>Chưa tìm thấy trong nguồn của phạm vi. Không có nghĩa là không có quy định.</dd>
          <dt>MISSING</dt><dd>Thiếu tài liệu cho nhóm thông tin này.</dd>
          <dt>NOT_VERIFIED</dt><dd>Chưa có provenance bất biến để hiển thị như số liệu đã xác minh.</dd>
          <dt>SYNTHETIC</dt><dd>Ví dụ mẫu hoặc dữ liệu tổng hợp, không phải dữ liệu HUST.</dd>
          <dt>TEST_DOUBLE</dt><dd>Mô hình thử nghiệm của backend, không phải mô hình ngôn ngữ thật.</dd>
        </dl>
        <div className="notice neutral"><strong>Prototype học thuật độc lập</strong>Không phải dịch vụ chính thức của HUST. Chỉ Chat AI gọi backend, và backend đó chạy trên dữ liệu tổng hợp. Các màn khác đọc snapshot metadata tĩnh. Không có gì được lưu lại.</div>
      </div>
    </>
  );
}

export function NavList({ ctl, m, where, email, isLocal }: ViewProps & { where: "sidebar" | "sheet"; email: string; isLocal: boolean }) {
  const S = ctl.S, admin = m.D.admin !== null && ["sources", "source", "approval", "builds"].includes(S.r);
  const it = (r: string, ico: string, label: string, right?: string | number, current?: boolean) => (
    <button key={r} type="button" className="nav-item" data-a="nav" data-arg={r} aria-current={(current ?? S.r === r) ? "page" : undefined}>
      <Ic n={ico} /><span>{label}</span>{right != null && <span className="nav-count">{right}</span>}
    </button>
  );
  const canSwitch = ctl.canAdmin;
  return (
    <>
      <button type="button" className="brand" data-a="nav" data-arg={admin ? "sources" : "chat"} aria-label="ScholarLens HUST, về trang đầu">
        <span className="brand-mark"><Ic n="cap" /></span><span className="brand-name">ScholarLens ·<br /><span>HUST</span></span>
      </button>
      {admin && (
        <button type="button" className="switch" data-a="nav" data-arg="explore" title="Chuyển sang không gian học viên">
          <span className="sr-only">Chuyển sang không gian học viên. Đang ở: </span>
          <span className="avatar" style={{ width: 26, height: 26 }}><Ic n="shield" /></span>
          <span><strong>Không gian quản trị</strong><small>Quản trị minh họa</small></span>
          <Ic n="updown" />
        </button>
      )}
      {admin && <p className="nav-label">Quản lý tri thức</p>}
      <nav aria-label="Điều hướng chính">
        {admin ? (
          <>
            {it("sources", "lib", "Danh mục nguồn", m.D.counts.docs)}
            {it("source", "check", "Chi tiết nguồn & QA")}
            {it("approval", "check", "Phê duyệt phạm vi")}
            {it("builds", "layers", "Bản dựng chỉ mục")}
          </>
        ) : (
          <>
            {it("explore", "compass", "Khám phá", undefined, primaryOf(S.r) === "explore")}
            {it("chat", "chat", "Chat AI", undefined, primaryOf(S.r) === "chat")}
          </>
        )}
      </nav>
      <div className="side-bottom">
        <button type="button" className="nav-item" data-a="help" data-arg={where}><Ic n="shield" /><span>Cách xác minh nguồn</span></button>
        {canSwitch && (
          <button type="button" className="nav-item" data-a="nav" data-arg={admin ? "explore" : "sources"}>
            <Ic n={admin ? "compass" : "shield"} /><span>{admin ? "Về không gian học viên" : "Không gian quản trị"}</span><Ic n="out" />
          </button>
        )}
        <div className="profile">
          <span className="avatar">{admin ? "QT" : "HV"}</span>
          <span className="profile-id">{email}<small>{admin ? "Quản trị minh họa" : "Tài khoản được mời"}{!isLocal && <> · <a href="/api/auth/signout">Đăng xuất</a></>}</small></span>
          {where === "sidebar" && <button type="button" className="icon-btn" data-a="collapse" data-arg="" aria-label="Thu gọn sidebar"><Ic n="panel" /></button>}
        </div>
      </div>
    </>
  );
}
