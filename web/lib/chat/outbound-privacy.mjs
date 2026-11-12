// C2 outbound boundary: unapproved contacts must not enter the public provider answer or saved answer.
// Signed V2.1 corpus and source-approval policy remain unchanged.
const EMAIL = /\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b/gi;
const VN_PHONE = /(?<![\w])(?:\+84|0)[\s.\-]?(?:[35789](?:[\s.\-]?\d){8}|2(?:[\s.\-]?\d){8,10})(?![\w])/g;
const INTERNATIONAL_PHONE = /(?<![\w])\+(?:[1-9]\d{0,2})[\s.()\-]*(?:\d[\s.()\-]*){7,12}(?![\w])/g;
const CURRENCY = /^\s*(?:vnd|vnđ|đồng|đ)\b/i;

export function maskPublicProviderAnswer(value) {
  if (typeof value !== "string") throw new TypeError("provider answer must be text");
  return value.replace(EMAIL, "[EMAIL]")
    .replace(VN_PHONE, (match, offset, original) => CURRENCY.test(original.slice(offset + match.length)) ? match : "[PHONE]")
    .replace(INTERNATIONAL_PHONE, "[PHONE]");
}
