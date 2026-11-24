// Phase 7: the SYNTHETIC dev content profile, generated deterministically from this file alone.
//   node scripts/make-dev-synthetic.mjs           writes the snapshot, its manifests and the RAW HTML
//   node scripts/make-dev-synthetic.mjs --check   exits 1 when a committed output differs
// Everything here is fictional: IDs start with SYN-, names with [SYNTHETIC], links point to
// example.org. No HUST source, corpus file, person or e-mail address is read or written.
// Outputs:
//   web/content/dev_synthetic/{data,overlay,schema,url-policy}.json + SNAPSHOT_MANIFEST.json
//   web/publication/dev_synthetic/PUBLICATION_MANIFEST.json   (PENDING; an owner approval of the
//       same snapshot digest is kept as written, never set here)
//   fixtures/dev_synthetic/html/<DOC-ID>.html + fixtures/dev_synthetic/elt_manifest.json (Phase 7C)
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { linkAuditOf, validateSnapshot } from "../lib/r3/metadata.mjs";
import { validatePublication } from "../lib/r3/publication.mjs";
import { DIGEST_FORMAT, MANIFEST_STATUS, SCHEMA_VERSION, snapshotDigest } from "./snapshot-digest.mjs";

const WEB = path.resolve(import.meta.dirname, "..");
const REPO = path.resolve(WEB, "..");
const CONTENT = path.join(WEB, "content/dev_synthetic");
const PUBLICATION = path.join(WEB, "publication/dev_synthetic/PUBLICATION_MANIFEST.json");
const RAW_DIR = path.join(REPO, "fixtures/dev_synthetic/html"); // not "raw/": that name is git-ignored for the corpus
const ELT_MANIFEST = path.join(REPO, "fixtures/dev_synthetic/elt_manifest.json");
export const SNAPSHOT_VERSION = "DEV-SYNTHETIC-1";
export const DIGEST_PATH = "web/content/dev_synthetic";
export const RAW_PREFIX = "raw/dev-synthetic-phase7";
const sha256 = (bytes) => createHash("sha256").update(bytes).digest("hex");
const json = (value) => JSON.stringify(value, null, 2) + "\n";

const SYN_NOTE = "[SYNTHETIC] Tài liệu hư cấu dùng để kiểm thử ScholarLens. Không phải thông tin học bổng thật.";

const PROGRAMMES = [
  { id: "SYN-EX-AURORA", name: "[SYNTHETIC] Aurora Exchange Lab", country: "Nordhaven (hư cấu)", level: "Đại học", type: "exchange", mono: "AU", cycles: ["SYN-CY-AURORA-2027"] },
  { id: "SYN-EX-BOREAL", name: "[SYNTHETIC] Boreal Semester Bridge", country: "Valdoria (hư cấu)", level: "Đại học, thạc sĩ", type: "exchange", mono: "BO", cycles: ["SYN-CY-BOREAL-2027", "SYN-CY-BOREAL-2028"] },
  { id: "SYN-DEG-MERIDIAN", name: "[SYNTHETIC] Meridian Graduate Fellowship", country: "Valdoria (hư cấu)", level: "Thạc sĩ", type: "degree", mono: "ME", cycles: ["SYN-CY-MERIDIAN-2027"] },
  { id: "SYN-RES-LANTERN", name: "[SYNTHETIC] Lantern Research Residency", country: "Nordhaven (hư cấu)", level: "Đại học (năm cuối), thạc sĩ", type: "research", mono: "LA", cycles: ["SYN-CY-LANTERN-2027"] },
];

