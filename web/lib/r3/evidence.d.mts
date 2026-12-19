export function citationTitle(c: { source_label: string; anchor?: { source_variant_id?: string } }, byDoc?: Record<string, { title?: string } | undefined>): string;
export function readableExcerpt(text: unknown): string;
export function locationSummary(refs: unknown[]): string;
export function technicalLocators(refs: unknown[]): string[];
