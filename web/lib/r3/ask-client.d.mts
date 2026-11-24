// src/sarag/contracts/locators.py (TypedLocator)
export type Locator =
  | { kind: "pdf"; page: number; bbox: { x0: number; top: number; x1: number; bottom: number } }
  | { kind: "html"; element_path: string; capture_ref: string }
  | { kind: "xlsx"; sheet: string; row: number; col: number };
// src/sarag/domain/answer/models.py (CitationAnchor, CitationView) plus source_label from http.py
export type ApiCitation = {
  label: string;
  excerpt: string;
  source_label: string;
  span_refs: Locator[];
  anchor: {
    citation_id: string;
    request_trace_id: string;
    build_id: string;
    chunk_id: string;
    source_variant_id: string;
    locator: Locator;
    issued_at: string;
    scope_id: string | null;
  };
};
export type ApiAnswer = {
  labels: string[];
  action: "ANSWER" | "ABSTAIN" | "CLARIFY";
  answer: string | null;
  reason_code: string | null;
  citations: ApiCitation[];
  trace_id: string;
  build_id: string;
  diagnostics: Record<string, unknown>;
};
export function validApiAnswer(d: unknown, required?: string[]): d is ApiAnswer;
export type ApiFailure = {
  kind: "error";
  code: string;
  message: string;
  traceId: string | null;
  status: number;
  retryAfter: string | null;
};
export type AskOutcome = { kind: "answer"; answer: ApiAnswer } | ApiFailure;
export const INLINE_CITATION: RegExp;
export function classifyResponse(status: number, body: unknown, retryAfter?: string | null): AskOutcome;
export function askBackend(query: string, fetchImpl?: typeof fetch): Promise<AskOutcome>;
export function locatorText(loc: unknown): string;
export function locatorsText(locators: unknown[]): string;