const CYCLES = [
  { id: "SYN-CY-AURORA-2027", pid: "SYN-EX-AURORA", label: "[SYNTHETIC] 2027 · học kỳ mùa thu", kind: "Trao đổi có học bổng", pub: "2026-10-01" },
  { id: "SYN-CY-BOREAL-2027", pid: "SYN-EX-BOREAL", label: "[SYNTHETIC] 2027 · đợt 1", kind: "Trao đổi tự túc một phần", pub: "2026-10-05" },
  { id: "SYN-CY-BOREAL-2028", pid: "SYN-EX-BOREAL", label: "[SYNTHETIC] 2028 · dự kiến", kind: "Trao đổi tự túc một phần", pub: "2026-10-05" },
  { id: "SYN-CY-MERIDIAN-2027", pid: "SYN-DEG-MERIDIAN", label: "[SYNTHETIC] 2027–2029", kind: "Học bổng toàn phần", pub: "2026-09-20" },
  { id: "SYN-CY-LANTERN-2027", pid: "SYN-RES-LANTERN", label: "[SYNTHETIC] Hè 2027", kind: "Nghiên cứu ngắn hạn", pub: "2026-10-12" },
];
const SUBCALLS = { "SYN-CY-BOREAL-2027": [{ row: "SYN-ROW-BOREAL-2027-C2", label: "[SYNTHETIC] Đợt 2" }] };

