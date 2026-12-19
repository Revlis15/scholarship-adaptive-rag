// D2-03: one deadline rule for Explore, the programme page and Chat AI. Deterministic, no model.
//   * A deadline is VERIFIED only from catalogue metadata marked verified (the approved
//     publication has none today: cycles carry a publication date, which is never a deadline).
//   * A date the answer states in a deadline sentence is a date RECORDED IN A SOURCE, shown with a
//     "not verified" warning; a date in a publication sentence ("công bố", "ban hành") is not
//     taken as a deadline.
//   * Each date is classed by its label (deadline, registration close, opening, programme dates);
//     only deadline dates are checked against today (Asia/Ho_Chi_Minh), and only several different
//     deadline dates are flagged; a deadline question answered without one is NOT_FOUND.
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
    found.push({ y, mo, d, at: m.index, end: m.index + m[0].length });
  }
  for (let i = found.length - 1; i >= 0; i--) if (found[i].y === null && i + 1 < found.length) found[i].y = found[i + 1].y;
  return found;
}

// D2-UAT: what a date is for, from the words just before it (the closest label wins). Only DUE
// dates are application deadlines; the others are shown as what they are, never as a deadline or
// as a conflict. Registration close ("kết thúc đăng ký") is a deadline only when no DUE date is
// stated: a source page can label a programme date as a registration date (HUST-003 shows the
// exchange period under "Ngày bắt đầu/kết thúc đăng ký" while its own "Hạn nộp hồ sơ" is earlier).
const KINDS = [
  ["PUBLISHED", PUBLICATION_WORDS],
  ["PROGRAMME", /\b(bat dau|ket thuc) (chuong trinh|trao doi|khoa hoc|hoc ky|ky hoc|mobility|du an|chuyen di|thuc tap)|khoi hanh|nhap hoc|thoi gian (thuc hien|trao doi|hoc tap|dien ra)|ngay (di|ve|den)|bat dau (hoc|di)|mobility\b/g],
  ["OPENS", /\b(mo dang ky|bat dau dang ky|bat dau nhan ho so|mo cong|mo nhan ho so|tu ngay)\b/g],
  ["REG_CLOSE", /\b(ket thuc dang ky|ket thuc nhan ho so|dong dang ky|dong cong)\b/g],
  ["DUE", /\b(han nop|han chot|han cuoi|han dang ky|han ung tuyen|het han|truoc ngay|cham nhat|deadline|thoi han)\b/g],
];
const RANGE = /^\s*(?:-|–|—|den|toi|den het|den ngay)\s*(?:ngay\s*)?$/;

function kindBefore(segment) {
  const s = fold(segment).replace(LIMITS, " ");
  let best = null, at = -1;
  for (const [kind, re] of KINDS) {
    const g = new RegExp(re.source, "g");
    for (const m of s.matchAll(g)) if (m.index >= at) { at = m.index; best = kind; }
  }
  return best ?? "RECORDED"; // a date in a deadline sentence without a closer label
}

/**
 * Every date in the deadline sentences of an answer, with what it is for.
 * @returns {{ iso: string, kind: "DUE" | "REG_CLOSE" | "OPENS" | "PROGRAMME" | "RECORDED" }[]}
 */
export function classifiedDates(answer) {
  if (typeof answer !== "string") return [];
  const out = [];
  for (const sentence of answer.split(/(?<=[!?;\n])|\.(?=\s|$)/)) {
    if (!DEADLINE_WORDS.test(fold(sentence).replace(LIMITS, " "))) continue;
    const ds = datesIn(sentence);
    const kinds = [];
    ds.forEach((x, i) => {
      const from = i ? ds[i - 1].end : 0;
      const between = sentence.slice(from, x.at);
      // "11/03/2026 – 10/04/2026", "từ 01/11 đến 20/11": one window, opening and closing
      if (i && RANGE.test(fold(between))) {
        const prev = kinds[i - 1];
        if (prev === "PROGRAMME" || prev === "PUBLISHED") { kinds.push(prev); return; }
        kinds[i - 1] = "OPENS";
        kinds.push(prev === "REG_CLOSE" ? "REG_CLOSE" : "DUE");
        return;
      }
      kinds.push(kindBefore(sentence.slice(Math.max(from, x.at - 60), x.at)));
    });
    ds.forEach((x, i) => {
      if (kinds[i] === "PUBLISHED") return;
      const iso = x.y ? `${x.y}-${pad(x.mo)}-${pad(x.d)}` : `--${pad(x.mo)}-${pad(x.d)}`;
      if (!out.some((o) => o.iso === iso && o.kind === kinds[i])) out.push({ iso, kind: kinds[i] });
    });
  }
  return out;
}

