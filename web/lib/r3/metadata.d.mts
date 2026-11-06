export type UrlPolicy = {
  mustWithhold: string[];
  entries: Record<string, { decision: string; sha256?: string; host?: string; reason?: string; audit?: { status: string; date: string; reason?: string; reasonCode?: string } }>;
};
export function linkAuditOf(entry: UrlPolicy["entries"][string] | undefined): { status: string; date: string; reasonCode: string | null } | null;
type Sha256 = (text: string) => string;
export function validateSnapshot(input: { data: unknown; overlay: unknown; schema: unknown; policy: UrlPolicy; sha256: Sha256 }): string[];
export function checkUrlPolicy(docs: { id: string; url: string | null }[], policy: UrlPolicy, sha256: Sha256): string[];
export function projectSnapshot(input: {
  data: unknown;
  overlay: unknown;
  schema: unknown;
  audience: "learner" | "admin";
  mapUrl?: (url: string) => string | null;
}): unknown;
export function exportSnapshot(input: { source: unknown; overlay: unknown; schema: unknown; policy: UrlPolicy; sha256: Sha256 }): {
  data: unknown;
  delta: { urlsWithheld: { pointer: string; id: string }[]; fieldsDropped: { field: string; records: number }[] };
};
export function publicProjection<T extends { docs: { url: string | null; adm: string; linkAudit?: { status: string } | null }[]; admin?: unknown }>(snapshot: T): T;
