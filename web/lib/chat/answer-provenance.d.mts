export const RAG_PROVIDER: "adaptive-rag";
export const MAX_DEPENDENCIES: number;
export const WITHHELD_TEXT: string;
export function dependenciesOf(rag: unknown): string[] | null;
export function storedDependencies(metadata: unknown): string[] | null;
export function historyTurn(m: { role: string; content: string; provider?: string | null; metadata?: Record<string, unknown> }):
  | { role: "user" | "assistant"; content: string; sources?: string[] }
  | null;
export function withholdRevoked<M extends { role: string; provider?: string | null; metadata?: Record<string, unknown> }>(
  messages: M[],
  check: (documents: string[]) => Promise<Set<string> | null>,
): Promise<(M & { withheld?: true })[]>;
