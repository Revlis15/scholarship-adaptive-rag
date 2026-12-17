import { ALL_DATA_HINT, CAT, ST, citeArg, dateText, refText, scopeReachesBackend, type Model, type Programme, type Ref } from "@/lib/r3/model";
import type { Controller } from "./controller";
import { Btn, Ic, Tag, TierTag } from "./ui";

export type ViewProps = { ctl: Controller; m: Model };

function uniq<T>(xs: T[]) {
  return xs.filter((v, i, a) => a.indexOf(v) === i);
}
export function FilterSelect({ id, label, opts, val, ctl }: { id: string; label: string; opts: (string | { v: string; t: string })[]; val: string; ctl: Controller }) {
  return (
    <label className="field">
      <span className="sr-only">{label}</span>
      <select id={id} data-f={id} value={val} onChange={ctl.field}>
        <option value="">{label}: Tất cả</option>
        {opts.map((o) => {
          const v = typeof o === "string" ? o : o.v, t = typeof o === "string" ? o : o.t;
          return <option key={v} value={v}>{t}</option>;
        })}
      </select>
    </label>
  );
}

function SrcLine({ refs, m }: { refs: Ref[]; m: Model }) {
  return (
    <>
      {refs.map((r, i) => {
        const d = m.byDoc[r.src];
        return (
          <span className="src-line" key={i}>
            {d && <TierTag t={d.tier} />}
            <span className="mono">{refText(r)}</span>
            <Btn a="cite" arg={citeArg(r)} cls="link" aria-label={"Mở nguồn " + refText(r)}>Mở nguồn</Btn>
          </span>
        );
      })}
    </>
  );
}

/* Shared scope bar: same control on Chat, Eligibility, Checklist, Conflict */
export function ScopeBar({ ctl, m, chat }: ViewProps & { chat?: boolean }) {
  const S = ctl.S, p = S.p ? m.byProg[S.p] : null, cycles = p ? p.cycles : [];
  return (
    <section className="card scope" aria-label="Phạm vi">
      <label className="field">Chương trình
        <select data-f="scope-p" id="scope-p" value={S.p ?? ""} onChange={ctl.field}>
          <option value="">Chưa chọn chương trình</option>
          {m.D.programmes.map((x) => <option key={x.id} value={x.id}>{x.name} · {x.id}</option>)}
        </select>
      </label>
      <label className="field">Chu kỳ / call
        <select data-f="scope-c" id="scope-c" value={S.c ?? ""} onChange={ctl.field} disabled={!p}>
          <option value="">Chưa rõ chu kỳ</option>
          {cycles.map((id) => <option key={id} value={id}>{m.byCycle[id].label}</option>)}
        </select>
      </label>
      <div className="tags scope-tags">
        {!p ? <Tag cls="neutral">Chưa chọn chương trình</Tag> : S.c ? <Tag>Chu kỳ đã biết · từ manifest</Tag> : <Tag cls="neutral">Chưa rõ chu kỳ</Tag>}
        {p && <><Tag cls="tier-hust">{p.nHust} Thông báo HUST</Tag><Tag cls="tier-partner">{p.nPartner} Tài liệu đối tác</Tag></>}
      </div>
      <p className="scope-note">
        Chưa rõ chu kỳ là một lựa chọn riêng: hệ thống hỏi lại, không tự đoán.
        {chat && " Phạm vi này chỉ dùng ở giao diện và để chỉ vị trí đọc trong nguồn HUST; backend STAGING không nhận phạm vi."}
      </p>
    </section>
  );
}

function NeedScope({ what, ctl, m }: ViewProps & { what: string }) {
  const S = ctl.S;
  if (!S.p) {
    return (
      <section className="card empty">
        <h2>Chọn chương trình để xem {what}</h2>
        <p>Mỗi chương trình có nguồn riêng. Không có quy tắc chung cho mọi chương trình.</p>
        <div className="actions" style={{ justifyContent: "center", marginTop: 12 }}>
          <Btn a="nav" arg="explore" cls="btn primary">Mở Khám phá</Btn>
        </div>
      </section>
    );
  }
  const p = m.byProg[S.p];
  return (
    <section className="card">
      <h2>Chọn chu kỳ của {p.name}</h2>
      <p style={{ margin: "6px 0 12px", color: "var(--muted)", fontSize: 13 }}>Chương trình có {p.cycles.length} chu kỳ trong nguồn. Điều kiện của chu kỳ này không tự áp dụng cho chu kỳ khác.</p>
      <div className="actions">
        {p.cycles.map((id) => <Btn key={id} a="pick-cycle" arg={id}>{m.byCycle[id].label}</Btn>)}
      </div>
    </section>
  );
}

