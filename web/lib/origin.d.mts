type OriginEnv = { NEXTAUTH_URL?: string; NODE_ENV?: string };
export function canonicalOrigin(env: OriginEnv): string | null;
export function checkSameOrigin(
  originHeader: string | null | undefined,
  env: OriginEnv,
): "OK" | "NOT_CONFIGURED" | "REJECTED";
