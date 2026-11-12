// C2 legacy R3 BFF response privacy boundary.
// Do not rewrite citation excerpts, anchors, locators, evidence IDs or diagnostics:
// alteration could invalidate the original evidence. Refuse unsafe payloads instead.
import { maskPublicProviderAnswer } from "../chat/outbound-privacy.mjs";

const isRecord = (value) => typeof value === "object" && value !== null && !Array.isArray(value);

/** Return false on any recognized contact anywhere in a JSON response, including metadata. */
export function legacyAskPayloadIsSafe(value) {
  if (typeof value === "string") return maskPublicProviderAnswer(value) === value;
  if (value === null || typeof value === "number" || typeof value === "boolean") return true;
  if (Array.isArray(value)) return value.every(legacyAskPayloadIsSafe);
  if (!isRecord(value)) return false;
  return Object.entries(value).every(
    ([key, entry]) => legacyAskPayloadIsSafe(key) && legacyAskPayloadIsSafe(entry),
  );
}

/** Strict outer contract; full citation schema remains validated by existing client. */
export function legacyAskAnswerIsSafe(value) {
  if (!isRecord(value) || !["ANSWER", "ABSTAIN", "CLARIFY"].includes(value.action)) return false;
  if (value.answer !== null && typeof value.answer !== "string") return false;
  if (!Array.isArray(value.citations) || !Array.isArray(value.labels)) return false;
  if (!isRecord(value.diagnostics)) return false;
  return legacyAskPayloadIsSafe(value);
}

/** Preserve a non-sensitive error code only; never pass upstream error messages through. */
export function safeBackendErrorCode(value) {
  const code = value?.error?.code;
  return typeof code === "string" && /^[A-Z][A-Z0-9_]{0,63}$/.test(code)
    ? code : "UPSTREAM_ERROR";
}
