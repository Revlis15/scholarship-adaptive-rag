// C7: which service produced a direct chat answer, and the labels that answer must carry. The
// server sets `provider` and `labels` from its configured provider (app/api/chat/route.ts); the
// browser accepts a live answer only when both match this table, and a stored answer is shown
// with the provenance of its stored provider. An unknown or mismatched provider is never shown
// as Google Gemini (or any other vendor): live, it is a BAD_RESPONSE; reopened, it is "unknown".
// Browser-safe: no Node imports.

const NOT_VERIFIED = "NOT_VERIFIED_AGAINST_HUST_SOURCES";

/** @type {Readonly<Record<string, Readonly<{ labels: readonly string[], vendor: string | null, trial: boolean }>>>} */
export const GEN_PROVENANCE = Object.freeze({
  gemini: Object.freeze({ labels: Object.freeze(["GEMINI_EXPERIMENTAL", NOT_VERIFIED]), vendor: "Google Gemini", trial: false }),
  openai: Object.freeze({ labels: Object.freeze(["OPENAI_EXPERIMENTAL", NOT_VERIFIED]), vendor: "OpenAI", trial: false }),
  "synthetic-double": Object.freeze({ labels: Object.freeze(["SYNTHETIC_ONLY", "TEST_DOUBLE", NOT_VERIFIED]), vendor: null, trial: true }),
});

/** The labels a provider's answer carries, or null for a provider that is not a direct one. */
export function labelsFor(provider) {
  return Object.hasOwn(GEN_PROVENANCE, provider) ? [...GEN_PROVENANCE[provider].labels] : null;
}

/** True when `labels` are exactly the provider's labels (no more, no fewer). */
export function provenanceMatches(provider, labels) {
  const expected = labelsFor(provider);
  return expected !== null && Array.isArray(labels) && labels.length === expected.length &&
    expected.every((l) => labels.includes(l));
}

/** What the UI may say about a provider: its entry, or the neutral "unknown" provenance. */
export function provenanceOf(provider) {
  return Object.hasOwn(GEN_PROVENANCE, provider) ? GEN_PROVENANCE[provider] : { labels: [], vendor: null, trial: false };
}