/** F14: text compared without accents or case ("nhat ban" finds "Nhật Bản"). */
export const fold = (s: string) => s.normalize("NFD").replace(/\p{M}/gu, "").replace(/đ/g, "d").replace(/Đ/g, "D").toLocaleLowerCase("vi");

/** F06: the real data date and the range of verified publication dates of the listed cycles. */
function dataRange(m: Model) {
  const days = m.D.cycles.map((c) => c.pub).filter((d): d is string => typeof d === "string" && /^\d{4}-\d{2}-\d{2}$/.test(d)).sort();
  const vn = (d: string) => d.slice(8, 10) + "/" + d.slice(5, 7) + "/" + d.slice(0, 4);
  return { from: days.length ? vn(days[0]) : null, to: days.length ? vn(days[days.length - 1]) : null, unknown: m.D.cycles.length - days.length };
}

/** Issuers named by the programme's own admitted partner documents. Placeholder values are left out. */
function issuersOf(p: Programme, m: Model) {
  return uniq(m.D.docs.filter((d) => d.pid === p.id && d.tier === "partner" && d.adm === "ADMITTED" && d.issuer && d.issuer !== "UNKNOWN" && d.issuer !== "UNVERIFIED").map((d) => d.issuer));
}
/** v1.1 card wording for values the snapshot does not hold. */
/** One CTA for every programme type: an exchange without funding is not called a scholarship (F-01). */
export const CHAT_CTA = "Mở Chat về chương trình này";
export const NO_FUNDING = "Chưa có dữ liệu xác minh";
export const NO_DEADLINE = "Chưa xác minh hạn nộp";

function Card({ p, m }: ViewProps & { p: Programme }) {
  const cy = p.cycles.map((c) => m.byCycle[c]);
  const kinds = uniq(cy.map((c) => c.kind));
  const issuers = issuersOf(p, m);
  return (
    <article className="prog">
      <p className="prog-kind">{kinds[0]}</p>
      <h3>{p.name}</h3>
      <p className="prog-issuer">{issuers.length ? "Theo tài liệu của " + issuers[0] : "Đơn vị cấp: chưa xác minh"}</p>
      <dl className="facts">
        <div><dt>Quốc gia</dt><dd>{p.country}</dd></div>
        <div><dt>Bậc học</dt><dd>{p.level}</dd></div>
        <div><dt>Mức tài trợ</dt><dd>{NO_FUNDING}</dd></div>
        <div><dt>Kỳ tuyển</dt><dd>{cy.map((c) => c.label).join(" · ")}</dd></div>
        <div className="wide"><dt>Hạn nộp</dt><dd>{NO_DEADLINE}</dd></div>
      </dl>
      <div className="prog-foot">
        <Btn a="detail" arg={p.id} cls="btn primary" aria-label={"Xem chi tiết: " + p.name}>Xem chi tiết</Btn>
        <Btn a="ask" arg={p.id} cls="btn" aria-label={CHAT_CTA + ": " + p.name}>{CHAT_CTA}</Btn>
      </div>
    </article>
  );
}

/** F06: what the catalogue covers, where the learner decides; it never claims coverage it has not verified. */
function DataNote({ m }: { m: Model }) {
  const r = dataRange(m);
  return (
    <p className="data-note" role="note">
      {m.D.ui.learnerStripSnapshot || "Dữ liệu từ nguồn HUST đã kiểm tra."}
      {r.from && r.to ? ` · Ngày công bố đã xác minh của các kỳ tuyển: ${r.from} – ${r.to}` : ""}
      {r.unknown > 0 ? ` · ${r.unknown} kỳ chưa xác minh ngày công bố` : ""}
      {". Danh mục có thể chưa đủ mọi chương trình; luôn kiểm tra nguồn chính thức."}
    </p>
  );
}

