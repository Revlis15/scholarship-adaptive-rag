// F2: the server-side provenance of RAG answers in the BFF. The API reports, with every answer,
// the index and EVERY document the model received (evidence and history dependencies), not the
// citations the model chose. The BFF stores that list with the answer and uses it:
//   * reuse: an earlier answer enters a new prompt only with its stored dependencies (the API
//     drops it if any is no longer admitted); an answer stored without them is left out;
//   * display: before a stored thread is returned, its RAG answers are re-checked with the API;
//     an answer with a revoked or unknown dependency, or none recorded, is WITHHELD: its text and
//     citations are replaced by a notice. The stored record itself is kept, never deleted.
// Proposed policy (pending owner acceptance): hide what is no longer allowed or not provably
// allowed; do not delete records. What the provider or the user already received cannot be
// recalled. Pure module except the injected `check`.

export const RAG_PROVIDER = "adaptive-rag";
export const MAX_DEPENDENCIES = 200;
const DOC_ID = /^[A-Za-z0-9:._-]{1,200}$/;
export const WITHHELD_TEXT =
  "Câu trả lời đã lưu này đang được ẩn vì một nguồn nó dùng đã bị thu hồi, hoặc không xác minh được nguồn. Bản ghi vẫn được giữ trong tài khoản.";

/** The documents an API answer depended on, or null when the answer carried no valid provenance. */
export function dependenciesOf(rag) {
  const docs = rag?.provenance?.documents;
  if (!Array.isArray(docs) || docs.length > MAX_DEPENDENCIES) return null;
  return docs.every((d) => typeof d === "string" && DOC_ID.test(d)) ? [...new Set(docs)].sort() : null;
}

/** The dependencies stored with a message, or null when none were recorded (or they are invalid). */
export function storedDependencies(metadata) {
  return dependenciesOf({ provenance: { documents: metadata?.deps } });
}

/**
 * One stored message as a prompt history turn: user turns as they are; an assistant RAG answer
 * with its stored dependencies, or null (left out) without them; an answer of another provider
 * used no index evidence (sources: []).
 * @param {{ role: string, content: string, provider?: string | null, metadata?: Record<string, unknown> }} m
 */
export function historyTurn(m) {
  if (m.role !== "assistant") return { role: m.role, content: m.content };
  if (m.provider !== RAG_PROVIDER) return { role: m.role, content: m.content, sources: [] };
  const deps = storedDependencies(m.metadata);
  return deps === null ? null : { role: m.role, content: m.content, sources: deps };
}

/**
 * Marks the stored RAG answers of a thread that may not be shown any more. `check(documents)`
 * returns the admitted subset (a Set) or null when it cannot answer; null withholds every RAG
 * answer (fail safe). Other messages are returned unchanged.
 * @template {{ role: string, provider?: string | null, metadata?: Record<string, unknown> }} M
 * @param {M[]} messages
 * @param {(documents: string[]) => Promise<Set<string> | null>} check
 * @returns {Promise<(M & { withheld?: true })[]>}
 */
export async function withholdRevoked(messages, check) {
  const rag = messages.filter((m) => m.role === "assistant" && m.provider === RAG_PROVIDER);
  if (!rag.length) return messages;
  const all = [...new Set(rag.flatMap((m) => storedDependencies(m.metadata) ?? []))].sort();
  let admitted = null;
  try {
    admitted = all.length ? await check(all) : new Set();
  } catch {
    admitted = null;
  }
  return messages.map((m) => {
    if (m.role !== "assistant" || m.provider !== RAG_PROVIDER) return m;
    const deps = storedDependencies(m.metadata);
    const ok = deps !== null && admitted !== null && deps.every((d) => admitted.has(d));
    return ok ? m : { ...m, withheld: true };
  });
}
