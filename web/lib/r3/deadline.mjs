// D2-03: one deadline rule for Explore, the programme page and Chat AI. Deterministic, no model.
//   * A deadline is VERIFIED only from catalogue metadata marked verified (the approved
//     publication has none today: cycles carry a publication date, which is never a deadline).
//   * A date the answer states in a deadline sentence is a date RECORDED IN A SOURCE, shown with a
//     "not verified" warning; a date in a publication sentence ("công bố", "ban hành") is not
//     taken as a deadline.
//   * A date before today (Asia/Ho_Chi_Minh) is called past; several different dates are flagged
//     (different milestones, or sources that disagree); a deadline question answered without any
//     date, or not answered, is NOT_FOUND.
// Corpus, manifest and verification status are never changed here.

export const DEADLINE_TZ = "Asia/Ho_Chi_Minh";

/** Today's calendar date in Vietnam, "YYYY-MM-DD". */
export function todayIso(now = Date.now()) {
  const parts = new Intl.DateTimeFormat("en-CA", { timeZone: DEADLINE_TZ, year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(new Date(now));
  const get = (t) => parts.find((p) => p.type === t)?.value;
  return `${get("year")}-${get("month")}-${get("day")}`;
}

/** "YYYY-MM-DD" -> "DD/MM/YYYY"; "--MM-DD" (no year) -> "DD/MM". */
export function dateVi(iso) {
  const [y, m, d] = iso.startsWith("--") ? [null, iso.slice(2, 4), iso.slice(5, 7)] : iso.split("-");
  return y ? `${d}/${m}/${y}` : `${d}/${m}`;
}

const fold = (s) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/đ/g, "d").replace(/Đ/g, "D").toLowerCase();
const DEADLINE_WORDS = /\b(han nop|han chot|han cuoi|han dang ky|han ung tuyen|het han|truoc ngay|cham nhat|deadline|nop ho so|nhan ho so|dang ky|ung tuyen|thoi han|han)\b/;
const PUBLICATION_WORDS = /\b(cong bo|ban hanh|dang tai|dang ngay|ngay ky|ky ngay|cap nhat)\b/;
const QUESTION = /\b(han|moc|deadline|khi nao het han|het han|thoi gian (nop|dang ky|ung tuyen|tuyen sinh|nhan ho so)|ngay (nop|cuoi|het han)|bao gio|khi nao)\b/;
// "hạn chế", "giới hạn", "hạn mức" are limits and "Hàn Quốc" a country, not deadlines.
const LIMITS = /\b(han che|gioi han|han muc|han quoc|tieng han|nguoi han)\b/g;

/** Is the question about an application deadline? ("hạn chế", "giới hạn" are not.) */
export function isDeadlineQuestion(q) {
  return typeof q === "string" && QUESTION.test(fold(q).replace(LIMITS, " "));
}

const valid = (y, m, d) => m >= 1 && m <= 12 && d >= 1 && d <= new Date(Date.UTC(y ?? 2024, m, 0)).getUTCDate();
const pad = (n) => String(n).padStart(2, "0");
// dd/mm/yyyy, dd-mm-yyyy, dd.mm.yyyy, dd/mm (no year), yyyy-mm-dd, "ngày 30 tháng 10 năm 2026".
const DATE = /(\d{4})-(\d{1,2})-(\d{1,2})|(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{4}))?(?![\d/.-]*\d)|(\d{1,2})\s+tháng\s+(\d{1,2})(?:\s*(?:năm|,)?\s*(\d{4}))?/giu;

/** The dates in one sentence, with a year taken from a later date of the same sentence when
 *  missing ("16/11 – 20/11/2026"). */
function datesIn(sentence) {
  const found = [];
  for (const m of sentence.matchAll(DATE)) {
    const y = m[1] ? +m[1] : m[6] ? +m[6] : m[9] ? +m[9] : null;
    const mo = +(m[2] ?? m[5] ?? m[8]);
    const d = +(m[3] ?? m[4] ?? m[7]);
    if (!valid(y, mo, d)) continue;
    found.push({ y, mo, d, at: m.index });
  }
  for (let i = found.length - 1; i >= 0; i--) if (found[i].y === null && i + 1 < found.length) found[i].y = found[i + 1].y;
  return found;
}

