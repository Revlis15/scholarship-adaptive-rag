import type { ApiFailure } from "../r3/ask-client.mjs";
export type GenAnswer = { provider: string; model: string | null; labels: string[]; answer: string; truncated: boolean; threadId: string | null; saved: boolean };
export type ChatOutcome = { kind: "answer"; answer: GenAnswer } | ApiFailure;
export const HISTORY: Readonly<{ messages: number; messageChars: number; totalChars: number }>;
export function validGenAnswer(d: unknown): d is GenAnswer;
export function classifyChatResponse(status: number, body: unknown, retryAfter?: string | null): ChatOutcome;
export function guestHistory(pairs: { q: string; a: string }[]): { role: "user" | "assistant"; content: string }[];
export function sendChat(payload: { message: string; threadId: string | null; programmeId: string | null; cycleId: string | null; history?: { role: "user" | "assistant"; content: string }[] }, fetchImpl?: typeof fetch): Promise<ChatOutcome>;
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export function account(url: string, method?: string, body?: unknown, fetchImpl?: typeof fetch): Promise<{ ok: true; data: any } | { ok: false; code: string }>;
