// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type Queryable = { query(text: string, params?: unknown[]): Promise<{ rows: any[] }> };
export type Limits = Readonly<{
  guest: Readonly<{ perMinute: number; perDay: number }>;
  user: Readonly<{ perMinute: number; perDay: number }>;
  guestGlobalPerDay: number;
  tokenBudgetPerDay: number;
  globalInflight: number;
  reservationSeconds: number;
  leaseSeconds: number;
}>;
export const PROVIDER_DEADLINE_MS: number;
export const MAX_GLOBAL_SLOTS: number;
export function limitsFromEnv(env?: Record<string, string | undefined>): Limits;
export function subjectKey(input: { userId: string | null; ip: string | null; secret: string }): string;
export function dayOf(now?: number): string;
export function serverNow(env?: Record<string, string | undefined>): number;
export function admit(db: Queryable, input: { subject: string; guest: boolean; limits: Limits; now?: number }): Promise<{ ok: true } | { ok: false; code: string; retryAfter: number }>;
export function estimateTokens(input: { system: string; messages: { role: string; content: string }[]; maxOutputTokens: number }): number;
export function expireReservations(db: Queryable): Promise<void>;
export function reserveBudget(db: Queryable, input: { id: string; subject: string; tokens: number; limits: Limits; now?: number }): Promise<{ ok: true; id: string; tokens: number } | { ok: false; code: "BUDGET_EXHAUSTED" | "CAPACITY"; retryAfter: number }>;
export const DISPATCH_LEASE_MS: number;
export const DISPATCH_SAFETY_MS: number;
export function authorizeDispatch(db: Queryable, input: { id: string; clock?: () => number }): Promise<{ ok: true; callDeadline: number } | { ok: false; reason: "NOT_DISPATCHABLE" | "AUTHORIZATION_TOO_SLOW"; dispatched: boolean }>;
export function chargeFor(input: { reserved: number; inputEstimate: number; outcome: string; usedTokens: number | null }): number;
export function settleBudget(db: Queryable, input: { id: string; charged: number; outcome: string }): Promise<boolean>;
export function acquireLease(db: Queryable, subject: string, leaseId: string, seconds: number): Promise<string | null>;
export function releaseLease(db: Queryable, subject: string, leaseId: string): Promise<void>;
