import type { HistoryMessage } from "./policy.mjs";
type Env = Record<string, string | undefined>;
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
export type ChatProvider = {
  name: string;
  model: string;
  maxOutputTokens: number;
  /** Phase 8 RAG provider: its own reservation size (the API adds the evidence to the prompt). */
  reserveTokens?(input: { messages: HistoryMessage[] }): number;
  generate(input: { system: string; messages: HistoryMessage[]; signal?: AbortSignal; dispatch?: { id: string; tokens: number } }): Promise<{ text: string; tokens: number | null; truncated: boolean; metrics: ProviderMetrics; rag?: import("../r3/ask-client.mjs").ApiAnswer }>;
};
export function modelAllowed(model: unknown, env: Env): boolean;
export function mapGeminiError(error: unknown): ProviderError;
export function readGeminiResponse(res: unknown): { text: string; tokens: number | null; truncated: boolean };
export function createGeminiProvider(env?: Env): ChatProvider | null;
export function createOpenAIProvider(env?: Env, options?: { fetchImpl?: typeof fetch }): ChatProvider | null;
export function estimateOpenAICost(model: string, input: number | null, output: number | null): number | null;
export function getChatProvider(env?: Env): ChatProvider | null;
export function chatMode(env?: Env): "provider" | "r3";
