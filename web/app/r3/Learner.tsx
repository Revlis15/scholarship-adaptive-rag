import { ST, TIER, citeArg, dateText, snapshotText, type Model, type Programme } from "@/lib/r3/model";
import { Btn, FilterSelect, Ic, type ViewProps } from "./ui";
import { CATALOGUE_DEADLINE_NOTE, cycleDeadline } from "@/lib/r3/deadline.mjs";

function uniq<T>(xs: T[]) {
  return xs.filter((v, i, a) => a.indexOf(v) === i);
}

/** "§1 · p1–2" as a reader says it. The stored locator is the key and is not changed. */
const placeText = (loc: string | null) => { const s = (loc ?? "").replace(/§(?=[\dIVX])/g, "Mục ").replace(/\bArt(?=\d)/g, "Điều ").replace(/\bpp?(?=\d)/g, "trang ").replace("trang PDF", "trang"); return s.replace(/^\p{Ll}/u, (c) => c.toUpperCase()); };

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
/** One CTA for every programme type: an exchange without funding is not called a scholarship (F-01). */
const CHAT_CTA = "Hỏi AI về chương trình này";
const NO_DEADLINE = "Chưa có hạn nộp đã xác minh"; // = cycleDeadline() of a cycle without verified metadata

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

const QUESTIONS = ["Điều kiện tham gia là gì?", "Cần chuẩn bị giấy tờ nào?", "Được hỗ trợ khoản nào?"];

/** B11: where each topic stands in the announcement of the chosen cycle. One line per place to read;
 *  topics without a place are named once below, with the reason the data gives. */
function ReadingGuide({ cid, m }: { cid: string; m: Model }) {
  const { places, gaps } = m.readingGuide(cid);
  return (
    <>
      <ul>
        {places.map((x, i) => {
          const d = m.byDoc[x.ref.src], again = places[i - 1]?.topic === x.topic;
          return (
            <li className="ln" key={i}>
              <strong className={again ? "sr-only" : undefined}>{x.topic}</strong>
              <span className="where stamp">{[placeText(x.ref.loc), x.ref.name, d && (d.tier === "partner" ? "Tài liệu đối tác" : d.tier === "reg" ? "Quy định HUST" : "Thông báo HUST"), x.partial && "nguồn chỉ nêu một phần"].filter(Boolean).join(" · ")}</span>
              <Btn a="cite" arg={citeArg(x.ref)} cls="link open" aria-label={`Mở nguồn: ${x.topic}${x.ref.loc ? ", " + placeText(x.ref.loc) : ""}`}>Mở nguồn</Btn>
            </li>
          );
        })}
      </ul>
      {gaps.map((g) => <p className="stamp" key={g.st}>{g.topics.join(", ")}: {(ST[g.st] ?? ST.UNSPECIFIED).b.replace(/^./, (c) => c.toLowerCase())}</p>)}
    </>
  );
}

/** S-U07: one programme, read from the snapshot. Missing values stay missing. It also holds what the
 *  eligibility, checklist and comparison pages used to (model.ts MOVED_ROUTES). */
export function Detail({ ctl, m }: ViewProps) {
  const S = ctl.S, D = m.D, p = m.byProg[S.p as string], c = S.c;
  const saved = S.ex.saved.includes(p.id);
  const issuers = issuersOf(p, m);
  const docs = D.docs.filter((d) => d.pid === p.id && d.adm === "ADMITTED");
  const facts: [string, string][] = [
    ["Quốc gia", p.country],
    ["Bậc học", levelOf(p) ?? "Chưa xác minh"],
    ["Kỳ tuyển", c ? m.byCycle[c].label : p.cycles.map((x) => m.byCycle[x].label).join("; ")],
    ["Ngày công bố", c ? dateText(m.byCycle[c].pub) : "Theo từng kỳ"],
    ["Hạn nộp", c ? cycleDeadline(m.byCycle[c]).text : NO_DEADLINE],
  ];
  return (
    <>
      <Btn a="detail-back" cls="link">← Danh sách chương trình</Btn>
      <header>
        <h1 tabIndex={-1}>{p.name}</h1>
        <p className="stamp">{[D.typeLabel[p.type], issuers.length > 0 && "Theo tài liệu của " + issuers.join("; ")].filter(Boolean).join(" · ")}</p>
      </header>
      <dl className="facts">{facts.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
      {p.cycles.length > 1 && (
        <div className="actions cycle-pick" role="group" aria-label="Chọn kỳ tuyển">
          {p.cycles.map((x) => <Btn key={x} a="pick-cycle" arg={x} cls="chip" aria-pressed={c === x}>{m.byCycle[x].label}</Btn>)}
        </div>
      )}
      <section className="askbox" aria-labelledby="d-ask">
        <h2 id="d-ask">{CHAT_CTA}</h2>
        <div className="actions">{QUESTIONS.map((q) => <Btn key={q} a="ask" arg={p.id + "|" + q} cls="chip">{q}</Btn>)}</div>
        <div className="actions">
          <Btn a="ask" arg={p.id} cls="btn primary" aria-label={CHAT_CTA + ": " + p.name}>Mở Chat AI</Btn>
          <button type="button" className="btn" data-a="ex-save" data-arg={p.id} aria-pressed={ctl.opts.signedIn ? saved : undefined} aria-expanded={ctl.opts.signedIn ? undefined : S.saveInvite === p.id}><Ic n="mark" />{saved ? "Đã lưu" : "Lưu"}</button>
        </div>
        <SaveInvite ctl={ctl} pid={p.id} />
      </section>
      <section className="sec" aria-labelledby="d-read">
        <h2 id="d-read">Đọc ở đâu trong thông báo</h2>
        <p className="stamp">ScholarLens chỉ ra chỗ cần đọc, không kết luận bạn đủ hay chưa đủ điều kiện.</p>
        {c ? <ReadingGuide cid={c} m={m} /> : <p className="notice">Chọn kỳ tuyển ở trên để xem. Thông tin của kỳ này không tự áp dụng cho kỳ khác.</p>}
      </section>
      <section className="sec" aria-labelledby="d-src">
        <h2 id="d-src">Tài liệu</h2>
        <ul>
          {docs.map((d) => (
            <li key={d.id} className="ln docs">
              <span>{d.title}<span className="stamp">{[TIER[d.tier], m.cycleOf(d), "Công bố: " + dateText(d.pub).toLowerCase()].join(" · ")}</span></span>
              <Btn a="cite" arg={d.id + "||"} cls="link" aria-label={"Mở nguồn " + d.title}>Mở nguồn</Btn>
            </li>
          ))}
        </ul>
      </section>
      {p.type === "exchange" && <section className="sec" aria-labelledby="d-rule">
        <h2 id="d-rule">Quy định chung của HUST về học bổng trao đổi</h2>
        <p className="stamp">{plainRule(D.ui.eligibilityPolicyNote)}</p>
        <Btn a="cite" arg={citeArg(D.doc026.eligibility)} cls="link">Mở quy định</Btn>
      </section>}
    </>
  );
}
