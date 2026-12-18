import type { ChatProvider } from "./provider.mjs";
import type { ProviderError } from "./provider-error.mjs";
type Env = Record<string, string | undefined>;
export const ABSTAIN_TEXT: string;
export const GENERATION_MODES: readonly string[];
export function mapAnswerFailure(status: number, code: string | undefined): ProviderError;
export function createProvenanceCheck(env?: Env, deps?: { fetchImpl?: typeof fetch; iamHeaders?: () => Promise<Record<string, string>> }): ((index: string, documents: string[]) => Promise<Set<string> | null>) | null;
export function createRagProvider(env?: Env, deps?: { fetchImpl?: typeof fetch; iamHeaders?: () => Promise<Record<string, string>> }): ChatProvider | null;
export function publicAnswer<T extends Record<string, unknown>>(rag: T, showDiagnostics: boolean): Omit<T, "provenance" | "diagnostics"> & { diagnostics: Record<string, unknown> };
