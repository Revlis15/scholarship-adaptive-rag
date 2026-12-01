export type Provenance = { labels: readonly string[]; vendor: string | null; trial: boolean };
export const GEN_PROVENANCE: Readonly<Record<string, Readonly<Provenance>>>;
export function labelsFor(provider: string): string[] | null;
export function provenanceMatches(provider: string, labels: unknown): boolean;
export function provenanceOf(provider: string): Provenance;
