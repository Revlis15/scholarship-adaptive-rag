export const PROVIDER_HOSTS: readonly string[];
export class EgressError extends Error {
  constructor(code: "DESTINATION_NOT_ALLOWED" | "RESPONSE_TOO_LARGE");
  code: "DESTINATION_NOT_ALLOWED" | "RESPONSE_TOO_LARGE";
}
export type EgressAllow = { hosts?: readonly string[]; origins?: readonly string[]; loopback?: boolean };
export function destinationAllowed(url: string, allow?: EgressAllow): boolean;
export function egressFetch(
  url: string,
  init: RequestInit,
  policy: { fetchImpl?: typeof fetch; maxBytes: number; allow: EgressAllow },
): Promise<{ status: number; ok: boolean; headers: Headers; text: string }>;
export function jsonOf(text: string): unknown;
