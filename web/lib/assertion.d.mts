export const ISSUER: string;
export const AUDIENCE: string;
export const LIFETIME_S: number;
export function signAssertion(subject: string, key: string, nowSeconds?: number, dispatch?: { rid: string; tok: number; gen?: string }): string;
export function isInvited(email: string | null | undefined, allowlist: string | undefined): boolean;
