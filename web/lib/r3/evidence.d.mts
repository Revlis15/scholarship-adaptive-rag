export function citationTitle(c: { source_label: string; source?: { host?: string | null } | null; anchor?: { source_variant_id?: string } }, titles?: Record<string, { title?: string } | undefined>): string;
export function readableExcerpt(text: unknown): string;
export function locationSummary(refs: unknown[]): string;
export function technicalLocators(refs: unknown[]): string[];
export function supportedFacts(citations: unknown): string[] | null;
export function citationNotes(answer: unknown, citations: unknown): string[];
export function supportLine(c: unknown): string | null;
