export const PROVIDER_CODES: readonly string[];
export type ProviderMetrics = {
  provider: string; model: string; actualModel: string | null; status: number | null; requestId: string | null; latencyMs: number;
  inputTokens: number | null; outputTokens: number | null; reasoningTokens: number | null;
  totalTokens: number | null; estimatedUsd: number | null;
};
export class ProviderError extends Error {
  constructor(code: string, retryAfter?: number | null);
  code: string;
  retryAfter: number | null;
  metrics?: ProviderMetrics;
}