export function Explore({ ctl, m, savedOnly }: ViewProps & { savedOnly: boolean }) {
  const x = ctl.S.ex, D = m.D;
  const list = D.programmes.filter((p) => {
    const cy = p.cycles.map((c) => m.byCycle[c]);
    if (savedOnly && !x.saved.includes(p.id)) return false;
    if (x.tab !== "all" && p.type !== x.tab) return false;
    if (x.country && p.country !== x.country) return false;
    if (x.cycle && !cy.some((c) => c.label === x.cycle)) return false;
    if (x.level) { const lv = p.level.toLowerCase(); if (x.level === "Đại học" ? !/đại học|cử nhân/.test(lv) : !lv.includes(x.level.toLowerCase())) return false; }
    if (x.tier === "hust" && !p.nHust) return false;
    if (x.tier === "partner" && !p.nPartner) return false;
    // F03: the school names shown on the card are searchable; F14: accents and case do not matter.
    if (x.q) { const hay = fold([p.name, p.id, p.country, ...issuersOf(p, m), ...cy.map((c) => c.label + " " + c.id)].join(" ")); if (!hay.includes(fold(x.q.trim()))) return false; }
    return true;
  });
  const countries = uniq(D.programmes.map((p) => p.country));
  const tabs: [string, string, number][] = [["all", "Tất cả", D.counts.programmes], ["exchange", D.typeLabel.exchange, D.counts.tabs.exchange], ["degree", D.typeLabel.degree, D.counts.tabs.degree], ["research", D.typeLabel.research, D.counts.tabs.research]];
  // Cycle and source-tier filters stay in state for old links, but are no longer offered (v1.1).
  const filtered = x.q || x.country || x.level || x.cycle || x.tier || x.tab !== "all";
  const nActive = [x.country, x.level, x.cycle, x.tier].filter(Boolean).length;
  const signedIn = ctl.opts.signedIn;
  const nothingSaved = savedOnly && !x.saved.length;
  if (D.publicationPending) {
    return (
      <>
        <header className="heading explore-head">
          <div>
            <h1 tabIndex={-1}>{savedOnly ? "Chương trình đã lưu" : "Khám phá học bổng và chương trình trao đổi quốc tế"}</h1>
          </div>
        </header>
        <section className="card empty" role="status">
          <h2>Dữ liệu chương trình đang được cập nhật</h2>
          <p>Danh mục chương trình sẽ hiển thị khi dữ liệu được công bố. Bạn vẫn có thể đăng nhập để chuẩn bị tài khoản.</p>
          {!signedIn && (
            <div className="actions" style={{ justifyContent: "center", marginTop: 12 }}>
              <Btn a="signin" cls="btn primary">Đăng nhập bằng Google</Btn>
            </div>
          )}
        </section>
      </>
    );
  }
  return (
    <>
      <header className="heading explore-head">
        <div>
          <h1 tabIndex={-1}>{savedOnly ? "Chương trình đã lưu" : "Khám phá học bổng và chương trình trao đổi quốc tế"}</h1>
          <p>{savedOnly ? (signedIn ? "Lưu trong tài khoản của bạn, xem lại được trên mọi thiết bị." : "Đăng nhập bằng Google để lưu chương trình và xem lại trên mọi thiết bị.") : `${D.counts.programmes} chương trình · ${D.counts.cycles} bản ghi chu kỳ/call do HUST công bố. Xem kỳ tuyển, điều kiện và nguồn trước khi hỏi AI.`}</p>
        </div>
        <Btn a="nav" arg="chat" cls="btn">Hỏi Chat AI <Ic n="arrow" /></Btn>
      </header>
      {!savedOnly && <DataNote m={m} />}
      <section className="ex-controls" aria-label="Tìm và lọc">
        <div className="ex-search">
          <label className="field"><span className="sr-only">Tìm chương trình</span><input type="search" id="ex-q" data-f="ex-q" value={x.q} onChange={ctl.field} placeholder="Tìm chương trình, trường, quốc gia hoặc kỳ tuyển..." /></label>
          <button type="button" className="btn filters-toggle" data-a="ex-filters" data-arg="" aria-expanded={x.open} aria-controls="ex-filters">
            Bộ lọc{nActive > 0 && <span className="count"> ({nActive})</span>}
          </button>
        </div>
        <div className="tabs" role="group" aria-label="Loại chương trình">
          {tabs.map((t) => <button key={t[0]} type="button" className="tab" data-a="ex-tab" data-arg={t[0]} aria-pressed={x.tab === t[0]}>{t[1]} <span>{t[2]}</span></button>)}
        </div>
        <div className={"filters" + (x.open ? " open" : "")} id="ex-filters">
          <FilterSelect ctl={ctl} id="ex-level" label="Bậc học" opts={["Đại học", "Thạc sĩ", "Tiến sĩ", "Chưa xác minh"]} val={x.level} />
          {countries.length > 1 && <FilterSelect ctl={ctl} id="ex-country" label="Quốc gia" opts={countries} val={x.country} />}
        </div>
      </section>
      <div className="results" aria-live="polite">
        <span>Hiển thị <strong>{list.length} / {D.counts.programmes}</strong> chương trình</span>
        <span className="actions">
          {!savedOnly && x.saved.length > 0 && <Btn a="nav" arg="saved" cls="link">Đã lưu ({x.saved.length})</Btn>}
          {filtered && <Btn a="ex-clear" cls="link">Xóa bộ lọc</Btn>}
        </span>
      </div>
      {list.length === 0 && (
        <section className="card empty">
          <h2>{nothingSaved ? "Chưa lưu chương trình nào" : "Không tìm thấy chương trình phù hợp với bộ lọc hiện tại."}</h2>
          <p>{nothingSaved ? (signedIn ? "Lưu một chương trình ở trang Chi tiết để xem lại ở đây." : "Lưu chương trình cần tài khoản. Bạn vẫn khám phá và hỏi Chat AI được mà không cần đăng nhập.") : "Thử đổi điều kiện lọc, hoặc xóa lọc để xem lại toàn bộ chương trình."}</p>
          <div className="actions" style={{ justifyContent: "center", marginTop: 12 }}>
            {nothingSaved && !signedIn && <Btn a="signin" cls="btn primary">Đăng nhập bằng Google</Btn>}
            <Btn a={nothingSaved ? "nav" : "ex-clear"} arg={nothingSaved ? "explore" : ""}>{nothingSaved ? "Mở danh mục" : "Xóa bộ lọc"}</Btn>
          </div>
        </section>
      )}
      <div className="policy">
        <Tag cls="tier-reg">Quy định HUST</Tag>
        <p>{D.ui.policyNote}</p>
        <Btn a="cite" arg={citeArg(D.doc026.scope)} cls="link" aria-label={"Xem nguồn " + D.doc026.scope.src}>Xem nguồn</Btn>
      </div>
      {list.length > 0 && <div className="prog-grid">{list.map((p) => <Card key={p.id} p={p} ctl={ctl} m={m} />)}</div>}
      <p className="foot">Không có nhãn “đang mở”: trạng thái tuyển chưa được xác minh. Snapshot chưa có mức tài trợ và hạn nộp đã trích, nên thẻ ghi rõ “chưa xác minh”. Phân loại chương trình đang ở trạng thái đề xuất, chờ rà soát.</p>
    </>
  );
}

