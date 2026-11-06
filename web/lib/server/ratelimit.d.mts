// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type Queryable = { query(text: string, params?: unknown[]): Promise<{ rows: any[] }> };
export type Limits = Readonly<{
  guest: Readonly<{ perMinute: number; perDay: number }>;
  user: Readonly<{ perMinute: number; perDay: number }>;
  guestGlobalPerDay: number;
  tokenBudgetPerDay: number;
  leaseSeconds: number;
}>;
export function limitsFromEnv(env?: Record<string, string | undefined>): Limits;
export function clientIp(headers: Headers): string;
export function subjectKey(input: { userId: string | null; ip: string; secret: string }): string;
export function admit(db: Queryable, input: { subject: string; guest: boolean; limits: Limits; now?: number }): Promise<{ ok: true } | { ok: false; code: string; retryAfter: number }>;
export function recordTokens(db: Queryable, tokens: number, now?: number): Promise<void>;
export function acquireLease(db: Queryable, subject: string, leaseId: string, seconds: number): Promise<string | null>;
export function releaseLease(db: Queryable, subject: string, leaseId: string): Promise<void>;
