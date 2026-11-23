type Env = Record<string, string | undefined>;
type Options = { fetchImpl?: typeof fetch; now?: () => number };
export function idTokenFor(audience: string, options?: Options): Promise<string>;
export function backendIamHeaders(env?: Env, options?: Options): Promise<Record<string, string>>;
export function _clearIdTokenCache(): void;