/** A group of coverage rows for the chosen cycle, each with its status and the sources to read. */
function CoverageRows({ cid, cats, m }: { cid: string; cats: string[]; m: Model }) {
  const rows = cats.flatMap((cat) => m.rowsFor(cid, cat).map((r) => ({ cat, r })));
  return (
    <ul className="cov">
      {rows.map(({ cat, r }, i) => {
        const st = ST[r.cell.st] || ST.UNSPECIFIED;
        return (
          <li key={cat + i}>
            <div className="cov-head"><strong>{CAT[cat]}{r.label ? " · " + r.label : ""}</strong><Tag cls="neutral">{st.t}</Tag></div>
            {r.cell.st !== "SOURCED" && <small>{st.b}</small>}
            <SrcLine refs={r.cell.refs} m={m} />
          </li>
        );
      })}
    </ul>
  );
}

/** S-U07 (v1.1): one programme, read from the snapshot. Missing values stay missing. */
export function Detail({ ctl, m }: ViewProps) {
  const S = ctl.S, D = m.D, p = m.byProg[S.p as string];
  const cy = p.cycles.map((c) => m.byCycle[c]);
  const c = S.c;
  const saved = S.ex.saved.includes(p.id);
  const issuers = issuersOf(p, m);
  const docs = D.docs.filter((d) => d.pid === p.id && d.adm === "ADMITTED");
  const needCycle = (
    <div className="notice neutral"><strong>Chọn kỳ tuyển để xem nguồn</strong>Chương trình có {cy.length} kỳ tuyển trong nguồn. Thông tin của kỳ này không tự áp dụng cho kỳ khác.</div>
  );
  return (
    <>
      <div className="back-row"><Btn a="detail-back" cls="link"><span className="flip"><Ic n="arrow" /></span> Quay lại danh sách</Btn></div>
      <header className="heading detail-head">
        <p className="eyebrow">Chi tiết chương trình</p>
        <p className="prog-kind">{uniq(cy.map((x) => x.kind)).join(" · ")}</p>
        <h1 tabIndex={-1}>{p.name}</h1>
        <p>{issuers.length ? "Theo tài liệu của " + issuers.join("; ") : "Đơn vị cấp: chưa xác minh"} · Mã {p.id}</p>
        <div className="actions detail-actions">
          <Btn a="ask" arg={p.id} cls="btn primary" aria-label={CHAT_CTA + ": " + p.name}>{CHAT_CTA}</Btn>
          {ctl.opts.signedIn
            ? <button type="button" className="btn" data-a="ex-save" data-arg={p.id} aria-pressed={saved}><Ic n="mark" />{saved ? "Đã lưu" : "Lưu chương trình"}</button>
            : <button type="button" className="btn" data-a="ex-save" data-arg={p.id} aria-expanded={S.saveInvite === p.id} aria-controls="save-invite"><Ic n="mark" />Lưu chương trình</button>}
        </div>
        {S.saveInvite === p.id && (
          <div className="notice neutral save-invite" id="save-invite" tabIndex={-1} role="group" aria-label="Lưu chương trình cần đăng nhập">
            <strong>Đăng nhập để lưu chương trình</strong>
            <span>Tài khoản Google giúp bạn lưu chương trình và lịch sử Chat AI. Không bắt buộc: bạn vẫn khám phá và hỏi AI bình thường.</span>
            <div className="actions">
              <Btn a="signin" cls="btn primary">Đăng nhập bằng Google</Btn>
              <Btn a="invite-close" cls="btn">Để sau</Btn>
            </div>
          </div>
        )}
        <p className="stamp">{scopeReachesBackend(ctl.opts.backend ?? (ctl.opts.mode === "provider" ? "gemini" : "r3"))
          ? "Mở Chat AI sẽ gửi kèm mã chương trình và kỳ tuyển đã chọn để AI biết ngữ cảnh; câu trả lời của AI chưa được đối chiếu với nguồn HUST."
          : "Mở Chat AI sẽ chọn sẵn chương trình này làm chương trình tham chiếu để chỉ nơi đọc trong nguồn HUST; câu hỏi không tự gửi. " + ALL_DATA_HINT}</p>
      </header>
      <div className="detail-grid">
        <div className="stack">
          <section className="card" aria-labelledby="d-overview">
            <h2 id="d-overview">Tổng quan chương trình</h2>
            <dl className="meta">
              <dt>Loại</dt><dd>{D.typeLabel[p.type] ?? p.type}</dd>
              <dt>Quốc gia</dt><dd>{p.country}</dd>
              <dt>Bậc học</dt><dd>{p.level}</dd>
              <dt>Nguồn đã nhận</dt><dd>{p.nHust} Thông báo HUST · {p.nPartner} Tài liệu đối tác</dd>
            </dl>
          </section>
          <section className="card" aria-labelledby="d-cycle">
            <h2 id="d-cycle">Hạn nộp và kỳ tuyển</h2>
            <div className="actions cycle-pick" role="group" aria-label="Kỳ tuyển">
              {cy.map((x) => <Btn key={x.id} a="pick-cycle" arg={x.id} cls="tab" aria-pressed={c === x.id}>{x.label}</Btn>)}
            </div>
            <dl className="meta">
              <dt>Hạn nộp</dt><dd>{NO_DEADLINE} kỳ này</dd>
              <dt>Ngày công bố</dt><dd>{c ? dateText(m.byCycle[c].pub) : "Chọn kỳ tuyển"}</dd>
              <dt>Còn áp dụng?</dt><dd>Chưa xác minh còn áp dụng cho kỳ tuyển hiện tại</dd>
            </dl>
            {c ? <CoverageRows cid={c} cats={["deadlines"]} m={m} /> : needCycle}
          </section>
          <section className="card" aria-labelledby="d-funding">
            <h2 id="d-funding">Mức tài trợ</h2>
            <p className="lead">{NO_FUNDING}. Nguồn dưới đây cho biết nơi đọc về quyền lợi; số tiền chưa được trích.</p>
            {c ? <CoverageRows cid={c} cats={["benefits"]} m={m} /> : needCycle}
          </section>
          <section className="card" aria-labelledby="d-elig">
            <h2 id="d-elig">Điều kiện ứng tuyển</h2>
            <p className="lead">Chưa đủ thông tin để kết luận: tiêu chí chưa được trích và duyệt (UNKNOWN). ScholarLens không kết luận đạt hay không đạt.</p>
            {c ? <CoverageRows cid={c} cats={["eligibility", "exceptions"]} m={m} /> : needCycle}
            {c && <div className="actions"><Btn a="nav" arg="eligibility" cls="link">Xem điều kiện theo từng nguồn <Ic n="arrow" /></Btn></div>}
          </section>
          <section className="card" aria-labelledby="d-docs">
            <h2 id="d-docs">Hồ sơ và quy trình ứng tuyển</h2>
            {c ? <CoverageRows cid={c} cats={["documents", "process"]} m={m} /> : needCycle}
            {c && <div className="actions"><Btn a="nav" arg="checklist" cls="link">Mở danh sách đọc hồ sơ &amp; mốc <Ic n="arrow" /></Btn></div>}
          </section>
        </div>
        <aside className="stack">
          <section className="card" aria-labelledby="d-src">
            <h2 id="d-src">Nguồn tham khảo chính thức</h2>
            <p className="stamp">Nguồn đã nhận (ADMITTED) của chương trình. Mở để xem trạng thái xác minh và liên kết.</p>
            <ul className="src-list">
              {docs.map((d) => (
                <li key={d.id}>
                  <TierTag t={d.tier} />
                  <span className="src-title">{d.title}</span>
                  <small>{d.id} · {m.cycleOf(d)}</small>
                  <Btn a="cite" arg={d.id + "||"} cls="link" aria-label={"Xem nguồn " + d.id}>Xem nguồn</Btn>
                </li>
              ))}
            </ul>
            {p.type === "exchange" && (
              <div className="src-policy">
                <Tag cls="tier-reg">Quy định HUST</Tag>
                <span className="mono">{refText(D.doc026.eligibility)}</span>
                <Btn a="cite" arg={citeArg(D.doc026.eligibility)} cls="link">Xem quy định chung</Btn>
              </div>
            )}
          </section>
          <section className="card">
            <h2>Khi hai nguồn ghi khác nhau</h2>
            <p className="stamp">Chưa có mâu thuẫn đã được xác nhận để hiển thị cho người học. ScholarLens không tự chọn nguồn đúng.</p>
            <Btn a="nav" arg="conflict" cls="link">Cách đối chiếu nguồn <Ic n="arrow" /></Btn>
          </section>
        </aside>
      </div>
    </>
  );
}

