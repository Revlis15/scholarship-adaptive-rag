// Pure R3 domain helpers, ported from scholarlens-stitch/r2/src/app.js. All HUST facts arrive in
// the Snapshot prop from the server; this module and the client bundle hold none.
import type { ApiAnswer, ApiFailure } from "./ask-client.mjs";
import type { GenAnswer } from "../chat/chat-client.mjs";

export type Ref = { src: string; loc: string | null; name?: string; ok?: boolean; sub?: string | null };
export type Cell = { st: string; refs: Ref[] };
export type Programme = {
  id: string; name: string; country: string; level: string; type: string; mono: string;
  cycles: string[]; nHust: number; nReg: number; nPartner: number;
};
export type Cycle = { id: string; pid: string; label: string; kind: string; pub: string };
export type Doc = {
  id: string; pid: string; title: string; issuer: string; type: string; cycle: string; pub: string;
  eff: string; fmt: string; pages: number | null; ver: string | null; adm: string; sha: string | null;
  url: string | null; tier: string;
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
  /** B01: approved display names by source ID (lib/r3/source-titles.mjs); learner pages only. */
  sourceTitles?: Record<string, string>;
  /** Set only on the empty shell served while the publication is not approved: no programme data at all. */
  publicationPending?: boolean;
};

/** A lookup table with no inherited keys, so an ID from a URL or a response cannot match "constructor". */
function table<T>(entries: Record<string, T>): Record<string, T> {
  return Object.freeze(Object.assign(Object.create(null) as Record<string, T>, entries));
}

export const TIER = table<string>({ hust: "Thông báo HUST", reg: "Quy định HUST", partner: "Tài liệu đối tác" });
export const ST = table<{ t: string; b: string }>({
  SOURCED: { t: "Có trong nguồn", b: "Nguồn có nêu nhóm thông tin này." },
  PARTIAL: { t: "Một phần", b: "Nguồn chỉ bao phủ một phần." },
  MISSING: { t: "Thiếu tài liệu", b: "Thiếu tài liệu cho nhóm thông tin này. Không có nghĩa là không có quy định." },
  NOT_FOUND: { t: "Chưa thấy trong nguồn", b: "Chưa tìm thấy trong nguồn của phạm vi này. Không có nghĩa là không có quy định." },
  NOT_APPLICABLE: { t: "Không áp dụng", b: "Bảng bao phủ ghi không áp dụng cho loại chương trình này." },
  NOT_CAPTURED: { t: "Chưa thu thập", b: "Nguồn chưa thu thập được cho nhóm thông tin này." },
  UNSPECIFIED: { t: "Chưa xác định", b: "Chưa có vị trí nguồn cụ thể." },
  HISTORICAL: { t: "Tham khảo lịch sử", b: "Chỉ để tham khảo lịch sử." },
});
export const CAT = table<string>({ eligibility: "Đối tượng và điều kiện", benefits: "Học bổng và quyền lợi", deadlines: "Mốc thời gian", documents: "Hồ sơ", process: "Quy trình nộp", exceptions: "Ngoại lệ", obligations: "Nghĩa vụ, phí và bảo hiểm", credit: "Công nhận tín chỉ", other: "Quy định khác" });
// v1.1: learners see two destinations (Explore, Chat). Every other learner route stays reachable by
// link and from the scholarship detail; none is listed in the primary navigation.
export const DEFAULT_ROUTE = "chat";
export const ROUTES = table<{ t: string; s: string; admin: boolean }>({
  explore: { t: "Khám phá chương trình", s: "S-U01", admin: false },
  saved: { t: "Chương trình đã lưu", s: "S-U01", admin: false },
  detail: { t: "Chi tiết chương trình", s: "S-U07", admin: false },
  chat: { t: "Chat AI", s: "S-U02", admin: false },
  sources: { t: "Danh mục nguồn", s: "S-A02", admin: true },
  source: { t: "Chi tiết nguồn & QA", s: "S-A03", admin: true },
  approval: { t: "Phê duyệt phạm vi", s: "S-A04", admin: true },
  builds: { t: "Bản dựng chỉ mục", s: "S-A05", admin: true },
});
/** Pages that were merged into another one: an old link opens the page that holds the content now. */
export const MOVED_ROUTES = table<string>({ eligibility: "detail", checklist: "detail", conflict: "detail" });
/** Which backend answers Chat AI, from the server's chat mode and provider model: the unified RAG
 *  path through FastAPI, the synthetic test double, Gemini directly, or the R3 backend (/api/ask). */
