import type { HistoryMessage } from "./policy.mjs";
type Env = Record<string, string | undefined>;
export const PROVIDER_CODES: readonly string[];
export class ProviderError extends Error {
  constructor(code: string, retryAfter?: number | null);
  code: string;
  retryAfter: number | null;
}
export type ChatProvider = {
  name: string;
  model: string;
  maxOutputTokens: number;
  generate(input: { system: string; messages: HistoryMessage[]; signal?: AbortSignal }): Promise<{ text: string; tokens: number | null; truncated: boolean }>;
};
export function modelAllowed(model: unknown, env: Env): boolean;
export function mapGeminiError(error: unknown): ProviderError;
export function readGeminiResponse(res: unknown): { text: string; tokens: number | null; truncated: boolean };
export function createGeminiProvider(env?: Env): ChatProvider | null;
export function getChatProvider(env?: Env): ChatProvider | null;
export function chatMode(env?: Env): "provider" | "r3";