const uniq = (xs) => [...new Set(xs)];

/** The application deadline dates an answer states: DUE dates, else registration close, else
 *  dates recorded in a deadline sentence without a closer label. "YYYY-MM-DD" or "--MM-DD". */
export function deadlineDates(answer) {
  return pickDeadline(classifiedDates(answer)).dates;
}

function pickDeadline(all) {
  const of = (k) => uniq(all.filter((x) => x.kind === k).map((x) => x.iso));
  const due = of("DUE"), reg = of("REG_CLOSE"), rec = of("RECORDED");
  const dates = due.length ? due : reg.length ? reg : rec;
  const tier = due.length ? "DUE" : reg.length ? "REG_CLOSE" : rec.length ? "RECORDED" : null;
  return {
    dates, tier,
    opens: of("OPENS").filter((d) => !dates.includes(d)),
    otherClose: tier === "DUE" ? reg.filter((d) => !dates.includes(d)) : [],
    programme: of("PROGRAMME").filter((d) => !dates.includes(d)),
  };
}

/**
 * The deadline status of an answer.
 * `supported`: the dates the cited sources state verbatim (API citation support), or null when
 * unknown; a deadline date outside it is flagged as not shown by the cited excerpts (D2 UAT-2).
 * @param {{ question: string, answer: string | null, verified?: { date: string } | null, now?: number, supported?: string[] | null }} input
 */
export function answerDeadline({ question, answer, verified = null, now = Date.now(), supported = null }) {
  const today = todayIso(now);
  const all = classifiedDates(answer);
  if (!all.length && !isDeadlineQuestion(question)) return null;
  const p = pickDeadline(all);
  const extra = { opens: p.opens, otherClose: p.otherClose, programme: p.programme };
  if (verified?.date) return { status: "VERIFIED", dates: [verified.date], past: verified.date < today ? [verified.date] : [], several: false, today, ...extra };
  if (!p.dates.length) {
    if (!isDeadlineQuestion(question)) return null;
    return { status: "NOT_FOUND", dates: [], past: [], several: false, today, ...extra };
  }
  const past = p.dates.filter((d) => !d.startsWith("--") && d < today);
  const inSource = (d) => supported.includes(d) || supported.some((s) => s.slice(-6) === d.slice(-6) && (s.startsWith("--") || d.startsWith("--")));
  const unsupported = Array.isArray(supported) ? p.dates.filter((d) => !inSource(d)) : [];
  // several = more than one DIFFERENT date for the same thing: the sources (or rounds) disagree
  return { status: "SOURCE_UNVERIFIED", dates: p.dates, past, several: p.dates.length > 1, today, ...extra, ...(unsupported.length ? { unsupported } : {}) };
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
    out.push(`Hạn nộp chưa được xác minh. Hạn nộp ghi trong tài liệu nguồn: ${list(n.dates)}.`);
    if (n.several) out.push("Câu trả lời nêu nhiều hạn nộp khác nhau: có thể thuộc các đợt hoặc đối tượng khác nhau, hoặc các nguồn ghi không thống nhất.");
    if (n.unsupported?.length) out.push(`Không tìm thấy ngày ${list(n.unsupported)} nguyên văn trong các đoạn nguồn được dẫn; đừng dựa vào ngày này khi chưa mở nguồn chính thức.`);
  }
  if (n.opens?.length) out.push(`Ngày mở nhận hồ sơ ghi trong nguồn: ${list(n.opens)} (không phải hạn nộp).`);
  if (n.otherClose?.length) out.push(`Nguồn còn ghi “kết thúc đăng ký” ngày ${list(n.otherClose)}, khác hạn nộp hồ sơ nêu trên; có thể là mốc khác, hãy đối chiếu.`);
  if (n.programme?.length) out.push(`Ngày bắt đầu/kết thúc chương trình hoặc chuyến đi (không phải hạn nộp): ${list(n.programme)}.`);
  if (n.past.length) out.push(`Hạn nộp đã qua so với hôm nay (${dateVi(n.today)}, giờ Việt Nam): ${list(n.past)}.${n.past.length === n.dates.length ? " Kỳ tuyển này có thể đã kết thúc." : ""}`);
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
