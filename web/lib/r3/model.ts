// Pure R3 domain helpers, ported from scholarlens-stitch/r2/src/app.js. All HUST facts arrive in
// the Snapshot prop from the server; this module and the client bundle hold none.
import type { ApiAnswer, ApiFailure } from "./ask-client.mjs";

export type Ref = { src: string; loc: string | null; name?: string; ok?: boolean; sub?: string | null };
export type Cell = { st: string; refs: Ref[] };
export type Programme = {
  id: string; name: string; country: string; level: string; type: string; mono: string;
  cycles: string[]; nHust: number; nReg: number; nPartner: number;
};
export type Cycle = { id: string; pid: string; label: string; kind: string; pub: string };
export type Doc = {
  id: string; pid: string; title: string; issuer: string; type: string; cycle: string; pub: string;
  eff: string; fmt: string; pages: number | null; ver: string; adm: string; sha: string;
  url: string | null; tier: string; synthetic?: boolean;
  linkAudit?: { status: string; date: string; reasonCode: string | null } | null;
};
export type ChecklistOverride = { g: string; t: string; src: string; loc: string; due?: boolean };
export type AdminOverlay = {
  corpusName: string; corpusDate: string; corpusRoot: string; adminStripSnapshot: string;
  anomaly: { id: string; tags: string[]; rows: string[][]; notes: string[] };
};
export type Snapshot = {
  programmes: Programme[];
  cycles: Cycle[];
  docs: Doc[];
  coverage: Record<string, Record<string, Cell>>;
  subcalls: Record<string, { row: string; label: string }[]>;
  doc026: Record<string, Ref>;
  issues: { id: string; sources: string[]; type: string; status: string }[];
  supersedes: { a: string; b: string }[];
  counts: {
    programmes: number; cycles: number; rows: number; docs: number; admitted: number; pending: number;
    rejected: number; tHust: number; tReg: number; tPartner: number;
    tabs: { exchange: number; degree: number; research: number };
  };
  typeLabel: Record<string, string>;
  ui: {
    defaultSource: string;
    learnerStripSnapshot: string;
    policyNote: string;
    eligibilityPolicyNote: string;
    conflictResolvedNote: string;
    checklistOverrides: Record<string, ChecklistOverride[]>;
  };
  admin: AdminOverlay | null;
};

/** A lookup table with no inherited keys, so an ID from a URL or a response cannot match "constructor". */
function table<T>(entries: Record<string, T>): Record<string, T> {
  return Object.freeze(Object.assign(Object.create(null) as Record<string, T>, entries));
}

