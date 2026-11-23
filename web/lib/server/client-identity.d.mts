type Env = Record<string, string | undefined>;
export function onNetlifyRuntime(env?: Env): boolean;
export function identityMode(env?: Env): { kind: "netlify" } | { kind: "xff-hops"; hops: number } | { kind: "none" };
export function clientIdentity(headers: Headers, env?: Env): { ip: string | null; source: "netlify" | "xff-hops" | "none" };
