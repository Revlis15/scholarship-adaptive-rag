// PDA-05: the catalogue facts the API checked against a question's premise, as plain lines.
// Conflicts (ABSTAIN PREMISE_CONFLICT) state the verified fact and ask; notes accompany an answer.
// Only fields the API sent are used; an unknown kind or a malformed finding is left out. React
// renders the lines as text (no HTML).

/** D2-05: shown under every premise conflict: the facts not named above are not confirmed either. */
export const PREMISE_REST_UNCHECKED = "ScholarLens chưa kiểm chứng các chi tiết khác trong câu hỏi (ví dụ bậc học, thời gian, số tiền); không coi chúng là đúng.";

const PROGRAMME_KIND = { exchange: "chương trình trao đổi", degree: "chương trình học lấy bằng", research: "chương trình nghiên cứu" };
const strs = (v) => (Array.isArray(v) ? v : [v]).filter((x) => typeof x === "string" || typeof x === "number").map(String);
const kindText = (k) => (Object.hasOwn(PROGRAMME_KIND, k) ? PROGRAMME_KIND[k] : null);

/**
 * @param {{ premise?: { kind: string, programme?: string, verified?: unknown, asked?: unknown }[] } | undefined} scope
 * @returns {string[]}
 */
export function premiseLines(scope) {
  const out = [];
  for (const p of Array.isArray(scope?.premise) ? scope.premise : []) {
    if (!p || typeof p !== "object") continue;
    const name = typeof p.programme === "string" ? `«${p.programme}»` : "chương trình này";
    const verified = strs(p.verified);
    const asked = strs(p.asked);
    if (p.kind === "COUNTRY" && verified.length && asked.length) {
      out.push(`Theo danh mục đã xác minh, ${name} ở ${verified[0]}, không phải ${asked.join(", ")}. Bạn muốn tìm hiểu chương trình này, hay một chương trình tại ${asked.join(", ")}?`);
    } else if (p.kind === "PROGRAMME_TYPE" && kindText(verified[0]) && kindText(asked[0])) {
      out.push(`Theo danh mục đã xác minh, ${name} là ${kindText(verified[0])}, không phải ${kindText(asked[0])}. Bạn muốn hỏi tiếp về chương trình này, hay tìm một ${kindText(asked[0])}?`);
    } else if (p.kind === "CYCLE_NOT_IN_PROGRAMME") {
      out.push(`Kỳ tuyển đang chọn không thuộc ${name}.${verified.length ? ` Các kỳ của chương trình: ${verified.join(", ")}.` : ""} Hãy chọn lại kỳ tuyển.`);
    } else if (p.kind === "CYCLE_YEAR" && verified.length && asked.length) {
      out.push(`Lưu ý: nguồn của ${name} chỉ có kỳ ${verified.join(", ")}; câu hỏi nhắc năm ${asked.join(", ")}. Bằng chứng chỉ thuộc các kỳ có trong nguồn.`);
    } else if (p.kind === "AUDIENCE" && verified.length) {
      out.push(`Lưu ý: đối tượng đã xác minh của ${name}: ${verified[0]}.`);
    } else if (p.kind === "COUNTRY_NOT_IN_CATALOGUE" && asked.length) {
      out.push(`Lưu ý: danh mục hiện chưa có chương trình nào tại ${asked.join(", ")}.`);
    }
  }
  return out;
}
