export type HistoryMessage = { role: "user" | "assistant"; content: string; sources?: string[]; index?: string; ref?: string };
export const CHAT_LIMITS: Readonly<{ bodyBytes: number; questionChars: number; historyMessages: number; historyMessageChars: number; historyTotalChars: number }>;
export type ChatRequest = { message: string; threadId: string | null; programmeId: string | null; cycleId: string | null; history: HistoryMessage[] };
export function parseChatRequest(body: unknown): { ok: true; value: ChatRequest } | { ok: false; code: string; message: string };
export function trimHistory(messages: HistoryMessage[]): HistoryMessage[];
export const SYSTEM_INSTRUCTION: string;
export function programmeContext(
  snapshot: { programmes: { id: string; name: string; country: string; level: string; type: string }[]; cycles: { id: string; pid: string; label: string; kind: string }[]; coverage: Record<string, Record<string, { st: string }>> },
  programmeId: string | null,
  cycleId: string | null,
): string | null;
export function systemFor(context: string | null): string;
export const GEMINI_LABELS: readonly string[];