// Source documents: the record shown on the web and the text of its RAW HTML (sections §1..§n).
const ISSUER = "Văn phòng Hợp tác Quốc tế mẫu (hư cấu)";
const DOCS = [
  {
    id: "SYN-DOC-AURORA-CALL", pid: "SYN-EX-AURORA", tier: "hust", type: "SYNTHETIC_ANNOUNCEMENT_HTML", adm: "ADMITTED",
    title: "[SYNTHETIC] Thông báo tuyển chọn Aurora Exchange Lab 2027", issuer: ISSUER, cycle: "2027", pub: "2026-10-01", eff: "2026-10-01",
    url: "https://example.org/scholarlens-synthetic/aurora-exchange-lab", audit: { status: "VERIFIED", date: "2026-11-24" },
    sections: [
      ["Giới thiệu", "Aurora Exchange Lab là chương trình trao đổi một học kỳ tại Đại học Nordhaven, dành cho sinh viên đại học."],
      ["Đối tượng và điều kiện", "Sinh viên đại học từ năm thứ hai, điểm trung bình tích lũy từ 3,0/4,0 và có chứng chỉ tiếng Anh tương đương IELTS 6.0."],
      ["Quyền lợi", "Người trúng tuyển được miễn học phí tại trường đối tác và nhận trợ cấp sinh hoạt 800 đơn vị mỗi tháng."],
      ["Hồ sơ", "Hồ sơ gồm đơn đăng ký, bảng điểm, một thư giới thiệu của giảng viên và bản sao chứng chỉ tiếng Anh."],
      ["Hạn nộp", "Hạn nộp hồ sơ Aurora Exchange Lab là ngày 15/03/2027 qua cổng nộp hồ sơ mẫu."],
      ["Quy trình", "Văn phòng mẫu xét hồ sơ, phỏng vấn trực tuyến và công bố kết quả Aurora vào ngày 30/04/2027."],
    ],
  },
  {
    id: "SYN-DOC-BOREAL-PARTNER", pid: "SYN-EX-BOREAL", tier: "partner", type: "SYNTHETIC_PARTNER_GUIDE_HTML", adm: "ADMITTED",
    title: "[SYNTHETIC] Hướng dẫn của Học viện Valdoria cho Boreal Semester Bridge", issuer: "Học viện Valdoria (hư cấu)", cycle: "2027", pub: "2026-10-05", eff: "UNKNOWN",
    url: "https://example.org/scholarlens-synthetic/boreal-semester-bridge", audit: { status: "NOT_VERIFIED", date: "2026-11-24", reasonCode: "SYNTHETIC_NOT_AUDITED" },
    sections: [
      ["Giới thiệu", "Boreal Semester Bridge là chương trình trao đổi kéo dài 5 tháng tại Học viện Valdoria."],
      ["Điều kiện", "Ứng viên bậc đại học hoặc thạc sĩ, kết quả học tập khá trở lên và có chứng chỉ ngoại ngữ trình độ B2."],
      ["Hồ sơ", "Hồ sơ Boreal gồm kế hoạch học tập hai trang, bảng điểm song ngữ và giấy xác nhận sinh viên."],
      ["Hạn nộp đợt 1", "Đợt 1 của Boreal nhận hồ sơ đến ngày 01/02/2027."],
      ["Đợt 2", "Đợt 2 của Boreal nhận hồ sơ bổ sung đến ngày 10/05/2027 nếu còn chỉ tiêu."],
      ["Nghĩa vụ", "Sinh viên Boreal tự mua bảo hiểm y tế và đóng phí ký túc xá theo quy định của Học viện Valdoria."],
    ],
  },
  {
    id: "SYN-DOC-MERIDIAN-GUIDE", pid: "SYN-DEG-MERIDIAN", tier: "partner", type: "SYNTHETIC_PARTNER_GUIDE_HTML", adm: "ADMITTED",
    title: "[SYNTHETIC] Hướng dẫn học bổng Meridian Graduate Fellowship", issuer: "Đại học Meridian (hư cấu)", cycle: "2027–2029", pub: "2026-09-20", eff: "2026-09-20",
    url: null,
    sections: [
      ["Giới thiệu", "Meridian Graduate Fellowship là học bổng toàn phần bậc thạc sĩ trong hai năm tại Đại học Meridian."],
      ["Điều kiện", "Người có bằng cử nhân loại khá trở lên, không quá 30 tuổi tại thời điểm nộp hồ sơ."],
      ["Quyền lợi", "Học bổng Meridian chi trả học phí, vé máy bay khứ hồi và sinh hoạt phí hằng tháng."],
      ["Hồ sơ", "Hồ sơ Meridian gồm bài luận tối đa 500 từ, hai thư giới thiệu và bằng cử nhân."],
      ["Hạn nộp", "Hạn nộp hồ sơ Meridian là ngày 20/01/2027."],
      ["Nghĩa vụ", "Người nhận học bổng Meridian cam kết làm việc trong nước ít nhất hai năm sau khi tốt nghiệp."],
    ],
  },
  {
    id: "SYN-DOC-LANTERN-CALL", pid: "SYN-RES-LANTERN", tier: "hust", type: "SYNTHETIC_ANNOUNCEMENT_HTML", adm: "ADMITTED",
    title: "[SYNTHETIC] Thông báo Lantern Research Residency 2027", issuer: ISSUER, cycle: "Hè 2027", pub: "2026-10-12", eff: "2026-10-12",
    url: null,
    sections: [
      ["Giới thiệu", "Lantern Research Residency là chương trình nghiên cứu kéo dài 8 tuần tại Viện Lantern ở Nordhaven."],
      ["Điều kiện", "Sinh viên đại học năm cuối hoặc học viên thạc sĩ có định hướng nghiên cứu."],
      ["Hồ sơ", "Hồ sơ Lantern cần kế hoạch nghiên cứu dài 2 trang và thư đồng ý của người hướng dẫn."],
      ["Hạn nộp", "Hạn nộp hồ sơ Lantern là ngày 05/04/2027."],
      ["Quyền lợi", "Lantern hỗ trợ chỗ ở và phụ cấp nghiên cứu trong 8 tuần."],
    ],
  },
  {
    id: "SYN-DOC-REGULATION", pid: "SYN-REG-GENERAL", tier: "reg", type: "SYNTHETIC_REGULATION_HTML", adm: "ADMITTED",
    title: "[SYNTHETIC] Quy chế mẫu về trao đổi sinh viên quốc tế", issuer: ISSUER, cycle: "Hiệu lực 2026-09-01", pub: "2026-09-01", eff: "2026-09-01",
    url: null,
    sections: [
      ["Phạm vi", "Quy chế mẫu áp dụng cho mọi chương trình trao đổi và học bổng trong bộ dữ liệu tổng hợp."],
      ["Điều kiện chung", "Sinh viên không bị kỷ luật và đã hoàn thành nghĩa vụ học phí trước khi đi trao đổi."],
      ["Quyền lợi chung", "Mức hỗ trợ chung do quỹ mẫu quyết định từng năm."],
      ["Hồ sơ chung", "Mọi hồ sơ phải có xác nhận của khoa quản lý."],
      ["Quy trình chung", "Khoa xét sơ bộ, văn phòng mẫu tổng hợp danh sách và công nhận tín chỉ sau khi sinh viên về nước."],
      ["Bảo hiểm", "Người tham gia trao đổi bắt buộc có bảo hiểm y tế quốc tế trong toàn bộ thời gian ở nước ngoài."],
    ],
  },
  {
    id: "SYN-DOC-MERIDIAN-DRAFT", pid: "SYN-DEG-MERIDIAN", tier: "partner", type: "SYNTHETIC_DRAFT_HTML", adm: "PENDING",
    title: "[SYNTHETIC] Bản nháp phụ lục Meridian (chưa duyệt)", issuer: "Đại học Meridian (hư cấu)", cycle: "2027–2029", pub: "2026-11-01", eff: "UNKNOWN",
    url: null,
    sections: [["Phụ lục nháp", "Bản nháp nêu khoản trợ cấp đặc biệt Zephyr 9.999 đơn vị cho người nhận học bổng."]],
  },
  {
    id: "SYN-DOC-LANTERN-OLD", pid: "SYN-RES-LANTERN", tier: "hust", type: "SYNTHETIC_ANNOUNCEMENT_HTML", adm: "REJECTED",
    title: "[SYNTHETIC] Thông báo Lantern bản cũ (bị loại)", issuer: ISSUER, cycle: "Hè 2026", pub: "2025-10-12", eff: "UNKNOWN",
    url: null,
    sections: [["Yêu cầu cũ", "Bản cũ yêu cầu chứng nhận Obsidian hạng 7 cho mọi ứng viên."]],
  },
];

