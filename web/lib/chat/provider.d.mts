import type { HistoryMessage } from "./policy.mjs";
type Env = Record<string, string | undefined>;
import type { ProviderMetrics } from "./provider-error.mjs";
export { PROVIDER_CODES, ProviderError } from "./provider-error.mjs";
export type { ProviderMetrics } from "./provider-error.mjs";
export type ChatProvider = {
  name: string;
  model: string;
  maxOutputTokens: number;
  /** Phase 8 RAG provider: its own reservation size (the API adds the evidence to the prompt). */
  reserveTokens?(input: { messages: HistoryMessage[] }): number;
  generate(input: { system: string; messages: HistoryMessage[]; signal?: AbortSignal; dispatch?: { id: string; tokens: number }; scope?: { programme_id: string; cycle_id: string | null } | null }): Promise<{ text: string; tokens: number | null; truncated: boolean; metrics: ProviderMetrics; rag?: import("../r3/ask-client.mjs").ApiAnswer }>;
};
export function modelAllowed(model: unknown, env: Env): boolean;
export function mapGeminiError(error: unknown): ProviderError;
export function readGeminiResponse(res: unknown): { text: string; tokens: number | null; truncated: boolean };
export function createGeminiProvider(env?: Env, deps?: { fetchImpl?: typeof fetch }): ChatProvider | null;
export function createOpenAIProvider(env?: Env, options?: { fetchImpl?: typeof fetch }): ChatProvider | null;
export function estimateOpenAICost(model: string, input: number | null, output: number | null): number | null;
export function getChatProvider(env?: Env): ChatProvider | null;
export function chatMode(env?: Env): "provider" | "r3";