export type ChatBackend = "rag" | "synthetic" | "gemini" | "r3";
export function chatBackend(mode: "provider" | "r3", model: string | null): ChatBackend {
  if (mode === "r3") return "r3";
  if (model?.startsWith("adaptive-rag/")) return "rag";
  if (model?.startsWith("synthetic-double")) return "synthetic";
  return "gemini";
}
/** The generation mode of the RAG path (SARAG_RAG_GENERATION_LABEL). It is not only a label: the BFF
 *  signs it into every dispatch and the API refuses, before retrieval and any model call, when its
 *  own SARAG_GENERATION_PROVIDER differs; answers must carry the matching TEST_DOUBLE/LIVE_LLM label.
 *  Anything else is "unknown", and the privacy text then promises nothing. */
export type RagLlm = "test-double" | "gemini" | "openai" | "unknown";
export function ragLlm(model: string | null): RagLlm {
  const label = model?.startsWith("adaptive-rag/") ? model.slice("adaptive-rag/".length).toLowerCase() : "";
  // Exactly the modes rag-provider.mjs signs into the dispatch and the API enforces (F-02).
  return label === "test-double" || label === "gemini" || label === "openai" ? label : "unknown";
}
const RAG_LLM_SENT: Record<RagLlm, string> = {
  "test-double": "Câu trả lời do mô hình thử nghiệm (test double) chạy trên máy chủ tạo; máy chủ ScholarLens chỉ được phép tạo câu trả lời ở chế độ này, nên không có dữ liệu nào được gửi tới nhà cung cấp AI bên ngoài.",
  gemini: "Để tạo câu trả lời, máy chủ ScholarLens gửi câu hỏi, lịch sử hội thoại nói trên và các đoạn trích tìm được tới Google Gemini API (gói miễn phí). Với gói miễn phí, Google có thể dùng nội dung được gửi tới để cải thiện sản phẩm của Google. Thông tin tài khoản và email của bạn không được gửi.",
  // The API answers this mode with OpenAI and, only when OpenAI is not available, with Gemini.
  openai: "Để tạo câu trả lời, máy chủ ScholarLens gửi câu hỏi, lịch sử hội thoại nói trên và các đoạn trích tìm được tới OpenAI API. Theo mặc định, OpenAI không dùng dữ liệu gửi qua API để huấn luyện mô hình. Khi OpenAI không dùng được, cùng nội dung đó được gửi tới Google Gemini API (gói miễn phí); Google có thể dùng nội dung này để cải thiện sản phẩm của Google. Thông tin tài khoản và email của bạn không được gửi.",
  unknown: "Chưa xác minh được mô hình tạo câu trả lời: máy chủ ScholarLens có thể gửi câu hỏi, lịch sử hội thoại và các đoạn trích tìm được tới một nhà cung cấp mô hình ngôn ngữ bên ngoài.",
};
/** F-03: the history actually sent (rag-provider.mjs, chat-client.mjs HISTORY, policy.mjs). */
export const HISTORY_TEXT = "Tối đa sáu tin nhắn gần nhất, mỗi tin nhắn tối đa 1.500 ký tự.";
const SENSITIVE = "Đừng nhập thông tin cá nhân nhạy cảm (GPA, số giấy tờ, địa chỉ…).";
/** Where a question goes, per backend: the Help privacy section (full) and the composer help (short).
 *  Must follow the real data path: /api/chat → rag-provider.mjs sends {query, history ≤ 6, scope} to
 *  the API. The scope (programme and cycle IDs) limits retrieval (product_scope.py); the LLM call gets
 *  the question, the history and the evidence, never the scope IDs (domain/answer/prompt.py). */