export const SYN = table<Doc>({
  "SYN-A": { id: "SYN-A", pid: "", synthetic: true, title: "Nguồn mẫu A", issuer: "Đơn vị mẫu", type: "SYNTHETIC", cycle: "Chu kỳ mẫu", pub: "Không áp dụng", eff: "Không áp dụng", tier: "synthetic", fmt: "SYNTHETIC", pages: null, ver: "", adm: "", sha: "", url: null },
  "SYN-B": { id: "SYN-B", pid: "", synthetic: true, title: "Nguồn mẫu B", issuer: "Đơn vị mẫu", type: "SYNTHETIC", cycle: "Chu kỳ mẫu", pub: "Không áp dụng", eff: "Không áp dụng", tier: "synthetic", fmt: "SYNTHETIC", pages: null, ver: "", adm: "", sha: "", url: null },
});
export const TIER = table<string>({ hust: "Thông báo HUST", reg: "Quy định HUST", partner: "Tài liệu đối tác", synthetic: "SYNTHETIC" });
export const ST = table<{ t: string; b: string }>({
  SOURCED: { t: "Có trong nguồn", b: "Nguồn có nêu nhóm thông tin này." },
  PARTIAL: { t: "PARTIAL", b: "Nguồn chỉ bao phủ một phần." },
  MISSING: { t: "MISSING", b: "Thiếu tài liệu cho nhóm thông tin này. Không có nghĩa là không có quy định." },
  NOT_FOUND: { t: "NOT_FOUND", b: "Chưa tìm thấy trong nguồn của phạm vi này. Không có nghĩa là không có quy định." },
  NOT_APPLICABLE: { t: "NOT_APPLICABLE", b: "Coverage matrix ghi không áp dụng cho loại chương trình này." },
  NOT_CAPTURED: { t: "NOT_CAPTURED", b: "Nguồn chưa thu thập được cho nhóm thông tin này." },
  UNSPECIFIED: { t: "Chưa xác định", b: "Chưa có vị trí nguồn cụ thể." },
  HISTORICAL: { t: "HISTORICAL", b: "Chỉ để tham khảo lịch sử." },
});
export const CAT = table<string>({ eligibility: "Đối tượng và điều kiện", benefits: "Học bổng và quyền lợi", deadlines: "Mốc thời gian", documents: "Hồ sơ", process: "Quy trình nộp", exceptions: "Ngoại lệ", obligations: "Nghĩa vụ, phí và bảo hiểm", credit: "Công nhận tín chỉ", other: "Quy định khác" });
export const ROUTES = table<{ t: string; s: string; admin: boolean }>({
  explore: { t: "Khám phá cơ hội HUST", s: "S-U01", admin: false },
  saved: { t: "Đã lưu trong phiên", s: "S-U01", admin: false },
  chat: { t: "Hỏi trợ lý", s: "S-U02", admin: false },
  eligibility: { t: "Điều kiện ứng tuyển", s: "S-U05", admin: false },
  checklist: { t: "Hồ sơ & mốc", s: "S-U06", admin: false },
  conflict: { t: "Đối chiếu nguồn", s: "S-U04", admin: false },
  sources: { t: "Danh mục nguồn", s: "S-A02", admin: true },
  source: { t: "Chi tiết nguồn & QA", s: "S-A03", admin: true },
  approval: { t: "Phê duyệt phạm vi", s: "S-A04", admin: true },
  builds: { t: "Bản dựng chỉ mục", s: "S-A05", admin: true },
});
export const REASONS = table<string>({
  NO_EVIDENCE: "Không tìm thấy tài liệu liên quan trong dữ liệu tổng hợp của backend.",
  INSUFFICIENT_CONTEXT_BUDGET: "Bằng chứng vượt quá giới hạn ngữ cảnh.",
  MODEL_REPORTED_INSUFFICIENT: "Bằng chứng tìm được không đủ để trả lời câu hỏi này.",
  INVALID_CITATION: "Câu trả lời bị từ chối vì trích dẫn nguồn không hợp lệ.",
  UNCITED_ANSWER: "Câu trả lời bị từ chối vì không có trích dẫn nguồn.",
});
export const ERRORS = table<string>({
  BACKEND_WAKING: "Máy chủ đang khởi động (gói miễn phí). Vui lòng thử lại sau khoảng 1 phút.",
  BACKEND_UNREACHABLE: "Không kết nối được tới máy chủ backend.",
  NOT_CONFIGURED: "Hệ thống chưa được cấu hình đầy đủ.",
  RATE_LIMITED: "Bạn đã gửi quá nhiều câu hỏi. Vui lòng đợi một phút rồi thử lại.",
  UNAUTHENTICATED: "Phiên đăng nhập đã hết hạn hoặc không hợp lệ. Đăng nhập lại sẽ tải lại trang và xóa hội thoại trong phiên này.",
  AUTH_DENIED: "Tài khoản này không nằm trong danh sách được mời.",
  CSRF_REJECTED: "Yêu cầu bị từ chối vì không đến từ địa chỉ chính thức của trang. Hãy mở trang bằng địa chỉ chính.",
  INPUT_INVALID: "Câu hỏi không hợp lệ (1 đến 1000 ký tự).",
  PAYLOAD_TOO_LARGE: "Câu hỏi quá dài.",
  NETWORK: "Không kết nối được tới máy chủ.",
  BAD_RESPONSE: "Máy chủ trả về dữ liệu không đúng định dạng, nên câu trả lời không được hiển thị.",
});
// Every code in the snapshot, labelled from the manifest's own description of it. Codes stay as they
// are in the data; only this table decides what a reader sees.
const DOCTYPE = table<string>({
  HUST_ANNOUNCEMENT_HTML: "Thông báo",
  REGULATION: "Quyết định, quy định",
  APPLICATION_GUIDELINES: "Hướng dẫn ứng tuyển",
  "Application Guidelines": "Hướng dẫn ứng tuyển",
  "Information Sheet / Application Guidelines": "Tờ thông tin và hướng dẫn ứng tuyển",
  APPLICATION_FORM: "Biểu mẫu",
  "Application Form and Instructions": "Biểu mẫu và hướng dẫn ứng tuyển",
  FORM_WITH_POLICY: "Biểu mẫu kèm chính sách",
  FACTSHEET: "Factsheet",
  "Fact Sheet / Application Requirements": "Factsheet và yêu cầu ứng tuyển",
  BROCHURE: "Brochure",
  "Admission Brochure / Rules": "Tài liệu tuyển sinh và quy định",
  CALL: "Thông báo mời ứng tuyển",
  FAQ_HTML: "Câu hỏi thường gặp",
  "Official FAQ": "Câu hỏi thường gặp",
  OFFICIAL_HTML: "Trang chính thức",
  "Official HTML application process": "Trang chính thức về quy trình ứng tuyển",
  "Official HTML call": "Trang chính thức về đợt tuyển",
  "Official HTML policy": "Trang chính thức về quy định",
  "Official HTML programme page": "Trang chính thức của chương trình",
  "Official HTML programme rules": "Trang chính thức về quy định chương trình",
  GENERAL_PROGRAMME_HTML: "Trang giới thiệu chương trình",
  LINK_LANDING_PAGE: "Trang dẫn liên kết",
  HOST_LABS_REQUIREMENTS: "Danh sách phòng thí nghiệm tiếp nhận và yêu cầu",
  HOSTED_TRANSLATION: "Bản dịch do HUST đăng tải, chưa xác định đơn vị dịch",
  "Credit Recognition Policy": "Quy định công nhận tín chỉ",
  "Presentation / programme guide": "Bài trình bày, hướng dẫn chương trình",
  "Student Handbook": "Sổ tay sinh viên",
  EXPECTED_PDF: "Tài liệu PDF dự kiến, chưa tải được",
  SYNTHETIC: "Ví dụ mẫu",
});
const OTHER_DOCTYPE = "Loại tài liệu khác";
export const docType = (t: string) => DOCTYPE[t] ?? OTHER_DOCTYPE;
/** Codes the table does not know, for the test that keeps the table complete. */
export const hasDocType = (t: string) => t in DOCTYPE;

