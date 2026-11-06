export const GOOGLE_SCOPE: string;
export function maySignIn(
  account: { provider?: string } | null | undefined,
  profile: { sub?: unknown; email?: unknown; email_verified?: unknown } | null | undefined,
): boolean;
