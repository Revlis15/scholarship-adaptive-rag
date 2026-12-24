import type { ApiAnswer, ApiFailure } from "../r3/ask-client.mjs";
export type GenAnswer = { provider: string; model: string | null; labels: string[]; answer: string; truncated: boolean; threadId: string | null; saved: boolean; sources?: { label: string; source: string }[] };
/** Phase 8: an answer of the unified RAG path, rendered like an /api/ask answer. */
export type RagChatAnswer = ApiAnswer & { threadId: string | null; saved: boolean };
export type ChatOutcome = { kind: "answer"; answer: GenAnswer | RagChatAnswer } | ApiFailure;
export function validRagChat(d: unknown): boolean;
export const HISTORY: Readonly<{ messages: number; messageChars: number; totalChars: number }>;
export function validGenAnswer(d: unknown): d is GenAnswer;
export function classifyChatResponse(status: number, body: unknown, retryAfter?: string | null): ChatOutcome;
export function guestHistory(pairs: { q: string; a: string; ref?: string }[]): { role: "user" | "assistant"; content: string; ref?: string }[];
export function sendChat(payload: { message: string; threadId: string | null; programmeId: string | null; cycleId: string | null; history?: { role: "user" | "assistant"; content: string; ref?: string }[] }, notice?: string | null, fetchImpl?: typeof fetch): Promise<ChatOutcome>;
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function account(url: string, method?: string, body?: unknown, fetchImpl?: typeof fetch, signal?: AbortSignal): Promise<{ ok: true; data: any } | { ok: false; code: string }>;
