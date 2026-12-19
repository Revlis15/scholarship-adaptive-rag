// OPT-02: the provider error type and codes, in a leaf module. The provider registry (provider.mjs)
// and every provider (rag-provider.mjs, synthetic-double.mjs) import it from here, so the registry
// no longer imports a module that imports the registry back.

export const PROVIDER_CODES = Object.freeze([
  "PROVIDER_NOT_CONFIGURED", "PROVIDER_AUTH", "PROVIDER_RATE_LIMITED", "PROVIDER_TIMEOUT",
  "PROVIDER_ERROR", "PROVIDER_BAD_RESPONSE", "PROVIDER_BLOCKED", "PROVIDER_INPUT_LIMIT",
  "PROVIDER_QUOTA_EXHAUSTED", "PROVIDER_WARMING",
]);

export class ProviderError extends Error {
  /** @param {string} code one of PROVIDER_CODES @param {number | null} [retryAfter] */
  constructor(code, retryAfter = null) {
    super(code);
    this.name = "ProviderError";
    this.code = code;
    this.retryAfter = retryAfter;
  }
}
