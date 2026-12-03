export const RAG_PROVIDER: "adaptive-rag";
export const HISTORY_MESSAGES: number;
export const HISTORY_MESSAGE_CHARS: number;
export const MAX_DEPENDENCIES: number;
export const PROVENANCE_BATCH: number;
export const REQUEST_BODY_BYTES: number;
export const MAX_PROVENANCE_BATCHES: number;
export const DOCUMENT_ID: RegExp;
export const INDEX_REF: RegExp;
export const WITHHELD_TEXT: string;
export type Provenance = { index: string; docs: string[] };
export type HistoryTurn = { role: "user" | "assistant"; content: string; sources?: string[]; index?: string };
type Stored = { role: string; content: string; provider?: string | null; metadata?: Record<string, unknown> };
export function dependenciesOf(rag: unknown): Provenance | null;
export function storedDependencies(metadata: unknown): Provenance | null;
export function historyTurn(m: Stored, providerName: string): HistoryTurn | null;
export function historyFor(messages: Stored[], providerName: string): HistoryTurn[];
export function fitRagHistory(
  history: { role: string; content: string; sources?: unknown; index?: unknown }[],
  query: string,
): HistoryTurn[];
export function withholdRevoked<M extends { role: string; provider?: string | null; metadata?: Record<string, unknown> }>(
  messages: M[],
  check: (index: string, documents: string[]) => Promise<Set<string> | null>,
): Promise<(M & { withheld?: true })[]>;