/** Deadline dates stated in an answer, "YYYY-MM-DD" or "--MM-DD" (year unknown), in order. */
export function deadlineDates(answer) {
  if (typeof answer !== "string") return [];
  const out = [];
  for (const sentence of answer.split(/(?<=[!?;\n])|\.(?=\s|$)/)) {
    const folded = fold(sentence);
    if (!DEADLINE_WORDS.test(folded.replace(LIMITS, " "))) continue;
    for (const x of datesIn(sentence)) {
      // the words just before the date decide: "công bố ngày 12/10" is a publication date
      const before = fold(sentence.slice(Math.max(0, x.at - 40), x.at));
      const pub = before.search(PUBLICATION_WORDS);
      const due = before.replace(LIMITS, " ").search(DEADLINE_WORDS);
      if (pub >= 0 && pub > due) continue;
      const iso = x.y ? `${x.y}-${pad(x.mo)}-${pad(x.d)}` : `--${pad(x.mo)}-${pad(x.d)}`;
      if (!out.includes(iso)) out.push(iso);
    }
  }
  return out;
}

/**
 * The deadline status of an answer.
 * @param {{ question: string, answer: string | null, verified?: { date: string } | null, now?: number }} input
 * @returns {null | { status: "VERIFIED" | "SOURCE_UNVERIFIED" | "NOT_FOUND", dates: string[], past: string[], several: boolean, today: string }}
 */
export function answerDeadline({ question, answer, verified = null, now = Date.now() }) {
  const today = todayIso(now);
  const dates = deadlineDates(answer);
  if (!dates.length && !isDeadlineQuestion(question)) return null;
  if (verified?.date) return { status: "VERIFIED", dates: [verified.date], past: verified.date < today ? [verified.date] : [], several: false, today };
  if (!dates.length) return { status: "NOT_FOUND", dates: [], past: [], several: false, today };
  const past = dates.filter((d) => !d.startsWith("--") && d < today);
  return { status: "SOURCE_UNVERIFIED", dates, past, several: dates.length > 1, today };
}

/**
 * Plain lines for a notice (rendered as text, no HTML).
 * @param {ReturnType<typeof answerDeadline>} n
 */
export function deadlineLines(n) {
  if (!n) return [];
  const list = (ds) => ds.map(dateVi).join(", ");
  const out = [];
  if (n.status === "NOT_FOUND") {
    out.push("Không tìm thấy hạn nộp trong các nguồn đã duyệt cho câu hỏi này. Ngày công bố tài liệu không phải hạn nộp.");
  } else if (n.status === "VERIFIED") {
    out.push(`Hạn nộp đã xác minh: ${list(n.dates)}.`);
  } else {
    out.push(`Hạn nộp chưa được xác minh. Ngày được ghi nhận trong tài liệu nguồn: ${list(n.dates)}.`);
    if (n.several) out.push("Câu trả lời nêu nhiều ngày khác nhau: có thể là các mốc khác nhau, hoặc các nguồn ghi không thống nhất.");
  }
  if (n.past.length) out.push(`Đã qua so với hôm nay (${dateVi(n.today)}, giờ Việt Nam): ${list(n.past)}. Kỳ tuyển này có thể đã kết thúc.`);
  out.push("Hãy đối chiếu thông báo chính thức trước khi nộp hồ sơ.");
  return out;
}

/** Explore and the programme page: the catalogue's deadline state of a cycle. */
export function cycleDeadline(cycle, now = Date.now()) {
  const d = cycle && typeof cycle.deadline === "object" && cycle.deadline?.verified === true && typeof cycle.deadline.date === "string" ? cycle.deadline.date : null;
  if (!d) return { status: "NOT_VERIFIED", text: "Chưa có hạn nộp đã xác minh" };
  return d < todayIso(now)
    ? { status: "VERIFIED_PAST", text: `Hạn nộp ${dateVi(d)} (đã qua)` }
    : { status: "VERIFIED", text: `Hạn nộp ${dateVi(d)}` };
}

export const CATALOGUE_DEADLINE_NOTE = "Hạn nộp chưa được xác minh. Ngày công bố không phải hạn nộp. Xem thông báo chính thức trước khi đăng ký.";
