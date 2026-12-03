// F2: the server-side provenance of RAG answers in the BFF. The API reports, with every answer,
// the index reference (`<index_id>@<identity>`) and EVERY document the model received (evidence
// and inherited history dependencies), not the citations the model chose. The BFF stores that
// complete set with the answer and uses it:
//   * reuse: an earlier answer enters a new RAG prompt only with its stored set, bound to the index
//     it was recorded under (the API drops it if the index differs or any document is no longer
//     admitted); an answer stored without one is left out, with the question it answered; a RAG
//     answer never enters a direct-provider prompt (that path cannot check it);
//   * display: before a stored thread is returned, its RAG answers are re-checked with the API in
//     batches; an answer with a revoked or unknown dependency, another index, none recorded, or a
//     batch the API could not answer, is WITHHELD: its text and citations are replaced by a
//     notice. The stored record itself is kept, never deleted.
// Proposed policy (pending owner acceptance): hide what is no longer allowed or not provably
// allowed; do not delete records. What the provider or the user already received cannot be
// recalled. Pure module except the injected `check`.
//
// The limits are the API's (src/sarag/app/history_contract.py; a test compares both files). Each
// is separate: messages per request, dependencies per answer, IDs per provenance request, body
// bytes. A turn that does not fit is left out whole; a dependency set is never cut.

export const RAG_PROVIDER = "adaptive-rag";
export const HISTORY_MESSAGES = 6;
export const HISTORY_MESSAGE_CHARS = 1500;
export const MAX_DEPENDENCIES = 64;
export const PROVENANCE_BATCH = 128;
export const REQUEST_BODY_BYTES = 32_768;
/** At most this many provenance requests for one thread; dependencies beyond are unknown. */
export const MAX_PROVENANCE_BATCHES = 8;
export const DOCUMENT_ID = /^[A-Za-z0-9:._-]{1,200}$/;
export const INDEX_REF = /^[A-Za-z0-9._-]{1,80}@[0-9a-f]{64}$/;
export const WITHHELD_TEXT =
  "Câu trả lời đã lưu này đang được ẩn vì một nguồn nó dùng đã bị thu hồi, hoặc không xác minh được nguồn. Bản ghi vẫn được giữ trong tài khoản.";

const validDocs = (docs) =>
  Array.isArray(docs) && docs.length <= MAX_DEPENDENCIES && docs.every((d) => typeof d === "string" && DOCUMENT_ID.test(d));

/** The provenance of an API answer, `{ index, docs }`, or null when it carried no valid one. */
export function dependenciesOf(rag) {
  const p = rag?.provenance;
  if (typeof p?.index_ref !== "string" || !INDEX_REF.test(p.index_ref) || !validDocs(p.documents)) return null;
  return { index: p.index_ref, docs: [...new Set(p.documents)].sort() };
}

/** The provenance stored with a message, or null (none recorded, invalid, or the pre-binding list). */
export function storedDependencies(metadata) {
  const d = metadata?.deps;
  return dependenciesOf({ provenance: { index_ref: d?.index, documents: d?.docs } });
}

/**
 * One stored message as a prompt history turn for `providerName`, or null (left out): user turns
 * as they are; an answer of a direct provider used no index evidence (sources: []); a RAG answer
 * only for the RAG provider and only with its stored provenance.
 * @param {{ role: string, content: string, provider?: string | null, metadata?: Record<string, unknown> }} m
 * @param {string} providerName
 */
export function historyTurn(m, providerName) {
  if (m.role !== "assistant") return { role: m.role, content: m.content };
  if (m.provider !== RAG_PROVIDER) return { role: m.role, content: m.content, sources: [] };
  if (providerName !== RAG_PROVIDER) return null;
  const deps = storedDependencies(m.metadata);
  return deps === null ? null : { role: m.role, content: m.content, sources: deps.docs, index: deps.index };
}

/**
 * The stored messages of a thread as history turns for `providerName`. A left-out answer takes
 * the question it answered with it (the conversation stays question/answer pairs).
 * @param {{ role: string, content: string, provider?: string | null, metadata?: Record<string, unknown> }[]} messages
 * @param {string} providerName
 */
export function historyFor(messages, providerName) {
  const out = [];
  for (const m of messages) {
    const turn = historyTurn(m, providerName);
    if (turn) out.push(turn);
    else if (out.at(-1)?.role === "user") out.pop();
  }
  return out;
}

/**
 * Is `t` an assistant turn the API can verify? A RAG answer: its complete dependency set with its
 * index reference, also when the set is empty (F2-C). A direct-provider answer: `sources: []`
 * and no index. Anything else (no sources, an empty set with a malformed index) is not.
 */
