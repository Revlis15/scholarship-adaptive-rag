export const GUEST_REF_TTL_S: number;
export const GUEST_REF_MAX_CHARS: number;
export const GUEST_REF: RegExp;
export function signGuestRef(input: { secret: string; index: string; docs: string[]; content: string; now?: number }): string | null;
export function verifyGuestRef(input: { secret: string; ref: unknown; content: string; now?: number }): { index: string; docs: string[] } | null;