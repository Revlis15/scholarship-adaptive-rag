import { ROUTES, dateText, docKindText, docType, formatText, textOrUnverified, type Doc } from "@/lib/r3/model";
import type { ReactNode } from "react";
import { Btn, FilterSelect, Ic, LinkState, Tag, TierTag, type ViewProps } from "./ui";
import type { ViewerInfo } from "./App";

const QA_NOTE = "Kết quả Gate C chưa có run_id, hash và phương pháp bất biến nên không hiển thị như số liệu đã xác minh.";
const MUTED = { fontSize: 13, color: "var(--muted)" } as const;

export function Sources({ ctl, m }: ViewProps) {
  const f = ctl.S.reg, D = m.D;
  const rows = D.docs.filter((d) => {
    if (f.pid && d.pid !== f.pid) return false;
    if (f.tier && d.tier !== f.tier) return false;
    if (f.type && docType(d.type) !== f.type) return false;
    if (f.adm && d.adm !== f.adm) return false;
    if (f.q && !(d.id + " " + d.title + " " + d.issuer + " " + d.pid + " " + m.cycleOf(d)).toLowerCase().includes(f.q.toLowerCase())) return false;
    return true;
  });
  const per = 10, pages = Math.max(1, Math.ceil(rows.length / per));
  if (f.page > pages) f.page = pages;
  const view = rows.slice((f.page - 1) * per, f.page * per);
  const uniq = (fn: (d: Doc) => string) => D.docs.map(fn).filter((v, i, a) => v && a.indexOf(v) === i).sort();
  return (
    <>
      <header className="heading">
        <div className="eyebrow"><Ic n="shield" />Quản trị minh họa</div>
        <h1 tabIndex={-1}>Nguồn cơ hội quốc tế HUST</h1>
        <p>Tách riêng thẩm quyền ban hành, chu kỳ và ba trạng thái QA, Admission, Chỉ mục.</p>
      </header>
      <div className="stack">
        <div className="grid-3">
          <div className="tile"><small>01 Parsing QA</small><strong>NOT_VERIFIED</strong><small>{QA_NOTE}</small></div>
          <div className="tile"><small>02 Admission ({D.counts.docs} bản ghi tài liệu)</small><strong>{D.counts.admitted} ADMITTED · {D.counts.pending} PENDING · {D.counts.rejected} REJECTED</strong><small>Theo manifest.</small></div>
          <div className="tile"><small>03 Chỉ mục</small><strong>NOT_INDEXED</strong><small>Chưa có bản dựng đã ký.</small></div>
        </div>
        <p className="stamp">ADMITTED không có nghĩa QA đã đạt. QA PASS không có nghĩa đã vào chỉ mục.</p>
        <div className="tags">
          <Tag cls="tier-hust">Thông báo HUST {D.counts.tHust}</Tag>
          <Tag cls="tier-reg">Quy định HUST {D.counts.tReg}</Tag>
          <Tag cls="tier-partner">Tài liệu đối tác {D.counts.tPartner}</Tag>
          <span className="stamp">Tính trên {D.counts.admitted} nguồn ADMITTED</span>
        </div>
        <section className="card">
          <label className="field"><span className="sr-only">Tìm nguồn</span><input type="search" id="reg-q" data-f="reg-q" value={f.q} onChange={ctl.field} placeholder="Tìm theo mã nguồn, tên tài liệu hoặc đơn vị ban hành..." /></label>
          <div className="filters">
            <FilterSelect ctl={ctl} id="reg-pid" label="Program ID" opts={uniq((d) => d.pid)} val={f.pid} />
            <FilterSelect ctl={ctl} id="reg-tier" label="Loại nguồn" opts={[{ v: "hust", t: "Thông báo HUST" }, { v: "reg", t: "Quy định HUST" }, { v: "partner", t: "Tài liệu đối tác" }]} val={f.tier} />
            <FilterSelect ctl={ctl} id="reg-type" label="Loại văn bản" opts={uniq((d) => docType(d.type))} val={f.type} />
            <FilterSelect ctl={ctl} id="reg-adm" label="Admission" opts={["ADMITTED", "PENDING", "REJECTED"]} val={f.adm} />
          </div>
        </section>
        <section className="card">
          <div className="table-wrap">
            <table>
              <caption className="sr-only">Danh mục nguồn</caption>
              <thead><tr><th scope="col">Nguồn / đơn vị ban hành</th><th scope="col">Loại nguồn</th><th scope="col">Program · chu kỳ</th><th scope="col">SHA-256</th><th scope="col">QA</th><th scope="col">Admission</th><th scope="col">Chỉ mục</th></tr></thead>
              <tbody>
                {view.map((d) => {
                  const sup = m.supersededBy(d.id);
                  return (
                    <tr key={d.id}>
                      <td data-label="Nguồn"><div><Btn a="open-source" arg={d.id} cls="link">{d.title}</Btn><small>{[textOrUnverified(d.issuer), d.id, formatText(d)].filter(Boolean).join(" · ")}</small>{sup && <Tag cls="neutral">Đã được thay thế bởi {sup}</Tag>}</div></td>
                      <td data-label="Loại nguồn"><TierTag t={d.tier} /></td>
                      <td data-label="Program · chu kỳ"><div>{d.pid}<small>{m.cycleOf(d)}</small></div></td>
                      <td data-label="SHA-256"><span className="mono">{d.ver === "DOWNLOAD_FAILED" ? "Không có tệp" : d.sha + "…"}</span></td>
                      <td data-label="QA"><Tag cls="neutral">{d.adm === "ADMITTED" ? "NOT_VERIFIED" : "Chưa chạy"}</Tag></td>
                      <td data-label="Admission"><Tag cls="neutral">{d.adm}</Tag></td>
                      <td data-label="Chỉ mục"><Tag cls="neutral">NOT_INDEXED</Tag></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          {rows.length === 0 && <p className="empty">Không tìm thấy nguồn phù hợp với bộ lọc.</p>}
          <div className="pager">
            <span aria-live="polite">Hiển thị {view.length} / {rows.length} bản ghi · Trang {f.page}/{pages} · Dữ liệu chỉ đọc</span>
            <span className="actions">
              <Btn a="reg-page" arg={f.page - 1} disabled={f.page <= 1}>Trang trước</Btn>
              <Btn a="reg-page" arg={f.page + 1} disabled={f.page >= pages}>Trang sau</Btn>
            </span>
          </div>
        </section>
        <p className="stamp">Đăng ký nguồn, phê duyệt và xuất bản nằm ngoài phạm vi phiên bản này.</p>
      </div>
    </>
  );
}

function Anomaly({ m }: Pick<ViewProps, "m">) {
  const a = m.D.admin?.anomaly;
  if (!a) return null;
  return (
    <section className="card">
      <div className="tags">{a.tags.map((t) => <Tag key={t} cls="neutral">{t}</Tag>)}</div>
      <h2 style={{ margin: "8px 0" }}>Điểm bất thường về mốc nộp</h2>
      <p className="stamp" style={{ marginBottom: 10 }}>Chỉ hiển thị cho quản trị. Các bước và đơn vị khác nhau được tách riêng; đây chưa phải mâu thuẫn đã kết luận.</p>
      <div className="table-wrap">
        <table>
          <thead><tr><th scope="col">Bước</th><th scope="col">Đơn vị</th><th scope="col">Nguyên văn nguồn</th><th scope="col">Vị trí</th></tr></thead>
          <tbody>
            {a.rows.map((r, i) => (
              <tr key={i}><td data-label="Bước">{r[0]}</td><td data-label="Đơn vị">{r[1]}</td><td data-label="Nguyên văn">{r[2]}</td><td data-label="Vị trí"><span className="mono">{r[3]}</span></td></tr>
            ))}
          </tbody>
        </table>
      </div>
      <ul style={{ marginTop: 10, fontSize: 13, display: "flex", flexDirection: "column", gap: 4 }}>{a.notes.map((n) => <li key={n}>{n}</li>)}</ul>
    </section>
  );
}
function anomalyHit(m: ViewProps["m"], d: Doc) {
  const id = m.D.admin?.anomaly.id;
  return m.D.issues.some((i) => i.id === id && i.sources.includes(d.id));
}

export function SourceDetail({ ctl, m }: ViewProps) {
  const d = m.byDoc[ctl.S.s];
  const iss = m.D.issues.filter((i) => i.sources.includes(d.id) && i.id !== m.D.admin?.anomaly.id);
  const sup = m.supersededBy(d.id);
  return (
    <>
      <header className="heading">
        <div className="eyebrow"><Ic n="shield" />Quản trị minh họa</div>
        <h1 tabIndex={-1}>Chi tiết nguồn &amp; kiểm tra QA</h1>
        <p>Parsing QA, Admission và Chỉ mục là ba trạng thái độc lập.</p>
      </header>
      <div className="stack">
        <section className="card">
          <div className="tags" style={{ marginBottom: 6 }}><TierTag t={d.tier} />{sup && <Tag cls="neutral">Đã được thay thế bởi {sup}</Tag>}</div>
          <h2>{d.id} · {d.title}</h2>
          <p className="stamp" style={{ marginTop: 4 }}>{textOrUnverified(d.issuer)} · {m.cycleOf(d)} · {docKindText(d)}</p>
        </section>
        <div className="grid-3">
          <div className="tile"><small>QA</small><strong>{d.adm === "ADMITTED" ? "NOT_VERIFIED" : "Chưa chạy"}</strong><small>Chưa có kết quả được xác nhận.</small></div>
          <div className="tile"><small>Admission</small><strong>{d.adm}</strong><small>Theo manifest.</small></div>
          <div className="tile"><small>Chỉ mục</small><strong>NOT_INDEXED</strong><small>Chưa có bản dựng đã ký.</small></div>
        </div>
        <div className="grid-2">
          <section className="card">
            <h2 style={{ marginBottom: 10 }}>Định danh &amp; provenance</h2>
            <dl className="meta"><dt>Program ID</dt><dd>{d.pid}</dd><dt>Chu kỳ áp dụng</dt><dd>{m.cycleOf(d)}</dd><dt>Ngày công bố</dt><dd>{dateText(d.pub)}</dd><dt>Ngày hiệu lực</dt><dd>{dateText(d.eff)}</dd><dt>Xác minh nội dung</dt><dd>{d.ver}</dd><dt>SHA-256</dt><dd className="mono">{d.sha}…</dd></dl>
          </section>
          <section className="card">
            <h2 style={{ marginBottom: 8 }}>Parsing QA</h2>
            <Tag cls="neutral">NOT_VERIFIED</Tag>
            <p style={{ margin: "8px 0", ...MUTED }}>{QA_NOTE} Cần có run_id, hash đầu vào, phiên bản parser, phương pháp và xác nhận của chủ dự án trước khi hiển thị số liệu.</p>
            <p className="stamp">Không có thao tác hạ mức QA.</p>
          </section>
        </div>
        <section className="card">
          <h2 style={{ marginBottom: 6 }}>Văn bản nguồn</h2>
          <p style={{ marginBottom: 10, ...MUTED }}>Không hiển thị văn bản thô trong bản này. Đối chiếu với tệp gốc khi rà soát.</p>
          <div className="actions">
            <Btn a="cite" arg={d.id + "||"}>Xem metadata nguồn</Btn>
            {d.url && <a className="btn" href={d.url} target="_blank" rel="noopener noreferrer">Mở tệp gốc <Ic n="out" /></a>}
          </div>
          {d.url && <LinkState audit={d.linkAudit} />}
        </section>
        {anomalyHit(m, d) && <Anomaly m={m} />}
        {iss.length > 0 && (
          <section className="card">
            <h2 style={{ marginBottom: 6 }}>Vấn đề mở khác</h2>
            {iss.map((i) => (
              <div className="row" key={i.id}>
                <div className="row-main"><strong>{i.id}</strong><small>{i.sources.join(", ")}</small></div>
                <span className="tags"><Tag cls="neutral">{i.type}</Tag><Tag cls="neutral">{i.status}</Tag></span>
              </div>
            ))}
          </section>
        )}
        <div className="actions">
          <Btn a="nav" arg="approval" cls="btn primary">Xem xét phạm vi</Btn>
          <Btn a="nav" arg="sources">Quay lại Danh mục nguồn</Btn>
        </div>
      </div>
      <p className="foot">Mọi thay đổi mất khi tải lại trang.</p>
    </>
  );
}

function checksFor(m: ViewProps["m"], d: Doc) {
  const has = anomalyHit(m, d), id = m.D.admin?.anomaly.id;
  const nc = "Chưa kiểm tra trong bản này.";
  return [
    ["B01", "Định danh nguồn", d.ver === "DOWNLOAD_FAILED" ? "Không tải được tệp." : "Mã và SHA-256 có trong manifest.", d.ver === "DOWNLOAD_FAILED" ? "HOLD" : "PASS"],
    ["B02", "Thẩm quyền ban hành", nc, "NOT_CHECKED"], ["B03", "Phạm vi chương trình", nc, "NOT_CHECKED"],
    ["B04", "Chu kỳ", "Manifest ghi " + m.cycleOf(d) + "; chưa kiểm tra theo gate.", "NOT_CHECKED"], ["B05", "Phiên bản và thay thế", nc, "NOT_CHECKED"],
    ["B06", "Chất lượng trích xuất", "Kết quả Gate C chưa có provenance bất biến.", "NOT_VERIFIED"], ["B07", "Khả năng truy vết", nc, "NOT_CHECKED"],
    ["B08", "Mâu thuẫn trọng yếu", has ? id + " đang là CONFLICT_CANDIDATE, chưa giải quyết." : nc, has ? "HOLD" : "NOT_CHECKED"],
    ["B09", "Quyền sử dụng", nc, "NOT_CHECKED"], ["B10", "Vai trò và quyết định theo phạm vi", nc, "NOT_CHECKED"],
  ];
}

export function Approval({ ctl, m }: ViewProps) {
  const d = m.byDoc[ctl.S.s], a = ctl.S.ap;
  const checks = checksFor(m, d);
  const blocked = checks.some((c) => c[3] !== "PASS");
  const opts = [["HOLD", "HOLD · Tạm giữ", "Chờ sửa lỗi hoặc bổ sung bằng chứng."], ["DEFER", "DEFER · Hoãn quyết định", "Chưa đủ điều kiện xem xét ở thời điểm hiện tại."], ["REJECT", "REJECT · Từ chối", "Không đưa nguồn vào phạm vi được duyệt."], ["APPROVE_SCOPED", "APPROVE_SCOPED · Duyệt có phạm vi", "Bị chặn: còn HOLD, NOT_VERIFIED hoặc NOT_CHECKED."]];
  const valid = a.reason.trim().length >= 10;
  return (
    <>
      <header className="heading">
        <div className="eyebrow"><Ic n="shield" />Quản trị minh họa</div>
        <h1 tabIndex={-1}>Phê duyệt theo phạm vi</h1>
        <p>Quyết định chỉ áp dụng cho đúng nguồn, chương trình và chu kỳ được ghi rõ.</p>
      </header>
      <div className="stack">
        <div className="notice"><strong>Chỉ mô phỏng trong phiên</strong>Không ghi dữ liệu backend. Quyết định trong phiên không đổi Admission, QA hay Chỉ mục.</div>
        <section className="card">
          <div className="tags" style={{ marginBottom: 6 }}><TierTag t={d.tier} /><Tag cls="neutral">QA NOT_VERIFIED</Tag><Tag cls="neutral">Admission {d.adm}</Tag><Tag cls="neutral">Index NOT_INDEXED</Tag></div>
          <h2>{d.id} · {d.title}</h2>
          <p className="stamp">{textOrUnverified(d.issuer)} · Program {d.pid} · {m.cycleOf(d)}</p>
        </section>
        <section className="card">
          <h2>B01–B10 · Checklist rà soát minh họa</h2>
          <p style={{ margin: "6px 0 4px", ...MUTED }}>Nhãn tạm thời, chưa đối chiếu định nghĩa B gốc; không phải chính sách đã chứng nhận của HUST. Mọi trạng thái khác PASS đều chặn APPROVE_SCOPED.</p>
          {checks.map((c) => <div className="row" key={c[0]}><div className="row-main"><strong>{c[0]} · {c[1]}</strong><small>{c[2]}</small></div><Tag cls="neutral">{c[3]}</Tag></div>)}
        </section>
        <div className="grid-2">
          <form className="card stack" data-form="approval" onSubmit={ctl.submit}>
            <h2>Quyết định mô phỏng</h2>
            <dl className="meta"><dt>Nguồn</dt><dd>{d.id}</dd><dt>Program</dt><dd>{d.pid}</dd><dt>Chu kỳ</dt><dd>{m.cycleOf(d)}</dd></dl>
            <label className="field">Vai trò đề xuất
              <select id="ap-role" data-f="ap-role" value={a.role} onChange={ctl.field}><option value="">Chưa chọn</option><option value="PRIMARY">PRIMARY</option><option value="SUPPORTING">SUPPORTING</option></select>
            </label>
            <fieldset>
              <legend>Quyết định</legend>
              {opts.map((o) => {
                const dis = o[0] === "APPROVE_SCOPED" && blocked;
                return (
                  <label key={o[0]} className={"radio" + (dis ? " blocked" : "")}>
                    <input type="radio" name="decision" id={"ap-" + o[0]} data-f="ap-decision" value={o[0]} checked={a.decision === o[0]} onChange={ctl.field} disabled={dis} aria-describedby={dis ? "ap-block" : undefined} />
                    <span><strong>{o[1]}</strong><small id={dis ? "ap-block" : undefined}>{o[2]}</small></span>
                  </label>
                );
              })}
            </fieldset>
            <label className="field">Lý do quyết định
              <textarea id="ap-reason" data-f="ap-reason" minLength={10} value={a.reason} onChange={ctl.field} placeholder="Ít nhất 10 ký tự; không nhập dữ liệu thật" />
            </label>
            {a.confirm ? (
              <div className="notice neutral" role="group" aria-labelledby="ap-confirm-title" aria-describedby="ap-confirm-desc">
                <strong id="ap-confirm-title">Ghi nhận {a.decision} cho {d.id}?</strong>
                <span id="ap-confirm-desc">Chỉ mô phỏng trong phiên, không đổi Admission hay Chỉ mục.</span>
                <div className="actions" style={{ marginTop: 8 }}><Btn a="ap-commit" cls="btn primary">Ghi nhận</Btn><Btn a="ap-cancel">Hủy</Btn></div>
              </div>
            ) : (
              <div className="actions"><button type="submit" className="btn primary" disabled={!valid}>Xác nhận quyết định minh họa</button></div>
            )}
          </form>
          <aside className="card stack" aria-label="Quyết định trong phiên">
            <h2>Quyết định trong phiên</h2>
            <p role="status" style={{ fontSize: 13, overflowWrap: "anywhere" }}>{a.record || "Chưa ghi nhận quyết định trong phiên."}</p>
            <p className="stamp">Nội dung lý do hoặc vai trò không thay thế kiểm tra. Không có tùy chọn bỏ qua điều kiện.</p>
            <div className="actions"><Btn a="nav" arg="source">Quay lại kiểm tra QA</Btn><Btn a="nav" arg="builds">Xem bản dựng</Btn></div>
          </aside>
        </div>
      </div>
      <p className="foot">Mọi thay đổi mất khi tải lại trang.</p>
    </>
  );
}

export function Builds({ m }: Pick<ViewProps, "m">) {
  const rows = [["Parsing QA", "Kết quả Gate C chưa có provenance bất biến", "NOT_VERIFIED"], ["Rà soát cấu trúc bảng", "Cần người duyệt theo từng bảng", "Chờ người duyệt"], ["Chữ ký manifest (Gate E)", "Cần người ký owner và steward thật; chưa được cung cấp", "Bị chặn"], ["Duyệt phạm vi nguồn", "Xem Phê duyệt phạm vi", "Chưa kiểm tra"]];
  const admin = m.D.admin;
  return (
    <>
      <header className="heading">
        <div className="eyebrow"><Ic n="shield" />Quản trị minh họa</div>
        <h1 tabIndex={-1}>Bản dựng chỉ mục</h1>
        <p>Bản dựng gắn với một snapshot corpus và manifest đã ký.</p>
      </header>
      <div className="stack">
        <section className="card">
          <h2 style={{ marginBottom: 10 }}>{admin?.corpusName}</h2>
          <dl className="meta"><dt>Ngày snapshot</dt><dd>{admin?.corpusDate}</dd><dt>Số nguồn ADMITTED</dt><dd>{m.D.counts.admitted}</dd><dt>Mã gốc corpus</dt><dd className="mono">{admin?.corpusRoot}</dd></dl>
        </section>
        <section className="card">
          <h2>Chưa có bản dựng đã ký</h2>
          <p style={{ margin: "7px 0 12px", ...MUTED }}>Không có manifest được ký nên không có bản dựng hiện hành. Câu trả lời ở màn Hỏi trợ lý đến từ dữ liệu tổng hợp, không đến từ chỉ mục này.</p>
          <div className="actions">
            <button type="button" className="btn" disabled aria-describedby="pub-note">Xuất bản</button>
            <span id="pub-note" className="stamp">Bị chặn cho tới khi đủ các điều kiện bên dưới.</span>
          </div>
        </section>
        <section className="card">
          <h2>Điều kiện trước khi dựng</h2>
          {rows.map((r) => <div className="row" key={r[0]}><div className="row-main"><strong>{r[0]}</strong><small>{r[1]}</small></div><Tag cls="neutral">{r[2]}</Tag></div>)}
        </section>
        <div className="notice neutral"><strong>Lưu ý</strong>Sai chương trình hoặc chu kỳ sẽ chặn xuất bản mô phỏng. Không tự tạo ID người ký.</div>
        <div className="actions"><Btn a="nav" arg="sources">Xem Danh mục nguồn</Btn><Btn a="nav" arg="approval">Xem Phê duyệt phạm vi</Btn></div>
      </div>
      <p className="foot">Mọi thay đổi mất khi tải lại trang.</p>
    </>
  );
}

/** Navigation of the read-only admin shell, in the sidebar and in the narrow-screen sheet. */
export function AdminNav({ ctl, m, where, viewer }: ViewProps & { where: "sidebar" | "sheet"; viewer: ViewerInfo | null }) {
  const it = (r: string, ico: string, label: string, right?: number) => (
    <button key={r} type="button" className="nav-item" data-a="nav" data-arg={r} aria-current={ctl.S.r === r ? "page" : undefined}>
      <Ic n={ico} /><span>{label}</span>{right != null && <span className="nav-count">{right}</span>}
    </button>
  );
  return (
    <>
      <button type="button" className="brand" data-a="nav" data-arg="sources" aria-label="ScholarLens HUST, về trang đầu">
        <span className="brand-mark"><Ic n="cap" /></span><span className="brand-name">Scholar<span>Lens</span> · HUST</span>
      </button>
      <button type="button" className="switch" data-a="nav" data-arg="explore" title="Chuyển sang không gian học viên">
        <span className="sr-only">Chuyển sang không gian học viên. Đang ở: </span>
        <span className="avatar" style={{ width: 26, height: 26 }}><Ic n="shield" /></span>
        <span><strong>Không gian quản trị</strong><small>Quản trị minh họa</small></span>
        <Ic n="updown" />
      </button>
      <p className="nav-label">Quản lý tri thức</p>
      <nav aria-label="Điều hướng chính">
        {it("sources", "lib", "Danh mục nguồn", m.D.counts.docs)}
        {it("source", "check", "Chi tiết nguồn & QA")}
        {it("approval", "check", "Phê duyệt phạm vi")}
        {it("builds", "layers", "Bản dựng chỉ mục")}
      </nav>
      <div className="side-bottom">
        <button type="button" className="nav-item" data-a="help" data-arg={where}><Ic n="shield" /><span>Cách xác minh nguồn</span></button>
        <button type="button" className="nav-item" data-a="nav" data-arg="explore"><Ic n="compass" /><span>Về không gian học viên</span><Ic n="out" /></button>
        {viewer && (
          <div className="profile">
            <span className="avatar">QT</span>
            <span className="profile-id">{viewer.email}<small>Quản trị minh họa · <Btn a="signout" cls="link">Đăng xuất</Btn></small></span>
            {where === "sidebar" && <button type="button" className="icon-btn" data-a="collapse" data-arg="" aria-label="Thu gọn sidebar"><Ic n="panel" /></button>}
          </div>
        )}
      </div>
    </>
  );
}

/** Top bar and snapshot line of the admin shell. */
export function AdminHead({ ctl, m, synthetic, children }: ViewProps & { synthetic: boolean; children: ReactNode }) {
  return (
    <>
      <header className="topbar">
        <button type="button" className="icon-btn menu-btn" data-a="nav-open" data-arg="" aria-label="Mở điều hướng" aria-expanded={ctl.S.nav}><Ic n="menu" /></button>
        <button type="button" className="icon-btn expand-btn" data-a="collapse" data-arg="" aria-label="Mở sidebar"><Ic n="panel" /></button>
        <div className="crumbs">
          <span className="crumb-root">Quản trị</span>
          <span className="crumb-sep"><Ic n="chev" /></span>
          <strong>{ROUTES[ctl.S.r].t}</strong>
        </div>
        <div className="top-right">
          <span className="pill">{synthetic ? "STAGING" : "BETA"}</span>
          <span lang="vi"><span aria-hidden="true">VI</span><span className="sr-only">Ngôn ngữ: tiếng Việt</span></span>
          <button type="button" className="icon-btn" data-a="help" data-arg="top" aria-label="Trợ giúp"><Ic n="help" /></button>
        </div>
      </header>
      <div className="strip" role="note">
        <Ic n="flask" />
        <span><strong>ScholarLens</strong> — Đồ án nghiên cứu độc lập. Không phải kênh thông tin chính thức của HUST.
          {` ${m.D.admin?.adminStripSnapshot}; không có quyền quản trị thực.`}
          {" "}<button type="button" className="strip-more" data-a="help" data-arg="about">Giới thiệu</button></span>
      </div>
      {children}
    </>
  );
}