/** Legacy learner screens (S-U04/05/06) are reached from a detail page; this leads back to it. */
function BackToDetail({ ctl }: Pick<ViewProps, "ctl">) {
  return ctl.S.p
    ? <div className="back-row"><Btn a="nav" arg="detail" cls="link"><span className="flip"><Ic n="arrow" /></span> Chi tiết chương trình</Btn></div>
    : <div className="back-row"><Btn a="nav" arg="explore" cls="link"><span className="flip"><Ic n="arrow" /></span> Khám phá</Btn></div>;
}

export function Eligibility({ ctl, m }: ViewProps) {
  const S = ctl.S, D = m.D;
  const head = (
    <>
      <BackToDetail ctl={ctl} />
      <header className="heading">
        <div className="eyebrow"><Ic n="shield" />Học viên</div>
        <h1 tabIndex={-1}>Điều kiện ứng tuyển theo từng nguồn</h1>
        <p>Xem mỗi nhóm điều kiện nằm ở đâu trong nguồn của đúng chương trình và chu kỳ.</p>
      </header>
      <ScopeBar ctl={ctl} m={m} />
    </>
  );
  if (!S.p || !S.c) return <>{head}<NeedScope what="điều kiện" ctl={ctl} m={m} /></>;
  const p = m.byProg[S.p], c = S.c;
  return (
    <>
      {head}
      <div className="stack">
        <div className="notice"><strong>Chưa có tiêu chí đã trích và duyệt</strong>Vì vậy trạng thái đều là UNKNOWN và chưa có ô tự khai. UNKNOWN không có nghĩa là không đạt. Hệ thống không dự đoán khả năng trúng tuyển.</div>
        {["eligibility", "exceptions", "benefits", "credit"].map((cat) =>
          m.rowsFor(c, cat).map((r, i) => {
            const st = ST[r.cell.st] || ST.UNSPECIFIED;
            return (
              <section className="card" key={cat + i}>
                <div className="actions" style={{ justifyContent: "space-between" }}>
                  <h2>{CAT[cat]}{r.label ? " · " + r.label : ""}</h2>
                  <span className="tags"><Tag cls="neutral">UNKNOWN</Tag>{r.cell.st !== "SOURCED" && <Tag cls="neutral">{st.t}</Tag>}</span>
                </div>
                <p style={{ margin: "7px 0", color: "var(--muted)", fontSize: 13 }}>{st.b}</p>
                <SrcLine refs={r.cell.refs} m={m} />
              </section>
            );
          }),
        )}
        {p.type === "exchange" && (
          <section className="card" style={{ borderColor: "#d9a4ad" }}>
            <div className="tags"><Tag cls="tier-reg">Quy định HUST</Tag><span className="mono">{refText(D.doc026.eligibility)}</span></div>
            <h2 style={{ marginTop: 8 }}>Quy định chung về học bổng trao đổi</h2>
            <p style={{ margin: "7px 0", color: "var(--muted)", fontSize: 13 }}>{D.ui.eligibilityPolicyNote}</p>
            <Btn a="cite" arg={citeArg(D.doc026.eligibility)}>Xem {D.doc026.eligibility.src}</Btn>
          </section>
        )}
        <div className="actions">
          <Btn a="nav" arg="chat">Hỏi trợ lý trong phạm vi này</Btn>
          <Btn a="nav" arg="checklist" cls="btn primary">Xem Hồ sơ &amp; mốc</Btn>
        </div>
      </div>
      <p className="foot">Phiên trải nghiệm · Không lưu dữ liệu hoặc thực hiện thao tác backend.</p>
    </>
  );
}

