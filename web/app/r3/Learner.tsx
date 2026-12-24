import { ALL_DATA_HINT, CAT, ST, citeArg, dateText, snapshotText, scopeReachesBackend, type Model, type Programme, type Ref } from "@/lib/r3/model";
import { Btn, FilterSelect, Ic, Tag, TierTag, type ViewProps } from "./ui";
import { CATALOGUE_DEADLINE_NOTE, cycleDeadline } from "@/lib/r3/deadline.mjs";


function uniq<T>(xs: T[]) {
  return xs.filter((v, i, a) => a.indexOf(v) === i);
}

function SrcLine({ refs, m }: { refs: Ref[]; m: Model }) {
  return (
    <>
      {refs.map((r, i) => {
        const d = m.byDoc[r.src];
        return (
          <span className="src-line" key={i}>
            {d && <TierTag t={d.tier} />}
            <span>{r.loc || d?.title}{r.name && " · " + r.name}</span>
            <Btn a="cite" arg={citeArg(r)} cls="link" aria-label={"Mở nguồn " + (d?.title ?? "") + " " + (r.loc ?? "")}>Mở nguồn</Btn>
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
          {m.D.programmes.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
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
        {chat && " Phạm vi này chỉ dùng ở giao diện và để chỉ vị trí đọc trong nguồn HUST; hệ thống tìm kiếm không nhận phạm vi."}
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
export const fold = (s: string) => s.normalize("NFD").replace(/\p{M}/gu, "").replace(/đ/g, "d").replace(/Đ/g, "D").toLocaleLowerCase("vi").replace(/\s+/g, " ").trim();

/** F06: the real data date and the range of verified publication dates of the listed cycles. */
function dataRange(m: Model) {
  const days = m.D.cycles.map((c) => c.pub).filter((d): d is string => typeof d === "string" && /^\d{4}-\d{2}-\d{2}$/.test(d)).sort();
  return { from: days.length ? dateText(days[0]) : null, to: days.length ? dateText(days[days.length - 1]) : null, unknown: m.D.cycles.length - days.length };
}

/** Issuers named by the programme's own admitted partner documents. Placeholder values are left out. */
function issuersOf(p: Programme, m: Model) {
  return uniq(m.D.docs.filter((d) => d.pid === p.id && d.tier === "partner" && d.adm === "ADMITTED" && d.issuer && d.issuer !== "UNKNOWN" && d.issuer !== "UNVERIFIED").map((d) => d.issuer));
}
/** v1.1 card wording for values the snapshot does not hold. */
/** One CTA for every programme type: an exchange without funding is not called a scholarship (F-01). */
export const CHAT_CTA = "Hỏi AI về chương trình này";
export const NO_FUNDING = "Chưa có dữ liệu xác minh";
export const NO_DEADLINE = "Chưa có hạn nộp đã xác minh"; // = cycleDeadline() of a cycle without verified metadata

/** The stored notes name documents by ID ("DOC-026, Quyết định …"); a reader gets the document's name. */
const plainRule = (s: string) => s.replace(/\b[A-Z]{3,4}-\d{3} \(([^)]+)\)/g, "$1").replace(/\b[A-Z]{3,4}-\d{3}, /g, "").replace(/\b\d{4}-\d{2}-\d{2}\b/g, dateText);

function SaveInvite({ctl,pid}: Pick<ViewProps,"ctl"> & {pid:string}) {
  return ctl.S.saveInvite === pid ? (
          <div className="notice save-invite" id="save-invite" tabIndex={-1} role="group" aria-label="Lưu chương trình cần đăng nhập">
            <strong>Đăng nhập để lưu chương trình</strong>
            <span>Tài khoản Google giúp bạn lưu chương trình và lịch sử Chat AI. Không bắt buộc: bạn vẫn khám phá và hỏi AI bình thường.</span>
            <div className="actions">
              <Btn a="signin" cls="btn primary">Đăng nhập bằng Google</Btn>
              <Btn a="invite-close" cls="btn">Để sau</Btn>
            </div>
          </div>
  ) : null;
}

function levelOf(p: Programme) {
  const level = p.level?.trim();
  return level && !/^(UNKNOWN|UNVERIFIED|Chưa xác minh)$/i.test(level) ? level : null;
}

/** One programme: name, who and where, publication date, save. Everything else is on its own page. */
function Row({ p, m, ctl }: ViewProps & { p: Programme }) {
  const saved = ctl.S.ex.saved.includes(p.id), pub = m.publishedOn(p);
  const issuers = issuersOf(p, m).filter((v) => !fold(p.name).includes(fold(v)));
  return (
    <li className="prog">
      <div>
        <h2><Btn a="detail" arg={p.id} cls="open-programme">{p.name}</Btn></h2>
        <p className="stamp">{[...issuers, p.country, m.D.typeLabel[p.type], levelOf(p)].filter(Boolean).join(" · ")}</p>
      </div>
      <p className="stamp when">{pub ? "Công bố " + dateText(pub) : "Chưa rõ ngày công bố"}</p>
      <Btn a="ex-save" arg={p.id} cls="icon-btn bookmark" title={saved ? "Bỏ lưu" : "Lưu chương trình"}
        aria-label={(saved ? "Bỏ lưu " : "Lưu ") + p.name} aria-pressed={saved}
        aria-expanded={ctl.opts.signedIn ? undefined : ctl.S.saveInvite === p.id}><Ic n="mark"/></Btn>
      <SaveInvite ctl={ctl} pid={p.id}/>
    </li>
  );
}

/** F06: what the catalogue covers; it never claims coverage it has not verified. */
function DataNote({ m }: { m: Model }) {
  const r = dataRange(m);
  return (
    <p className="stamp">
      {snapshotText(m.D.ui.learnerStripSnapshot) || "Dữ liệu từ nguồn HUST đã kiểm tra."}
      {r.from && r.to ? ` · Ngày công bố của các kỳ có ngày xác định: ${r.from} – ${r.to}` : ""}
      {r.unknown > 0 ? ` · ${r.unknown} kỳ chưa xác minh ngày công bố` : ""}
      {" · Danh mục có thể chưa đầy đủ."}
    </p>
  );
}

const LEVELS = ["Đại học", "Thạc sĩ", "Tiến sĩ", "Chưa xác minh"];

export function Explore({ ctl, m, savedOnly }: ViewProps & { savedOnly: boolean }) {
  const x = ctl.S.ex, D = m.D, signedIn = ctl.opts.signedIn;
  const title = <h1 tabIndex={-1}>{savedOnly ? "Chương trình đã lưu" : "Khám phá chương trình"}</h1>;
  if (D.publicationPending) {
    return (
      <>
        {title}
        <section className="empty" role="status">
          <h2>Dữ liệu chương trình đang được cập nhật</h2>
          <p>Danh mục chương trình sẽ hiển thị khi dữ liệu được công bố. Bạn vẫn có thể đăng nhập để chuẩn bị tài khoản.</p>
          {!signedIn && <Btn a="signin" cls="btn primary">Đăng nhập bằng Google</Btn>}
        </section>
      </>
    );
  }
  const list = m.newestFirst(D.programmes).filter((p) => {
    if (savedOnly) return x.saved.includes(p.id);
    if (x.tab !== "all" && p.type !== x.tab) return false;
    if (x.country && p.country !== x.country) return false;
    if (x.level) { const lv = p.level.toLowerCase(); if (x.level === "Đại học" ? !/đại học|cử nhân/.test(lv) : !lv.includes(x.level.toLowerCase())) return false; }
    // F03: the school names shown in the row are searchable; F14: accents and case do not matter.
    if (x.q) { const hay = fold([p.name, p.id, p.country, ...issuersOf(p, m), ...p.cycles.map((c) => m.byCycle[c].label + " " + c)].join(" ")); if (!hay.includes(fold(x.q))) return false; }
    return true;
  });
  const countries = uniq(D.programmes.map((p) => p.country));
  const tabs: [string, string, number][] = [["all", "Tất cả", D.counts.programmes], ["exchange", D.typeLabel.exchange, D.counts.tabs.exchange], ["degree", D.typeLabel.degree, D.counts.tabs.degree], ["research", D.typeLabel.research, D.counts.tabs.research]];
  const nActive = [x.country, x.level].filter(Boolean).length;
  const nothingSaved = savedOnly && !list.length;
  return (
    <>
      {title}
      {!savedOnly && <section aria-label="Tìm và lọc">
        <div className="find">
          <label className="field"><span className="sr-only">Tìm chương trình</span><input type="search" id="ex-q" data-f="ex-q" value={x.q} onChange={ctl.field} placeholder="Tìm tên, trường, quốc gia…" /></label>
          <button type="button" className="btn filters-toggle" data-a="ex-filters" data-arg="" aria-expanded={x.open} aria-controls="ex-filters">
            <Ic n="filter" />Bộ lọc{nActive > 0 && ` (${nActive})`}
          </button>
          <div className={"filters" + (x.open ? " open" : "")} id="ex-filters">
            {countries.length > 1 && <FilterSelect ctl={ctl} id="ex-country" label="Quốc gia" opts={countries} val={x.country} />}
            <FilterSelect ctl={ctl} id="ex-level" label="Bậc học" opts={LEVELS} val={x.level} />
          </div>
        </div>
        <div className="tabs" role="group" aria-label="Loại chương trình">
          {tabs.map((t) => <button key={t[0]} type="button" className="chip" data-a="ex-tab" data-arg={t[0]} aria-pressed={x.tab === t[0]}>{t[1]} {t[2]}</button>)}
        </div>
      </section>}
      {list.length > 0 && <div className="results">
        <strong role="status">{list.length} chương trình, mới công bố trước</strong>
        {!savedOnly && (x.q || nActive > 0 || x.tab !== "all") && <Btn a="ex-clear" cls="link">Xóa bộ lọc</Btn>}
      </div>}
      {/* A cycle only carries publication dates, never application deadlines. */}
      {list.length > 0 && <p className="stamp">{CATALOGUE_DEADLINE_NOTE}</p>}
      {list.length === 0 && (
        <section className="empty" role="status">
          <h2>{nothingSaved ? "Chưa lưu chương trình nào" : "Không tìm thấy chương trình phù hợp với bộ lọc hiện tại."}</h2>
          <p>{nothingSaved ? (signedIn ? "Bấm biểu tượng lưu cạnh một chương trình để xem lại ở đây." : "Lưu chương trình cần tài khoản. Bạn vẫn khám phá và hỏi Chat AI được mà không cần đăng nhập.") : "Thử đổi điều kiện lọc, hoặc xóa lọc để xem lại toàn bộ chương trình."}</p>
          <div className="actions">
            {nothingSaved && !signedIn && <Btn a="signin" cls="btn primary">Đăng nhập bằng Google</Btn>}
            <Btn a={nothingSaved ? "nav" : "ex-clear"} arg={nothingSaved ? "explore" : ""}>{nothingSaved ? "Mở danh mục" : "Xóa bộ lọc"}</Btn>
          </div>
        </section>
      )}
      {list.length > 0 && <ul>{list.map((p) => <Row key={p.id} p={p} ctl={ctl} m={m} />)}</ul>}
      {!savedOnly && <details className="ex-foot"><summary>Phạm vi dữ liệu và quy định chung của HUST</summary>
        <DataNote m={m}/>
        <p className="stamp">{plainRule(D.ui.policyNote)} <Btn a="cite" arg={citeArg(D.doc026.scope)} cls="link">Xem quy định</Btn></p>
      </details>}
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
            <div className="cov-head"><strong>{cat === "benefits" ? "Quyền lợi và hỗ trợ" : CAT[cat]}{r.label ? " · " + r.label : ""}</strong><Tag cls="neutral">{st.t}</Tag></div>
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
        <h1 tabIndex={-1}>{p.name}</h1>
        <p>{issuers.length ? "Theo tài liệu của " + issuers.join("; ") + " · " : ""}{p.country}</p>
        <p className="prog-kind">{D.typeLabel[p.type]}{levelOf(p) && " · " + levelOf(p)}</p>
        <div className="cycle-summary">
          <strong>Kỳ tuyển</strong>
            <div className="actions cycle-pick" role="group" aria-label="Kỳ tuyển">
              {cy.map((x) => <Btn key={x.id} a="pick-cycle" arg={x.id} cls="tab" aria-pressed={c === x.id}>{x.label}</Btn>)}
            </div>
          <span id="d-cycle">{c ? cycleDeadline(m.byCycle[c]).text : NO_DEADLINE}</span>
        </div>
        {c && <p aria-live="polite">{m.byCycle[c].kind} · <span className="published">Công bố {dateText(m.byCycle[c].pub)}</span></p>}
        <div className="actions detail-actions">
          <Btn a="ask" arg={p.id} cls="btn primary" aria-label={CHAT_CTA + ": " + p.name}>{CHAT_CTA}</Btn>
          {ctl.opts.signedIn
            ? <button type="button" className="btn" data-a="ex-save" data-arg={p.id} aria-pressed={saved}><Ic n="mark" />{saved ? "Đã lưu" : "Lưu chương trình"}</button>
            : <button type="button" className="btn" data-a="ex-save" data-arg={p.id} aria-expanded={S.saveInvite === p.id} aria-controls="save-invite"><Ic n="mark" />Lưu chương trình</button>}
        </div>
        <SaveInvite ctl={ctl} pid={p.id} />
        <p className="stamp">{scopeReachesBackend(ctl.opts.backend ?? (ctl.opts.mode === "provider" ? "gemini" : "r3"))
          ? (ctl.opts.backend === "rag"
            ? "Mở Chat AI sẽ giới hạn tìm kiếm trong tài liệu HUST của chương trình và kỳ tuyển đã chọn."
            : "Mở Chat AI sẽ gửi kèm mã chương trình và kỳ tuyển đã chọn để AI biết ngữ cảnh; câu trả lời của AI chưa được đối chiếu với nguồn HUST.")
          : "Chương trình chỉ dùng để chỉ dẫn nguồn HUST. " + ALL_DATA_HINT}</p>
      </header>
      <div className="detail-grid">
        <div className="stack">
          <section className="card" aria-labelledby="d-elig">
            <h2 id="d-elig">Điều kiện ứng tuyển</h2>
            <p className="lead">Hãy kiểm tra tiêu chí trong thông báo. Chưa đủ căn cứ để xác nhận bạn đủ điều kiện.</p>
            {c ? <CoverageRows cid={c} cats={["eligibility", "exceptions"]} m={m} /> : needCycle}
            {c && <div className="actions"><Btn a="nav" arg="eligibility" cls="link">Xem điều kiện theo từng nguồn <Ic n="arrow" /></Btn></div>}
          </section>
          <section className="card" aria-labelledby="d-funding">
            <h2 id="d-funding">Quyền lợi và chi phí</h2>
            <p className="lead">{NO_FUNDING} về mức hỗ trợ. Hãy kiểm tra quyền lợi và khoản tự chi trả trong thông báo của kỳ đã chọn.</p>
            {c ? <CoverageRows cid={c} cats={["benefits", "obligations"]} m={m} /> : needCycle}
          </section>
          <section className="card" aria-labelledby="d-docs">
            <h2 id="d-docs">Hồ sơ và quy trình ứng tuyển</h2>
            {c ? <CoverageRows cid={c} cats={["documents", "process", "deadlines"]} m={m} /> : needCycle}
            {c && <div className="actions"><Btn a="nav" arg="checklist" cls="link">Mở danh sách đọc hồ sơ &amp; mốc <Ic n="arrow" /></Btn></div>}
          </section>
        </div>
        <aside className="stack">
          <section className="card" aria-labelledby="d-src">
            <h2 id="d-src">Tài liệu tham khảo</h2>
            <p className="stamp">{p.nHust} thông báo HUST · {p.nPartner} tài liệu đối tác, gồm mọi kỳ. Kiểm tra đúng kỳ trước khi đăng ký.</p>
            <ul className="src-list">
              {docs.map((d) => (
                <li key={d.id}>
                  <TierTag t={d.tier} />
                  <span className="src-title">{d.title}</span>
                  <small>{m.cycleOf(d)}</small>
                  <Btn a="cite" arg={d.id + "||"} cls="link" aria-label={"Xem nguồn " + d.title}>Xem nguồn</Btn>
                </li>
              ))}
            </ul>
            {p.type === "exchange" && (
              <div className="src-policy">
                <Tag cls="tier-reg">Quy định HUST</Tag>
                <span className="mono">{D.doc026.eligibility.loc || "Quy định chung"}</span>
                <Btn a="cite" arg={citeArg(D.doc026.eligibility)} cls="link">Xem quy định chung</Btn>
              </div>
            )}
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
        <div className="notice"><strong>Chưa có tiêu chí đã trích và duyệt</strong>Chưa xác định không có nghĩa là không đạt. Hệ thống không dự đoán khả năng trúng tuyển.</div>
        {["eligibility", "exceptions", "benefits", "credit"].map((cat) =>
          m.rowsFor(c, cat).map((r, i) => {
            const st = ST[r.cell.st] || ST.UNSPECIFIED;
            return (
              <section className="card" key={cat + i}>
                <div className="actions" style={{ justifyContent: "space-between" }}>
                  <h2>{cat === "benefits" ? "Quyền lợi và hỗ trợ" : CAT[cat]}{r.label ? " · " + r.label : ""}</h2>
                  <span className="tags"><Tag cls="neutral">Chưa xác định</Tag>{r.cell.st !== "SOURCED" && <Tag cls="neutral">{st.t}</Tag>}</span>
                </div>
                <p style={{ margin: "7px 0", color: "var(--muted)", fontSize: 13 }}>{st.b}</p>
                <SrcLine refs={r.cell.refs} m={m} />
              </section>
            );
          }),
        )}
        {p.type === "exchange" && (
          <section className="card" style={{ borderColor: "#d9a4ad" }}>
            <div className="tags"><Tag cls="tier-reg">Quy định HUST</Tag><span className="mono">{D.doc026.eligibility.loc || "Quy định chung"}</span></div>
            <h2 style={{ marginTop: 8 }}>Quy định chung về học bổng trao đổi</h2>
            <p style={{ margin: "7px 0", color: "var(--muted)", fontSize: 13 }}>{D.ui.eligibilityPolicyNote}</p>
            <Btn a="cite" arg={citeArg(D.doc026.eligibility)}>Xem văn bản</Btn>
          </section>
        )}
        <div className="actions">
          <Btn a="nav" arg="chat">Hỏi trợ lý trong phạm vi này</Btn>
          <Btn a="nav" arg="checklist" cls="btn primary">Xem Hồ sơ &amp; mốc</Btn>
        </div>
      </div>
      <p className="foot">Các lựa chọn trên trang này chỉ dùng trong phiên hiện tại.</p>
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
                        <span className="mono">{[d?.title, it.r.loc, it.r.name].filter(Boolean).join(" · ")}</span>
                        {it.due && <Tag cls="neutral">Mốc chưa xác minh</Tag>}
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
                  <div className="row-main"><strong>{cat === "benefits" ? "Quyền lợi và hỗ trợ" : CAT[cat]}{r.label ? " · " + r.label : ""}</strong><small>{st.b}</small></div>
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
      <p className="foot">Các lựa chọn trên trang này chỉ dùng trong phiên hiện tại.</p>
    </>
  );
}