const cell = (st, ...refs) => ({ st, refs: refs.map(([src, loc]) => ({ src, loc, ok: true })) });
const NF = cell("NOT_FOUND");
const COVERAGE = {
  "SYN-CY-AURORA-2027": {
    eligibility: cell("SOURCED", ["SYN-DOC-AURORA-CALL", "§2"]), benefits: cell("SOURCED", ["SYN-DOC-AURORA-CALL", "§3"]),
    deadlines: cell("SOURCED", ["SYN-DOC-AURORA-CALL", "§5"]), documents: cell("SOURCED", ["SYN-DOC-AURORA-CALL", "§4"]),
    process: cell("SOURCED", ["SYN-DOC-AURORA-CALL", "§6"]), exceptions: NF, obligations: cell("PARTIAL"),
    credit: cell("SOURCED", ["SYN-DOC-REGULATION", "§5"]), other: NF,
  },
  "SYN-CY-BOREAL-2027": {
    eligibility: cell("SOURCED", ["SYN-DOC-BOREAL-PARTNER", "§2"]), benefits: cell("MISSING"),
    deadlines: cell("SOURCED", ["SYN-DOC-BOREAL-PARTNER", "§4"]), documents: cell("SOURCED", ["SYN-DOC-BOREAL-PARTNER", "§3"]),
    process: cell("PARTIAL", ["SYN-DOC-REGULATION", "§5"]), exceptions: NF,
    obligations: cell("SOURCED", ["SYN-DOC-BOREAL-PARTNER", "§6"], ["SYN-DOC-REGULATION", "§6"]), credit: cell("UNSPECIFIED"), other: cell("NOT_CAPTURED"),
  },
  "SYN-ROW-BOREAL-2027-C2": {
    eligibility: cell("SOURCED", ["SYN-DOC-BOREAL-PARTNER", "§2"]), benefits: cell("MISSING"),
    deadlines: cell("SOURCED", ["SYN-DOC-BOREAL-PARTNER", "§5"]), documents: cell("SOURCED", ["SYN-DOC-BOREAL-PARTNER", "§3"]),
    process: NF, exceptions: NF, obligations: NF, credit: NF, other: NF,
  },
  "SYN-CY-BOREAL-2028": {
    eligibility: cell("HISTORICAL", ["SYN-DOC-BOREAL-PARTNER", "§2"]), benefits: cell("MISSING"), deadlines: cell("MISSING"),
    documents: cell("MISSING"), process: cell("MISSING"), exceptions: NF, obligations: NF, credit: NF, other: NF,
  },
  "SYN-CY-MERIDIAN-2027": {
    eligibility: cell("SOURCED", ["SYN-DOC-MERIDIAN-GUIDE", "§2"]), benefits: cell("SOURCED", ["SYN-DOC-MERIDIAN-GUIDE", "§3"]),
    deadlines: cell("SOURCED", ["SYN-DOC-MERIDIAN-GUIDE", "§5"]), documents: cell("SOURCED", ["SYN-DOC-MERIDIAN-GUIDE", "§4"]),
    process: NF, exceptions: NF, obligations: cell("SOURCED", ["SYN-DOC-MERIDIAN-GUIDE", "§6"]),
    credit: cell("NOT_APPLICABLE"), other: cell("SOURCED", ["SYN-DOC-MERIDIAN-DRAFT", "§1"]), // unpublished source: public cell drops to UNKNOWN
  },
  "SYN-CY-LANTERN-2027": {
    eligibility: cell("SOURCED", ["SYN-DOC-LANTERN-CALL", "§2"]), benefits: cell("SOURCED", ["SYN-DOC-LANTERN-CALL", "§5"]),
    deadlines: cell("SOURCED", ["SYN-DOC-LANTERN-CALL", "§4"]), documents: cell("SOURCED", ["SYN-DOC-LANTERN-CALL", "§3"]),
    process: cell("PARTIAL"), exceptions: NF, obligations: NF, credit: cell("NOT_APPLICABLE"),
    other: cell("HISTORICAL", ["SYN-DOC-LANTERN-OLD", "§1"]),
  },
};
const DOC026 = {
  scope: { src: "SYN-DOC-REGULATION", loc: "§1", ok: true, name: "[SYNTHETIC] Phạm vi áp dụng" },
  eligibility: { src: "SYN-DOC-REGULATION", loc: "§2", ok: true, name: "[SYNTHETIC] Điều kiện chung" },
  benefits: { src: "SYN-DOC-REGULATION", loc: "§3", ok: true, name: "[SYNTHETIC] Quyền lợi chung" },
  documents: { src: "SYN-DOC-REGULATION", loc: "§4", ok: true, name: "[SYNTHETIC] Hồ sơ chung" },
  process: { src: "SYN-DOC-REGULATION", loc: "§5", ok: true, name: "[SYNTHETIC] Quy trình chung" },
};