export function Checklist({ ctl, m }: ViewProps) {
  const S = ctl.S;
  const head = (
    <>
      <BackToDetail ctl={ctl} />
      <header className="heading">
        <div className="eyebrow"><Ic n="file" />Học viên</div>
        <h1 tabIndex={-1}>Hồ sơ &amp; mốc theo đường nộp</h1>
        <p>Danh sách mục cần đọc trong nguồn của đúng chương trình và chu kỳ.</p>
      </header>
      <ScopeBar ctl={ctl} m={m} />
    </>
  );
  if (!S.p || !S.c) return <>{head}<NeedScope what="hồ sơ và mốc" ctl={ctl} m={m} /></>;
  const c = S.c, items = m.checklistItems(c), done = S.checks[c] || {};
  const n = items.filter((_, i) => done[i]).length;
  const groups = uniq(items.map((it) => it.g));
  const gaps = ["documents", "deadlines", "benefits", "credit"].flatMap((cat) =>
    m.rowsFor(c, cat).filter((r) => r.cell.st !== "SOURCED" && r.cell.st !== "PARTIAL").map((r) => ({ cat, r })),
  );
  return (
    <>
      {head}
      <div className="stack">
        <div className="notice"><strong>Danh sách giấy tờ chưa được trích</strong>Mỗi mục dưới đây trỏ đến phần nguồn cần đọc. Đánh dấu chỉ có nghĩa bạn đã đọc, không có nghĩa hồ sơ đã nộp hoặc đủ điều kiện.</div>
        <section className="card">
          <div className="actions" style={{ justifyContent: "space-between" }}>
            <h2>Tiến độ đọc nguồn</h2>
            <span id="progress-count" aria-live="polite">{n}/{items.length} mục</span>
          </div>
          <progress value={n} max={items.length || 1} aria-label="Tiến độ đọc nguồn" style={{ margin: "8px 0 6px" }} />
          <p className="stamp">Chỉ giữ trong phiên hiện tại; tải lại trang sẽ đặt lại.</p>
        </section>
        {groups.map((g) => (
          <section className="card" key={g}>
            <h2>{g}</h2>
            {items.map((it, i) => {
              if (it.g !== g) return null;
              const d = m.byDoc[it.r.src];
              return (
                <div className="row" key={i}>
                  <label className="check">
                    <input type="checkbox" data-f="check" data-i={i} id={"chk-" + i} checked={!!done[i]} onChange={ctl.field} />
                    <span>
                      <strong>{it.t}</strong>
                      <span className="src-line">
                        {d && <TierTag t={d.tier} />}
                        <span className="mono">{refText(it.r)}</span>
                        {it.due && <Tag cls="neutral">Mốc: UNKNOWN</Tag>}
                      </span>
                    </span>
                  </label>
                  <Btn a="cite" arg={citeArg(it.r)} aria-label={"Mở nguồn cho mục " + it.t}>Mở nguồn</Btn>
                </div>
              );
            })}
          </section>
        ))}
        {gaps.length > 0 && (
          <section className="card">
            <h2>Chưa có trong nguồn của phạm vi này</h2>
            {gaps.map(({ cat, r }, i) => {
              const st = ST[r.cell.st] || ST.UNSPECIFIED;
              return (
                <div className="row" key={i}>
                  <div className="row-main"><strong>{CAT[cat]}{r.label ? " · " + r.label : ""}</strong><small>{st.b}</small></div>
                  <Tag cls="neutral">{st.t}</Tag>
                </div>
              );
            })}
          </section>
        )}
        <div className="actions">
          <Btn a="check-reset">Đặt lại tiến độ</Btn>
          <Btn a="nav" arg="chat">Hỏi trợ lý trong phạm vi này</Btn>
        </div>
      </div>
      <p className="foot">Phiên trải nghiệm · Không lưu dữ liệu hoặc thực hiện thao tác backend.</p>
    </>
  );
}