const FORMAT = table<string>({ PDF: "Tài liệu PDF", HTML: "Trang web" });
/** A failed download has no format: its recorded MIME is that of an error response. */
export const formatText = (d: Pick<Doc, "fmt" | "ver">) => (d.ver === "DOWNLOAD_FAILED" ? "" : FORMAT[d.fmt] ?? "");
/** "Loại · định dạng · số trang", the same wherever a source is described. */
export function docKindText(d: Pick<Doc, "type" | "fmt" | "ver" | "pages">) {
  return [docType(d.type), formatText(d), d.pages ? d.pages + " trang" : ""].filter(Boolean).join(" · ");
}

// UX-03
export const UNVERIFIED_TEXT = "Chưa xác minh";
const validDate = (y: string, m?: string, d?: string) => {
  if (!m) return true;
  const month = Number(m);
  if (month < 1 || month > 12) return false;
  if (!d) return true;
  const t = new Date(Date.UTC(Number(y), month - 1, Number(d)));
  return t.getUTCMonth() === month - 1 && t.getUTCDate() === Number(d);
};
/** A publication or effective date as a reader sees it. The value in the snapshot stays as it is. */
export function dateText(value: unknown): string {
  if (typeof value !== "string") return UNVERIFIED_TEXT;
  const v = value.trim();
  if (v === "Không áp dụng") return v;
  const m = /^(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?( \(page label only\))?$/.exec(v);
  if (!m || !validDate(m[1], m[2], m[3])) return UNVERIFIED_TEXT;
  return v.replace(" (page label only)", " (chỉ theo nhãn trang)");
}
/** Issuer or cycle: the two placeholder codes read as words; any real value is untouched. */
export const textOrUnverified = (v: string) => (v === "UNKNOWN" || v === "UNVERIFIED"
  ? UNVERIFIED_TEXT
  : v.replace("issue date UNKNOWN", "ngày ban hành chưa xác minh").replace("effective date UNKNOWN", "ngày hiệu lực chưa xác minh"));
export const refText = (r: Ref) => r.src + (r.loc ? " · " + r.loc : "") + (r.name ? ", " + r.name : "");
export const citeArg = (r: Ref, lb?: string) => r.src + "|" + (r.loc || "") + "|" + (lb || "");

const KW: [string, RegExp][] = [["credit", /tín chỉ|công nhận/i], ["deadlines", /hạn|mốc|deadline/i], ["obligations", /bảo hiểm|phí|nghĩa vụ/i], ["documents", /hồ sơ|giấy tờ/i], ["process", /nộp|quy trình/i], ["benefits", /học bổng|kinh phí|hỗ trợ|quyền lợi/i], ["eligibility", /đối tượng|điều kiện|gpa|cpa|ngoại ngữ|tiếng/i]];
export function classifyQ(q: string): string | null {
  for (const [cat, re] of KW) if (re.test(q)) return cat;
  return null;
}

/** A turn's question, category, programme, cycle and HUST pointers are frozen when it is asked. */
export type TurnCtx = Readonly<{
  q: string; pid: string | null; cid: string | null; cat: string | null;
  cite: Readonly<{ refs: readonly Ref[]; partial: boolean; st: string }> | null;
}>;
export type Turn = {
  id: number;
  ctx: TurnCtx;
  retryOf: number | null;
  retried?: boolean;
} & (
  | { state: "CLARIFY"; need: "programme" | "cycle" }
  | { state: "ANSWER" | "ABSTAIN" | "BACKEND_CLARIFY"; api: ApiAnswer }
  | { state: "ERROR"; err: ApiFailure }
);

export type Model = ReturnType<typeof createModel>;

export function createModel(D: Snapshot) {
  const byDoc = table(Object.fromEntries(D.docs.map((d) => [d.id, d])));
  const byProg = table(Object.fromEntries(D.programmes.map((p) => [p.id, p])));
  const byCycle = table(Object.fromEntries(D.cycles.map((c) => [c.id, c])));

  function rowsFor(cid: string, cat: string) {
    const out: { label: string | null; cell: Cell }[] = [{ label: null, cell: D.coverage[cid][cat] }];
    (D.subcalls[cid] || []).forEach((s) => out.push({ label: s.label, cell: D.coverage[s.row][cat] }));
    return out;
  }
  function refLookup(src: string, loc: string): Ref | null {
    let found: Ref | null = null;
    Object.values(D.doc026).forEach((r) => { if (r.src === src && r.loc === loc) found = r; });
    Object.values(D.coverage).forEach((row) => {
      Object.values(row).forEach((cell) => {
        cell.refs.forEach((r) => { if (r.src === src && r.loc === loc && (!found || r.ok)) found = r; });
      });
    });
    return found;
  }
  function scopeLabel(pid: string | null, cid: string | null) {
    const p = pid ? byProg[pid] : null;
    if (!p) return "Chưa chọn chương trình";
    return p.name + " · " + p.id + " · " + (cid ? byCycle[cid].label : "Chưa rõ chu kỳ");
  }
  function scopeRefs(cid: string, cat: string) {
    const rows = rowsFor(cid, cat);
    const refs: Ref[] = [];
    let partial = false;
    rows.forEach((r) => {
      if (r.cell.st === "SOURCED" || r.cell.st === "PARTIAL") {
        if (r.cell.st === "PARTIAL") partial = true;
        r.cell.refs.forEach((x) => refs.push(Object.freeze({ src: x.src, loc: x.loc, name: x.name, ok: x.ok, sub: r.label })));
      }
    });
    return Object.freeze({ refs: Object.freeze(refs), partial, st: rows[0].cell.st });
  }
  function makeCtx(q: string, pid: string | null, cid: string | null, catIn?: string | null): TurnCtx {
    const cat = catIn || classifyQ(q);
    return Object.freeze({ q, pid, cid, cat, cite: pid && cid && cat ? scopeRefs(cid, cat) : null });
  }
  const cycleOf = (d: Doc) => (byCycle[d.id] ? byCycle[d.id].label : textOrUnverified(d.cycle));
  const supersededBy = (id: string) => D.supersedes.find((r) => r.b === id)?.a ?? null;
  function checklistItems(cid: string) {
    const out: { g: string; t: string; r: Ref; due?: boolean | null }[] = [];
    const fixed = D.ui.checklistOverrides[cid];
    if (fixed) {
      return fixed.map((it) => ({ g: it.g, t: it.t, due: it.due, r: refLookup(it.src, it.loc) ?? { src: it.src, loc: it.loc } }));
    }
    ([["documents", null], ["process", null], ["deadlines", true], ["benefits", null], ["obligations", null]] as const).forEach(([cat, due]) => {
      rowsFor(cid, cat).forEach((row) => {
        if (row.cell.st !== "SOURCED" && row.cell.st !== "PARTIAL") return;
        row.cell.refs.forEach((r) => {
          const d = byDoc[r.src];
          const g = cat === "benefits" ? "Học bổng" : cat === "obligations" ? "Nghĩa vụ, phí và bảo hiểm" : d && d.tier === "partner" ? "Đường nộp tại trường đối tác" : "Đường nộp tại HUST";
          out.push({ g, t: CAT[cat] + (row.label ? " · " + row.label : ""), r, due });
        });
      });
    });
    return out;
  }
  return { D, byDoc, byProg, byCycle, rowsFor, refLookup, scopeLabel, makeCtx, cycleOf, supersededBy, checklistItems };
}