export function privacyText(backend: ChatBackend, model: string | null): string {
  if (backend === "rag") {
    return "Câu hỏi của bạn và lịch sử hội thoại (" + HISTORY_TEXT.toLowerCase().replace(/\.$/, "") + ") được gửi tới máy chủ ScholarLens (dịch vụ riêng, không công khai) để tìm trong các nguồn đã lập chỉ mục. " +
      RAG_LLM_SENT[ragLlm(model)] + " Nếu bạn chọn chương trình, mã chương trình và kỳ tuyển cũng được gửi tới máy chủ ScholarLens để chỉ tìm trong tài liệu của chương trình đó. Mô hình AI không nhận mã này. " + SENSITIVE;
  }
  if (backend === "synthetic") return "Câu trả lời do synthetic-double (TEST DOUBLE) tạo ngay trên máy chủ ScholarLens; câu hỏi không được gửi tới mô hình AI bên ngoài. " + SENSITIVE;
  if (backend === "gemini") return "Câu hỏi của bạn, lịch sử hội thoại (" + HISTORY_TEXT.toLowerCase().replace(/\.$/, "") + ") và thông tin công khai của chương trình, kỳ tuyển đang chọn được máy chủ ScholarLens gửi tới Google Gemini API để tạo câu trả lời. " + SENSITIVE;
  return "Chỉ câu hỏi được gửi tới backend thử nghiệm, chạy trên dữ liệu tổng hợp. Không có gì được lưu lại.";
}
export function composerSentTo(backend: ChatBackend, model: string | null): string {
  if (backend === "rag") {
    const llm = ragLlm(model);
    const ext = llm === "gemini" ? "; câu hỏi và đoạn trích được gửi tiếp tới Google Gemini (gói miễn phí, Google có thể dùng nội dung này để cải thiện sản phẩm)" : llm === "openai" ? "; câu hỏi, lịch sử và đoạn trích được gửi tiếp tới OpenAI, hoặc Google Gemini (gói miễn phí, Google có thể dùng nội dung này để cải thiện sản phẩm) khi OpenAI không dùng được" : llm === "unknown" ? "; có thể được gửi tiếp tới nhà cung cấp mô hình ngôn ngữ" : "";
    return "Câu hỏi được gửi tới máy chủ ScholarLens để tìm trong các nguồn đã lập chỉ mục" + ext + ". Đừng nhập thông tin cá nhân nhạy cảm.";
  }
  if (backend === "synthetic") return "Câu trả lời đến từ synthetic-double (TEST DOUBLE), không gửi tới mô hình AI bên ngoài.";
  if (backend === "gemini") return "Câu hỏi được gửi tới Google Gemini" + (model ? " (" + model + ")" : "") + " để tạo câu trả lời. Đừng nhập thông tin cá nhân nhạy cảm.";
  return "AI chạy trên dữ liệu tổng hợp.";
}
/** B06 (D1a): from the second question of a page on, the composer repeats only this. The full text
 *  (composerSentTo) is always shown before the first question; the consent header does not change. */
export function shortNotice(backend: ChatBackend, model: string | null): string {
  return backend === "rag" && ragLlm(model) === "openai"
    ? "Câu hỏi được gửi tới OpenAI hoặc Google Gemini. Đừng nhập thông tin nhạy cảm."
    : composerSentTo(backend, model);
}
/** Whether the backend uses the programme scope: the RAG API limits retrieval to it, the Gemini and
 *  synthetic providers receive the programme context (policy.mjs systemFor); /api/ask ignores it. */
export const scopeReachesBackend = (backend: ChatBackend) => backend === "gemini" || backend === "synthetic" || backend === "rag";
/** F-01: what the programme picker is called and says. Where the backend does not use it (R3,
 *  /api/ask) it is only a reference for the HUST pointers, and the UI says so; the RAG API limits
 *  evidence to the chosen programme (PFR-01). */