function SyntheticSide({ k }: { k: "A" | "B" }) {
  return (
    <section className="card">
      <div className="eyebrow">Nguồn mẫu {k}</div>
      <div className="tags"><Tag cls="synthetic">SYNTHETIC</Tag></div>
      <h2 style={{ margin: "8px 0" }}>Tuyên bố mẫu: Mốc {k === "A" ? "X" : "Y"}</h2>
      <dl className="meta"><dt>Đơn vị ban hành</dt><dd>Đơn vị mẫu</dd><dt>Chu kỳ</dt><dd>Chu kỳ mẫu</dd><dt>Vị trí</dt><dd>Mục mẫu</dd></dl>
      <div className="actions" style={{ marginTop: 12 }}><Btn a="cite" arg={`SYN-${k}||`}>Xem bằng chứng mẫu {k}</Btn></div>
    </section>
  );
}
const LIST_STYLE = { fontSize: 13, display: "flex", flexDirection: "column", gap: 5 } as const;

export function Conflict({ ctl, m }: ViewProps) {
  const S = ctl.S;
  return (
    <>
      <BackToDetail ctl={ctl} />
      <header className="heading">
        <div className="eyebrow"><Ic n="compare" />Học viên</div>
        <h1 tabIndex={-1}>Đối chiếu nguồn cùng phạm vi</h1>
        <p>Chỉ so sánh các nguồn cùng chương trình, chu kỳ và bước nộp.</p>
      </header>
      <ScopeBar ctl={ctl} m={m} />
      <div className="stack">
        <div className="notice neutral"><strong>Phạm vi đang chọn: {S.p ? m.scopeLabel(S.p, S.c) : "chưa chọn"}</strong>Chưa có mâu thuẫn đã được xác nhận để hiển thị cho người học. Điểm bất thường về nguồn được theo dõi ở Không gian quản trị.</div>
        <section className="synthetic-frame stack" aria-label="Ví dụ mẫu">
          <div className="tags"><Tag cls="synthetic">VÍ DỤ MẪU · SYNTHETIC</Tag><span style={{ fontSize: 12.5 }}>Không phải dữ liệu HUST. Dùng để minh họa cách hiển thị khi có mâu thuẫn cùng phạm vi.</span></div>
          <div className="grid-2"><SyntheticSide k="A" /><SyntheticSide k="B" /></div>
          <section className="card">
            <h2>Kết luận: chưa giải quyết</h2>
            <ul style={{ margin: "8px 0", ...LIST_STYLE }}>
              <li>Hai nguồn mẫu cùng đơn vị, cùng chu kỳ, cùng bước nhưng nêu khác nhau.</li>
              <li>Hệ thống không tự chọn nguồn đúng và không gộp thành một kết luận.</li>
              <li>Bước tiếp theo: liên hệ đơn vị ban hành để xác nhận.</li>
            </ul>
          </section>
        </section>
        <section className="card">
          <h2>Trường hợp không tính là mâu thuẫn</h2>
          <ul style={{ marginTop: 8, ...LIST_STYLE }}>
            <li>Chu kỳ hoặc call khác nhau.</li>
            <li>Các bước khác nhau: nộp tại HUST, nộp online, nộp cho trường đối tác có thể có mốc riêng.</li>
            <li>{m.D.ui.conflictResolvedNote}</li>
          </ul>
        </section>
      </div>
      <p className="foot">Phiên trải nghiệm · Không lưu dữ liệu.</p>
    </>
  );
}