function verifiable(t) {
  if (!Array.isArray(t.sources) || !validDocs(t.sources)) return false;
  if (t.index === undefined) return t.sources.length === 0;
  return typeof t.index === "string" && INDEX_REF.test(t.index);
}

/**
 * The RAG request history: the newest turns that fit every limit of the contract. Walking from
 * the newest, an assistant turn that cannot be verified is left out with its question; the first
 * turn that would exceed the message count, the dependency limit or the body bytes ends the
 * history (it and everything older are left out). Never a part of a dependency set.
 * @param {{ role: string, content: string, sources?: unknown, index?: unknown }[]} history
 * @param {string} query
 * @returns {{ role: string, content: string, sources?: string[], index?: string }[]}
 */
export function fitRagHistory(history, query) {
  const kept = [];
  const deps = new Set();
  const bytes = (turns) => Buffer.byteLength(JSON.stringify({ query, history: turns }), "utf8");
  let skipQuestion = false;
  for (let i = history.length - 1; i >= 0; i--) {
    const m = history[i];
    const content = String(m.content ?? "").slice(0, HISTORY_MESSAGE_CHARS);
    if (!content.trim()) continue;
    if (m.role === "user") {
      if (skipQuestion) { skipQuestion = false; continue; }
      const turn = { role: "user", content };
      if (kept.length + 1 > HISTORY_MESSAGES || bytes([turn, ...kept]) > REQUEST_BODY_BYTES) break;
      kept.unshift(turn);
      continue;
    }
    if (m.role !== "assistant") continue;
    skipQuestion = false;
    if (!verifiable(m)) { skipQuestion = true; continue; }
    const turn = { role: "assistant", content, sources: [...m.sources], ...(m.index !== undefined ? { index: m.index } : {}) };
    const union = new Set([...deps, ...m.sources]);
    if (union.size > MAX_DEPENDENCIES || kept.length + 1 > HISTORY_MESSAGES || bytes([turn, ...kept]) > REQUEST_BODY_BYTES) break;
    for (const d of m.sources) deps.add(d);
    kept.unshift(turn);
  }
  // A conversation sent to the model starts with the user.
  while (kept.length && kept[0].role !== "user") kept.shift();
  return kept;
}

/**
 * Marks the stored RAG answers of a thread that may not be shown any more. `check(index, docs)`
 * returns the admitted subset (a Set) or null when it cannot answer for that batch. Dependencies
 * are checked per index reference in batches of PROVENANCE_BATCH; an answer is shown only when
 * every one of its dependencies was confirmed for its own index. Other messages are unchanged.
 * @template {{ role: string, provider?: string | null, metadata?: Record<string, unknown> }} M
 * @param {M[]} messages
 * @param {(index: string, documents: string[]) => Promise<Set<string> | null>} check
 * @returns {Promise<(M & { withheld?: true })[]>}
 */
export async function withholdRevoked(messages, check) {
  const isRag = (m) => m.role === "assistant" && m.provider === RAG_PROVIDER;
  if (!messages.some(isRag)) return messages;
  const wanted = new Map(); // index -> Set of documents
  for (const m of messages.filter(isRag)) {
    const deps = storedDependencies(m.metadata);
    if (!deps) continue;
    const set = wanted.get(deps.index) ?? new Set();
    for (const d of deps.docs) set.add(d);
    wanted.set(deps.index, set);
  }
  const admitted = new Map(); // index -> Set of confirmed documents
  const current = new Set(); // indexes the API confirmed it serves now (any batch answered)
  let batches = 0;
  for (const [index, docs] of [...wanted].sort(([a], [b]) => (a < b ? -1 : 1))) {
    const confirmed = new Set();
    const all = [...docs].sort();
    // F2-C: an index whose answers depended on nothing is still asked once (an empty batch), so
    // its identity is checked like any other: another index or no answer confirms nothing.
    const parts = all.length ? [] : [[]];
    for (let i = 0; i < all.length; i += PROVENANCE_BATCH) parts.push(all.slice(i, i + PROVENANCE_BATCH));
    for (const batch of parts) {
      if (batches >= MAX_PROVENANCE_BATCHES) break;
      batches++;
      let got = null;
      try {
        got = await check(index, batch);
      } catch {
        got = null;
      }
      // A batch that failed confirms nothing; the API's answer is trusted only inside the batch.
      if (!got) continue;
      current.add(index);
      for (const d of batch) if (got.has(d)) confirmed.add(d);
    }
    admitted.set(index, confirmed);
  }
  return messages.map((m) => {
    if (!isRag(m)) return m;
    const deps = storedDependencies(m.metadata);
    const confirmed = deps && current.has(deps.index) ? admitted.get(deps.index) : null;
    const ok = Boolean(deps && confirmed && deps.docs.every((d) => confirmed.has(d)));
    return ok ? m : { ...m, withheld: true };
  });
}
