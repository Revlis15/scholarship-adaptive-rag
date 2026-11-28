import type { ChatProvider, ProviderError } from "./provider.mjs";
type Env = Record<string, string | undefined>;
export const ABSTAIN_TEXT: string;
export const GENERATION_MODES: readonly string[];
export function mapAnswerFailure(status: number, code: string | undefined): ProviderError;
export function createRagProvider(env?: Env, deps?: { fetchImpl?: typeof fetch; iamHeaders?: () => Promise<Record<string, string>> }): ChatProvider | null;
