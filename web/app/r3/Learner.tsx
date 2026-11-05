import { CAT, ST, citeArg, dateText, refText, type Model, type Programme, type Ref } from "@/lib/r3/model";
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
          <Btn a="nav" arg="explore" cls="btn primary">Mở Khám phá cơ hội HUST</Btn>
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

function Card({ p, ctl, m }: ViewProps & { p: Programme }) {
  const cy = p.cycles.map((c) => m.byCycle[c]);
  const saved = ctl.S.ex.saved.includes(p.id);
  const pub = cy.length > 1 ? "Công bố: theo từng chu kỳ" : "Công bố: " + dateText(cy[0].pub);
  const kinds = uniq(cy.map((c) => c.kind));
  return (
    <article className="prog">
      <div className="prog-top">
        <span className="monogram" aria-hidden="true">{p.mono}</span>
        <Tag cls={p.type === "degree" ? "tier-hust" : ""}>{kinds[0]}</Tag>
        <button type="button" className="icon-btn" data-a="ex-save" data-arg={p.id} aria-pressed={saved} aria-label={(saved ? "Bỏ lưu " : "Lưu ") + p.name}><Ic n="mark" /></button>
      </div>
      <h3>{p.name}</h3>
      <div className="prog-meta">
        <span><Ic n="pin" />{p.country}</span>
        <span><Ic n="cap" />{p.level}</span>
        <span><Ic n="cal" /><span className="tags">{cy.map((c) => <Tag key={c.id} cls="neutral">{c.label}</Tag>)}</span></span>
        {cy.length > 1 && <span>{cy.length} chu kỳ · chọn khi hỏi</span>}
        <span>{pub}</span>
      </div>
      <div className="tags"><Tag cls="tier-hust">Thông báo HUST {p.nHust}</Tag><Tag cls="tier-partner">Tài liệu đối tác {p.nPartner}</Tag></div>
      <div className="prog-foot">
        <span className="prog-id">Mã {p.id}</span>
        <Btn a="ask" arg={p.id} cls="link" aria-label={"Hỏi trong phạm vi " + p.name}>Hỏi trong phạm vi này <Ic n="arrow" /></Btn>
      </div>
    </article>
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
    if (x.q) { const hay = (p.name + " " + p.id + " " + p.country + " " + cy.map((c) => c.label + " " + c.id).join(" ")).toLowerCase(); if (!hay.includes(x.q.toLowerCase())) return false; }
    return true;
  });
  const countries = uniq(D.programmes.map((p) => p.country));
  const cycLabels = uniq(D.cycles.map((c) => c.label)).sort();
  const tabs: [string, string, number][] = [["all", "Tất cả", D.counts.programmes], ["exchange", D.typeLabel.exchange, D.counts.tabs.exchange], ["degree", D.typeLabel.degree, D.counts.tabs.degree], ["research", D.typeLabel.research, D.counts.tabs.research]];
  const filtered = x.q || x.country || x.level || x.cycle || x.tier || x.tab !== "all";
  const nothingSaved = savedOnly && !x.saved.length;
  return (
    <>
      <header className="heading">
        <div className="eyebrow"><span className="dot" />Dành cho sinh viên &amp; cựu sinh viên HUST</div>
        <h1 tabIndex={-1}>{savedOnly ? "Cơ hội bạn đã lưu" : "Cơ hội quốc tế do HUST công bố"}</h1>
        <p>{savedOnly ? "Chỉ lưu trong phiên này. Tải lại trang sẽ đặt lại." : `${D.counts.programmes} chương trình · ${D.counts.cycles} bản ghi chu kỳ/call trong snapshot HUST Corpus V2.1. Phân loại đang ở trạng thái đề xuất, chờ rà soát.`}</p>
      </header>
      <div className="tabs" role="group" aria-label="Loại cơ hội">
        {tabs.map((t) => <button key={t[0]} type="button" className="tab" data-a="ex-tab" data-arg={t[0]} aria-pressed={x.tab === t[0]}>{t[1]} <span>{t[2]}</span></button>)}
      </div>
      <section className="card" aria-label="Bộ lọc">
        <label className="field"><span className="sr-only">Tìm cơ hội</span><input type="search" id="ex-q" data-f="ex-q" value={x.q} onChange={ctl.field} placeholder="Tìm chương trình, trường đối tác, mã nguồn..." /></label>
        <div className="filters">
          <FilterSelect ctl={ctl} id="ex-country" label="Quốc gia" opts={countries} val={x.country} />
          <FilterSelect ctl={ctl} id="ex-level" label="Bậc học" opts={["Đại học", "Thạc sĩ", "Tiến sĩ", "Chưa xác minh"]} val={x.level} />
          <FilterSelect ctl={ctl} id="ex-cycle" label="Chu kỳ" opts={cycLabels} val={x.cycle} />
          <FilterSelect ctl={ctl} id="ex-tier" label="Loại nguồn" opts={[{ v: "hust", t: "Có Thông báo HUST" }, { v: "partner", t: "Có Tài liệu đối tác" }]} val={x.tier} />
        </div>
      </section>
      <div className="results" aria-live="polite">
        <span>Hiển thị <strong>{list.length} / {D.counts.programmes}</strong> chương trình · Số tài liệu chỉ tính nguồn ADMITTED</span>
        {filtered && <Btn a="ex-clear" cls="link">Xóa lọc</Btn>}
      </div>
      {list.length === 0 && (
        <section className="card empty">
          <h2>{nothingSaved ? "Chưa lưu chương trình nào" : "Không tìm thấy chương trình phù hợp với bộ lọc hiện tại."}</h2>
          <p>{nothingSaved ? "Lưu một chương trình để xem lại ở đây." : "Thử đổi điều kiện lọc, hoặc xóa lọc để xem lại toàn bộ chương trình."}</p>
          <div className="actions" style={{ justifyContent: "center", marginTop: 12 }}>
            <Btn a={nothingSaved ? "nav" : "ex-clear"} arg={nothingSaved ? "explore" : ""}>{nothingSaved ? "Mở danh mục" : "Xóa lọc"}</Btn>
          </div>
        </section>
      )}
      <div className="policy">
        <Tag cls="tier-reg">Quy định HUST</Tag>
        <p>{D.ui.policyNote}</p>
        <Btn a="cite" arg={citeArg(D.doc026.scope)} cls="link" aria-label={"Xem nguồn " + D.doc026.scope.src}>Xem nguồn</Btn>
      </div>
      {list.length > 0 && <div className="prog-grid">{list.map((p) => <Card key={p.id} p={p} ctl={ctl} m={m} />)}</div>}
      <p className="foot">Không có nhãn “đang mở”: trạng thái tuyển chưa được xác minh. Kinh phí và hạn nộp không hiển thị ở danh mục.</p>
    </>
  );
}

export function Eligibility({ ctl, m }: ViewProps) {
  const S = ctl.S, D = m.D;
  const head = (
    <>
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