function rawHtml(doc) {
  const sections = doc.sections.map(([h, t], i) => `<h2>§${i + 1} ${h}</h2>\n<p>${t}</p>`).join("\n");
  return `<!doctype html>\n<html lang="vi">\n<head><meta charset="utf-8"><title>${doc.title}</title></head>\n<body>\n<h1>${doc.title}</h1>\n<p>${SYN_NOTE}</p>\n${sections}\n</body>\n</html>\n`;
}

export function build() {
  const raws = Object.fromEntries(DOCS.map((d) => [d.id, Buffer.from(rawHtml(d), "utf8")]));
  const docs = DOCS.map((d) => ({
    id: d.id, pid: d.pid, title: d.title, issuer: d.issuer, type: d.type, cycle: d.cycle, pub: d.pub, eff: d.eff,
    fmt: "HTML", pages: null, ver: d.adm === "ADMITTED" ? "CONTENT_VERIFIED" : "NOT_VERIFIED", adm: d.adm,
    sha: sha256(raws[d.id]).slice(0, 12), url: d.url, tier: d.tier,
    linkAudit: d.url ? linkAuditOf({ audit: d.audit }) : null,
  }));
  const programmes = PROGRAMMES.map((p) => ({
    ...p,
    nHust: docs.filter((d) => d.pid === p.id && d.tier === "hust").length,
    nReg: docs.filter((d) => d.pid === p.id && d.tier === "reg").length,
    nPartner: docs.filter((d) => d.pid === p.id && d.tier === "partner").length,
  }));
  const tabs = { exchange: 0, degree: 0, research: 0 };
  for (const p of programmes) tabs[p.type] += 1;
  const data = {
    programmes, cycles: CYCLES, docs, coverage: COVERAGE, subcalls: SUBCALLS, doc026: DOC026,
    issues: [{ id: "SYN-ISS-001", sources: ["SYN-DOC-AURORA-CALL", "SYN-DOC-REGULATION"], type: "DATE", status: "CONFLICT_CANDIDATE" }],
    supersedes: [{ a: "SYN-DOC-REGULATION", b: "SYN-DOC-LANTERN-OLD" }],
    counts: {
      programmes: programmes.length, cycles: CYCLES.length, rows: Object.keys(COVERAGE).length, docs: docs.length,
      admitted: docs.filter((d) => d.adm === "ADMITTED").length, pending: docs.filter((d) => d.adm === "PENDING").length,
      rejected: docs.filter((d) => d.adm === "REJECTED").length, tHust: docs.filter((d) => d.tier === "hust").length,
      tReg: docs.filter((d) => d.tier === "reg").length, tPartner: docs.filter((d) => d.tier === "partner").length, tabs,
    },
    typeLabel: { exchange: "Trao đổi", degree: "Học bổng cấp bằng", research: "Nghiên cứu · thực tập" },
  };
  const overlay = {
    defaultSource: "SYN-DOC-AURORA-CALL",
    learnerStripSnapshot: "[SYNTHETIC] Dữ liệu thử nghiệm hư cấu DEV-SYNTHETIC-1, không phải thông tin học bổng thật",
    policyNote: "[SYNTHETIC] Quy chế mẫu SYN-DOC-REGULATION áp dụng chung; cần đối chiếu riêng cho từng chương trình.",
    eligibilityPolicyNote: "[SYNTHETIC] Điều kiện chung của quy chế mẫu không tự cộng vào điều kiện chương trình.",
    conflictResolvedNote: "[SYNTHETIC] Quy chế mẫu thay thế thông báo Lantern bản cũ (bị loại).",
    checklistOverrides: {
      "SYN-CY-AURORA-2027": [
        { g: "[SYNTHETIC] Đường nộp mẫu", t: "Thư giới thiệu của giảng viên", src: "SYN-DOC-AURORA-CALL", loc: "§4" },
        { g: "[SYNTHETIC] Đường nộp mẫu", t: "Nộp hồ sơ trực tuyến trước hạn", src: "SYN-DOC-AURORA-CALL", loc: "§5", due: true },
      ],
    },
    admin: {
      corpusName: "DEV-SYNTHETIC", corpusDate: "2026-11-24", corpusRoot: "(tổng hợp, không có corpus)",
      adminStripSnapshot: "[SYNTHETIC] Snapshot thử nghiệm DEV-SYNTHETIC-1",
      anomaly: {
        id: "SYN-ISS-001", tags: ["SYN-ISS-001", "DATE", "CONFLICT_CANDIDATE"],
        rows: [["Hạn nộp", "Văn phòng mẫu", "15/03/2027", "SYN-DOC-AURORA-CALL · §5"]],
        notes: ["[SYNTHETIC] Bất thường mẫu để kiểm giao diện quản trị."],
      },
    },
  };
  const urlPolicy = {
    policyVersion: "hust-r3-url-policy/1",
    scope: { corpus: "DEV-SYNTHETIC", snapshotDate: "2026-11-24", collection: "docs", reviewKind: "SYNTHETIC", reviewedBy: "generator (scripts/make-dev-synthetic.mjs)", limits: "Synthetic example.org links; no real source." },
    mustWithhold: ["SYN-DOC-LANTERN-OLD"],
    entries: {
      ...Object.fromEntries(DOCS.filter((d) => d.url).map((d) => [d.id, { decision: "ALLOW", sha256: sha256(d.url), host: new URL(d.url).hostname, audit: d.audit }])),
      "SYN-DOC-LANTERN-OLD": { decision: "WITHHOLD", reason: "Synthetic REJECTED source: the link is withheld." },
    },
  };
  // The schema is the HUST metadata schema (structure only, no data): the same projection code runs.
  const schema = JSON.parse(fs.readFileSync(path.join(CONTENT, "schema.json"), "utf8"));
  const files = { "data.json": json(data), "overlay.json": json(overlay), "schema.json": json(schema), "url-policy.json": json(urlPolicy) };
  const core = {
    snapshotVersion: SNAPSHOT_VERSION, schemaVersion: SCHEMA_VERSION, digestFormat: DIGEST_FORMAT, status: MANIFEST_STATUS,
    sourceSha256: sha256(fs.readFileSync(import.meta.filename)),
    files: Object.fromEntries(Object.entries(files).map(([n, b]) => [n, sha256(Buffer.from(b, "utf8"))])),
    controlledDelta: { urlsWithheld: [], fieldsDropped: [] },
  };
  const snapshotManifest = { ...core, snapshotSha256: snapshotDigest(core, DIGEST_PATH) };
  const published = docs.filter((d) => d.adm === "ADMITTED").map((d) => d.id);
  const publication = {
    format: "scholarlens-public-publication/1", publicationId: "DEV-SYNTHETIC-PUBLICATION-1",
    status: "PENDING_OWNER_PUBLICATION_APPROVAL", snapshotVersion: SNAPSHOT_VERSION, snapshotSha256: snapshotManifest.snapshotSha256,
    approvedBy: null, approvedOn: null, decisionSource: null,
    proposal: { by: "implementer (Claude Code), Phase 7A", on: "2026-11-24", rule: "SYNTHETIC dev profile only: all 4 programmes and 5 cycles; the 5 ADMITTED sources; PENDING and REJECTED sources are not published. Same fields as the HUST proposal." },
    fields: {
      programmes: ["id", "name", "country", "level", "type", "mono", "cycles", "nHust", "nReg", "nPartner"],
      cycles: ["id", "pid", "label", "kind", "pub"],
      docs: ["id", "pid", "title", "issuer", "type", "cycle", "pub", "eff", "fmt", "pages", "adm", "tier", "url"],
      overlay: ["defaultSource", "learnerStripSnapshot", "policyNote", "eligibilityPolicyNote", "conflictResolvedNote", "checklistOverrides"],
    },
    programmes: programmes.map((p) => p.id), cycles: CYCLES.map((c) => c.id), docs: published,
    withheld: {
      docs: docs.filter((d) => d.adm !== "ADMITTED").map((d) => ({ id: d.id, admission: d.adm })),
      docFields: ["ver", "sha", "linkAudit"], sections: ["issues", "admin overlay"],
    },
  };
  const elt = {
    manifest_version: 1, corpus_label: "dev-synthetic-phase7",
    documents: DOCS.map((d) => ({
      document_id: d.id, raw_key: `${RAW_PREFIX}/${d.id}.html`, sha256: sha256(raws[d.id]), mime: "text/html",
      admission: d.adm, title: d.title, url: d.url, metadata: { synthetic: true, programme_id: d.pid, tier: d.tier },
    })),
  };
  return { files, snapshotManifest, publication, raws, elt, data, overlay, schema, urlPolicy };
}

