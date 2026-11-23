import type { Queryable } from "./ratelimit.mjs";
export function runReserved<T extends { tokens: number | null }>(
  db: Queryable,
  input: { id: string; reserved: number; inputEstimate: number; call: (signal: AbortSignal) => Promise<T>; clock?: () => number },
): Promise<{ kind: "ok"; result: T } | { kind: "not-dispatched"; reason: string } | { kind: "provider-error"; error: unknown; code: string }>;