export const ALL_DATA_HINT = "AI vẫn tra cứu toàn bộ dữ liệu đã lập chỉ mục.";
export function scopeWords(backend: ChatBackend): { label: string; none: string; turn: string; hint: string | null; clear: string } {
  return scopeReachesBackend(backend)
    ? { label: "Phạm vi", none: "Tất cả chương trình", turn: "Phạm vi lượt này", hint: null, clear: "Bỏ phạm vi, hỏi về tất cả chương trình" }
    : { label: "Chương trình tham chiếu", none: "Chưa chọn", turn: "Chương trình tham chiếu", hint: ALL_DATA_HINT, clear: "Bỏ chương trình tham chiếu" };
}
export function scopeNote(backend: ChatBackend): string {
  // PFR-01: the RAG API limits evidence to the chosen programme (and cycle, where bound).
  if (backend === "rag") return "Chat AI chỉ tìm bằng chứng trong tài liệu HUST của chương trình đang chọn, và của đúng kỳ tuyển khi tài liệu ghi rõ kỳ. Bỏ phạm vi để hỏi về tất cả chương trình.";
  if (scopeReachesBackend(backend)) return "Mã chương trình và kỳ tuyển được gửi kèm câu hỏi; máy chủ thêm thông tin công khai của chương trình để AI biết bạn hỏi về chương trình nào. Nơi đọc trong nguồn HUST do ScholarLens tra, không do AI tạo.";
  return "Chương trình tham chiếu chỉ dùng ở giao diện để chỉ nơi đọc trong nguồn HUST. " + ALL_DATA_HINT + " Chương trình không được gửi tới backend.";
}
/** One plain-language line per technical answer label (A1); unknown labels are shown as they are. */
export const ANSWER_LABEL_TEXT = table<string>({
  STAGING: "Môi trường thử nghiệm, chưa phải bản phát hành chính thức.",
  SYNTHETIC_ONLY: "Câu trả lời chỉ dựa trên dữ liệu tổng hợp (giả lập), không phải nguồn HUST.",
  TEST_DOUBLE: "Câu trả lời do mô hình giả lập (test double) tạo, không phải mô hình ngôn ngữ thật.",
  LIVE_LLM: "Câu trả lời do một mô hình ngôn ngữ thật tạo và có thể sai.",
  NON_BENCHMARK: "Không phải kết quả đánh giá chất lượng (benchmark).",
  GEMINI_EXPERIMENTAL: "Câu trả lời do Google Gemini tạo ở chế độ thử nghiệm.",
  OPENAI_EXPERIMENTAL: "Câu trả lời do OpenAI tạo ở chế độ thử nghiệm.",
  NOT_VERIFIED_AGAINST_HUST_SOURCES: "Chưa được đối chiếu với nguồn HUST, không có trích dẫn.",
});
/** The primary destination a learner route belongs to: Chat, or Explore for everything read from it. */
export const primaryOf = (r: string) => (r === "chat" ? "chat" : "explore");
export const REASONS = table<string>({
  NO_EVIDENCE: "Chưa tìm thấy thông tin phù hợp trong các nguồn hiện có.",
  ENTITY_NOT_FOUND: "Không tìm thấy trường hoặc chương trình bạn nhắc tới trong các nguồn hiện có.",
  ENTITY_NOT_IN_SCOPE: "Tài liệu của chương trình đang chọn không nhắc tới nội dung bạn hỏi.",
  SCOPE_CONFLICT: "Câu hỏi nhắc tới một chương trình khác với chương trình đang chọn. Hãy chọn đúng chương trình, hoặc bỏ phạm vi, rồi hỏi lại.",
  SCOPE_NO_SOURCES: "Chương trình hoặc kỳ tuyển đang chọn chưa có tài liệu trong Chat AI.",
  PREMISE_CONFLICT: "Câu hỏi có một giả định không khớp với danh mục chương trình đã xác minh.",
  INSUFFICIENT_CONTEXT_BUDGET: "Bằng chứng vượt quá giới hạn ngữ cảnh.",
  MODEL_REPORTED_INSUFFICIENT: "Bằng chứng tìm được không đủ để trả lời câu hỏi này.",
  INVALID_CITATION: "Câu trả lời bị từ chối vì trích dẫn nguồn không hợp lệ.",
  UNCITED_ANSWER: "Câu trả lời bị từ chối vì không có trích dẫn nguồn.",
});
export const ERRORS = table<string>({
  BACKEND_WAKING: "Máy chủ đang khởi động (gói miễn phí). Vui lòng thử lại sau khoảng 1 phút.",
  BACKEND_UNREACHABLE: "Không kết nối được tới máy chủ.",
  NOT_CONFIGURED: "Hệ thống chưa được cấu hình đầy đủ.",
  RATE_LIMITED: "Bạn đã gửi quá nhiều câu hỏi. Vui lòng đợi một phút rồi thử lại.",
  UNAUTHENTICATED: "Phiên đăng nhập đã hết hạn hoặc không hợp lệ. Đăng nhập lại sẽ tải lại trang và xóa hội thoại trong phiên này.",
  AUTH_DENIED: "Tài khoản này không nằm trong danh sách được mời.",
  CSRF_REJECTED: "Yêu cầu bị từ chối vì không đến từ địa chỉ chính thức của trang. Hãy mở trang bằng địa chỉ chính.",
  INPUT_INVALID: "Câu hỏi không hợp lệ (1 đến 1000 ký tự).",
  PAYLOAD_TOO_LARGE: "Câu hỏi quá dài.",
  NETWORK: "Không kết nối được tới máy chủ.",
  BAD_RESPONSE: "Máy chủ trả về dữ liệu không đúng định dạng, nên câu trả lời không được hiển thị.",
  // v1.2 Chat API (Gemini) and account storage
  DAILY_LIMIT: "Bạn đã dùng hết số câu hỏi cho hôm nay. Vui lòng quay lại vào ngày mai.",
  BUDGET_EXHAUSTED: "Hạn mức AI dùng chung của hôm nay đã hết. Vui lòng thử lại vào ngày mai.",
  BUSY: "Câu hỏi trước vẫn đang được trả lời. Vui lòng đợi rồi gửi lại.",
  PROVIDER_NOT_CONFIGURED: "Chat AI chưa được cấu hình trên máy chủ.",
  PROVIDER_AUTH: "Máy chủ chưa kết nối được tới dịch vụ AI (cấu hình khóa API).",
  PROVIDER_RATE_LIMITED: "Dịch vụ AI đang quá tải hoặc hết hạn mức. Vui lòng thử lại sau ít phút.",
  PROVIDER_QUOTA_EXHAUSTED: "Chat AI đã dùng hết hạn mức của dịch vụ mô hình AI. Bạn vẫn dùng được Khám phá và mở nguồn chính thức; vui lòng thử lại vào ngày mai.",
  PROVIDER_TIMEOUT: "Dịch vụ AI phản hồi quá lâu.",
  PROVIDER_WARMING: "Hệ thống vừa khởi động sau thời gian không hoạt động nên chưa kịp tạo câu trả lời; AI chưa được gọi và câu hỏi không bị tính vào hạn mức AI.",
  PROVIDER_ERROR: "Dịch vụ AI gặp lỗi.",
  PROVIDER_BAD_RESPONSE: "Dịch vụ AI trả về câu trả lời rỗng hoặc không hợp lệ, nên không hiển thị.",
  PROVIDER_BLOCKED: "Dịch vụ AI từ chối trả lời câu hỏi này theo bộ lọc an toàn. Hãy diễn đạt lại.",
  STORE_UNAVAILABLE: "Kho dữ liệu của hệ thống tạm thời không khả dụng.",
  NOT_FOUND: "Không tìm thấy cuộc trò chuyện này.",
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
  return [m[3], m[2], m[1]].filter(Boolean).join("/") + (m[4] ? " (chỉ theo nhãn trang)" : "");
}

/** Only for UI metadata, never quoted text or academic years. */
export function snapshotText(value: string): string {
  return value.replace(/\b\d{4}-\d{2}-\d{2}\b/g, dateText).replace(/snapshot/i, "bản dữ liệu ngày");
}

/** Account history uses Vietnam time. For a source timestamp retain its original wall time and zone. */
export function timeText(value: unknown, history = false): string {
  if (typeof value !== "string") return UNVERIFIED_TEXT;
  const m = /^(\d{4}-\d{2}-\d{2})[T ]([01]\d|2[0-3]):([0-5]\d)(?::[0-5]\d(?:\.\d+)?)?(Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)?$/.exec(value);
  if (!m) return dateText(value);
  const day = dateText(m[1]);
  if (day === UNVERIFIED_TEXT) return day;
  if (!history || !m[4]) {
    const zone = !m[4] ? "" : m[4] === "Z" ? " UTC" : " UTC" + m[4];
    return m[2] + ":" + m[3] + ", " + day + zone;
  }
  const clock = new Intl.DateTimeFormat("vi-VN", {
    timeZone: "Asia/Ho_Chi_Minh", hourCycle: "h23", hour: "2-digit", minute: "2-digit",
    day: "2-digit", month: "2-digit", year: "numeric",
  });
  const parts = Object.fromEntries(clock.formatToParts(new Date(value.replace(" ", "T"))).map(p => [p.type, p.value]));
  return parts.hour + ":" + parts.minute + ", " + parts.day + "/" + parts.month + "/" + parts.year;
}
/** Issuer or cycle: the two placeholder codes read as words; any real value is untouched. */
export const textOrUnverified = (v: string) => (v === "UNKNOWN" || v === "UNVERIFIED"
  ? UNVERIFIED_TEXT
  : v.replace("issue date UNKNOWN", "ngày ban hành chưa xác minh").replace("effective date UNKNOWN", "ngày hiệu lực chưa xác minh"));
export const refText = (r: Ref) => r.src + (r.loc ? " · " + r.loc : "") + (r.name ? ", " + r.name : "");
export const citeArg = (r: Ref, lb?: string) => r.src + "|" + (r.loc || "") + "|" + (lb || "");

// First match wins. Eligibility comes before benefits: "học bổng" names the opportunity in many
// questions ("điều kiện của học bổng này"), so on its own it must not turn an eligibility question
// into a benefits one (v1.1 review F-02).
// Obligations is not a keyword list any more (v1.1 review F-07): the short word "phí" sits inside
// "kinh phí" (funding) and "sinh hoạt phí" (living allowance), so it is decided by owesMoney().
// Deadlines (v1.1 review F-08): "hạn" also starts "hạn chế" (restriction) and ends "giới hạn"
// (limit), which are eligibility words. Those compounds are taken out before the time words are
// matched (see DEADLINE_TEXT), and the time words are whole words, not substrings.
// Process before documents (classifier audit): "quy trình / cách / hình thức nộp hồ sơ" asks how to
// submit; "hồ sơ" alone still means the documents.
const KW: [string, RegExp | null][] = [
  ["credit", /tín chỉ|công nhận/],
  ["deadlines", null],
  ["obligations", null],
  ["process", / quy trình | (cách|hình thức|phương thức) (nộp|đăng ký|ứng tuyển) | nộp (hồ sơ )?(ở đâu|như thế nào|thế nào|bằng cách nào|theo hình thức|online|trực tuyến|qua mạng|qua email|bản cứng|trực tiếp) /],
  ["documents", /hồ sơ|giấy tờ/],
  ["process", / nộp /],
  ["eligibility", /đối tượng|điều kiện|gpa|cpa|ngoại ngữ|tiếng| hạn chế | giới hạn | độ tuổi | tuổi | năm (nhất|hai|ba|tư|cuối) | ngành | ai (được|có thể)/],
  ["benefits", /học bổng|kinh phí|hỗ trợ|quyền lợi|trợ cấp|tài trợ|tài chính|sinh hoạt phí|miễn phí|miễn học phí/],
];
const LIMITS = / (hạn chế|giới hạn|hữu hạn|hạn mức|hạn ngạch|vô hạn)(?= )/g;
const DEADLINE = / (hạn|mốc|deadline|khi nào hết hạn) | thời gian (nộp|đăng ký|ứng tuyển|tuyển sinh|nhận hồ sơ) | ngày (nộp|cuối|hết hạn) /;
/** True for time and due-date questions; "hạn chế"/"giới hạn" are not time words. */
export function asksDeadline(q: string): boolean {
  return DEADLINE.test(normQ(q).replace(LIMITS, " "));
}

/** Same text whatever the input method: composed accents (NFC), lower case, punctuation as spaces. */
export function normQ(q: string): string {
  return " " + q.normalize("NFC").toLocaleLowerCase("vi").replace(/[^\p{L}\p{N}]+/gu, " ").trim() + " ";
}
// Who pays decides between the two money topics:
//  1. the student is told to pay ("phải đóng", "tự chi trả", "bắt buộc mua"…)       → obligations,
//     even when the question also names a scholarship or "kinh phí";
//  2. otherwise a fee that the programme covers ("hỗ trợ học phí", "miễn học phí") → not an obligation;
//  3. otherwise a fee, cost or duty on its own ("học phí", "phí ký túc xá", "bảo hiểm", "chi phí") → obligations;
//  4. funding words alone ("kinh phí", "trợ cấp", "sinh hoạt phí") are left to benefits, after eligibility.
// "phải nộp" is not here: one must also submit documents ("phải nộp hồ sơ"); a fee to submit is caught by FEE.
const PAYS = / (phải|bắt buộc|buộc) (đóng|trả|chi trả|mua|chịu)| tự (chi trả|trả|túc|chịu|lo) /;
const COVERED = / (hỗ trợ|tài trợ|miễn|chi trả|bao gồm|được cấp|cấp|trợ cấp|bao) ((cho|cả|toàn bộ|một phần|tiền) )?(học phí|lệ phí|phí|bảo hiểm|ký túc xá|chi phí|tiền)/;
const FEE = / (học phí|lệ phí|ký túc xá|ktx|bảo hiểm|khoản phí|tiền phí|chi phí|hóa đơn|nghĩa vụ)| phí (?!sinh hoạt)/;
/** A standalone "phí" not inside "kinh phí", "sinh hoạt phí" or "miễn phí". */
const BARE_FEE = /(?<! kinh| hoạt| miễn) phí /;
export function owesMoney(q: string): boolean {
  const t = normQ(q);
  if (PAYS.test(t)) return true;
  if (COVERED.test(t)) return false;
  return FEE.test(t.replace(/ (kinh|sinh hoạt|miễn) phí /g, " ")) || BARE_FEE.test(t);
}
export function classifyQ(q: string): string | null {
  const t = normQ(q);
  for (const [cat, re] of KW) {
    if (re ? re.test(t) : cat === "deadlines" ? asksDeadline(q) : owesMoney(q)) return cat;
  }
  return null;
}

/** Composer note for a suggested question, from the scope as it is now (v1.1 review F-06). */
/** F04: "compare" was removed (one turn covers one programme); "documents" is a task the chat can do. */
export type PromptKind = "eligibility" | "documents";
export const PROMPT_TEXT: Readonly<Record<PromptKind, { q: string; cat: string | null }>> = Object.freeze({
  eligibility: { q: "Tôi có đáp ứng điều kiện của chương trình này không?", cat: "eligibility" },
  documents: { q: "Hồ sơ đăng ký của chương trình này gồm những gì?", cat: "documents" },
});
const NO_PROFILE = "ScholarLens không suy ra hồ sơ cá nhân của bạn và không kết luận đạt hay không đạt khi thiếu dữ liệu.";
export function promptHint(kind: PromptKind | null, hasProgramme: boolean, hasCycle: boolean, field = "Chương trình đang hỏi"): string {
  if (!kind) return "";
  const step = !hasProgramme ? `Chọn chương trình ở ô “${field}”. ` : !hasCycle ? "Chọn kỳ tuyển của chương trình này. " : "";
  if (kind === "documents") return step + "Câu trả lời dẫn tới nguồn chính thức; hãy kiểm tra danh mục hồ sơ trong nguồn trước khi nộp.";
  return step + NO_PROFILE;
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
  /** Legacy state name. Use gen.provider and gen.sources for provenance, including restored turns. */
  | { state: "GEMINI"; gen: GenAnswer }
);

export type Model = ReturnType<typeof createModel>;

export function createModel(snapshot: Snapshot) {
  const names = snapshot.sourceTitles ?? {};
  // An approved display name also replaces a catalogue title (a page title with website noise).
  const D: Snapshot = { ...snapshot, docs: snapshot.docs.map((d) => (Object.hasOwn(names, d.id) ? { ...d, title: names[d.id] } : d)) };
  /** Every source with a readable name: catalogue records and index-only sources. */
  const titles = table<{ title: string }>(Object.fromEntries([...Object.entries(names).map(([id, title]) => [id, { title }]), ...D.docs.map((d) => [d.id, { title: d.title }])]));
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
    if (!p) return "Tất cả chương trình";
    return p.name + " · " + p.id + " · " + (cid ? byCycle[cid].label : "Chưa chọn kỳ tuyển");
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
  /** B10: the latest verified publication date among a programme's cycles, or null. Never a deadline. */
  const publishedOn = (p: Programme) => p.cycles.map((c) => byCycle[c].pub).filter((d) => /^\d{4}-\d{2}-\d{2}$/.test(d)).sort().at(-1) ?? null;
  /** Newest first; programmes without a verified date come last, in catalogue order. */
  const newestFirst = (list: readonly Programme[]) => [...list].sort((a, b) => (publishedOn(b) ?? "").localeCompare(publishedOn(a) ?? ""));
  const supersededBy = (id: string) => D.supersedes.find((r) => r.b === id)?.a ?? null;
  /** B11: every place the data names for a cycle, by topic, and the topics without a place by state.
   *  A programme's curated reading items (ui.checklistOverrides) are added where the coverage table
   *  does not already point to the same place. */
  function readingGuide(cid: string) {
    const places: { topic: string; ref: Ref; partial: boolean }[] = [], gaps: { st: string; topics: string[] }[] = [];
    for (const cat of Object.keys(CAT)) {
      if (!D.coverage[cid]?.[cat]) continue;
      for (const { label, cell } of rowsFor(cid, cat)) {
        const topic = CAT[cat] + (label ? " · " + label : "");
        for (const ref of cell.refs) places.push({ topic, ref, partial: cell.st === "PARTIAL" });
        if (cell.st !== "SOURCED" && cell.st !== "PARTIAL") {
          const gap = gaps.find((g) => g.st === cell.st);
          if (gap) gap.topics.push(topic); else gaps.push({ st: cell.st, topics: [topic] });
        }
      }
    }
    for (const it of D.ui.checklistOverrides[cid] ?? []) {
      if (places.some((x) => x.ref.src === it.src && x.ref.loc === it.loc)) continue;
      places.push({ topic: it.t, ref: refLookup(it.src, it.loc) ?? { src: it.src, loc: it.loc }, partial: false });
    }
    return { places, gaps };
  }
  return { D, titles, byDoc, byProg, byCycle, rowsFor, refLookup, scopeLabel, makeCtx, cycleOf, publishedOn, newestFirst, supersededBy, readingGuide };
}

/** PFR-01/02: one plain line on how evidence was limited for an API answer (null: not limited). */
export function scopeStamp(scope: { applied: string; cycle_filter: string | null; entities: string[]; not_found: string[] } | undefined): string | null {
  if (!scope) return null;
  const quote = (xs: string[]) => xs.map((x) => `«${x}»`).join(", ");
  if (scope.not_found.length) return `Không có trong nguồn: ${quote(scope.not_found)}.`;
  if (scope.applied.endsWith("+COMPARISON")) return "So sánh: bằng chứng lấy từ tài liệu của từng chương trình được nhắc tới.";
  if (scope.applied === "PROGRAMME") {
    if (scope.cycle_filter === "CYCLE") return "Bằng chứng chỉ lấy từ tài liệu của chương trình và kỳ tuyển đang chọn.";
    if (scope.cycle_filter === "PROGRAMME_FALLBACK") return "Tài liệu chưa ghi rõ kỳ tuyển đang chọn: bằng chứng lấy từ tài liệu chung của chương trình, không lấy từ kỳ khác.";
    return "Bằng chứng chỉ lấy từ tài liệu của chương trình đang chọn.";
  }
  if (scope.applied === "INHERITED") return "Câu hỏi tiếp nối: tìm trong tài liệu của chương trình ở câu trả lời trước.";
  if (scope.applied === "ENTITY" && scope.entities.length) return `Chỉ dùng tài liệu có nhắc tới ${quote(scope.entities)}.`;
  if (scope.applied === "UNAVAILABLE") return "Chưa giới hạn được theo chương trình đang chọn; bằng chứng có thể thuộc chương trình khác.";
  return null;
}