function keepApproval(fresh) {
  if (!fs.existsSync(PUBLICATION)) return fresh;
  const current = JSON.parse(fs.readFileSync(PUBLICATION, "utf8"));
  // An owner approval stays only for the very same snapshot digest and record scope.
  const same = current.snapshotSha256 === fresh.snapshotSha256 &&
    ["programmes", "cycles", "docs", "fields"].every((k) => JSON.stringify(current[k]) === JSON.stringify(fresh[k]));
  return same && current.status === "OWNER_APPROVED" ? current : fresh;
}

if (import.meta.main ?? process.argv[1] === import.meta.filename) {
  const out = build();
  const problems = validateSnapshot({ data: out.data, overlay: out.overlay, schema: out.schema, policy: out.urlPolicy, sha256 });
  const publication = keepApproval(out.publication);
  problems.push(...validatePublication(publication, out.snapshotManifest, out.data));
  if (problems.length) { console.error(problems.join("\n")); process.exit(1); }
  const targets = new Map([
    ...Object.entries(out.files).map(([n, b]) => [path.join(CONTENT, n), b]),
    [path.join(CONTENT, "SNAPSHOT_MANIFEST.json"), json(out.snapshotManifest)],
    [PUBLICATION, json(publication)],
    [ELT_MANIFEST, json(out.elt)],
    ...Object.entries(out.raws).map(([id, b]) => [path.join(RAW_DIR, `${id}.html`), b]),
  ]);
  const check = process.argv.includes("--check");
  let stale = 0;
  for (const [file, body] of targets) {
    const bytes = Buffer.isBuffer(body) ? body : Buffer.from(body, "utf8");
    const same = fs.existsSync(file) && fs.readFileSync(file).equals(bytes);
    if (check) { if (!same) { stale++; console.error(`stale: ${path.relative(REPO, file)}`); } continue; }
    fs.mkdirSync(path.dirname(file), { recursive: true });
    if (!same) fs.writeFileSync(file, bytes);
  }
  if (check && stale) process.exit(1);
  console.log(`${SNAPSHOT_VERSION} ${out.snapshotManifest.snapshotSha256} publication ${publication.status}${check ? " (up to date)" : ""}`);
}
