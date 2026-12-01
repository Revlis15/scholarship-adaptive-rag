// SEC9C-12: a request body is read up to a byte limit, never in full first. A declared
// Content-Length above the limit is refused before reading; a body without one (chunked) is
// read until the limit is passed, then the stream is cancelled.

/**
 * @param {{ headers: Headers, body: ReadableStream<Uint8Array> | null }} request
 * @param {number} maxBytes
 * @returns {Promise<{ text: string } | { tooLarge: true }>}
 */
export async function readBounded(request, maxBytes) {
  const declared = request.headers.get("content-length");
  if (declared !== null && (!/^\d+$/.test(declared) || Number(declared) > maxBytes)) return { tooLarge: true };
  if (!request.body) return { text: "" };
  const reader = request.body.getReader();
  const parts = [];
  let size = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > maxBytes) {
      await reader.cancel().catch(() => {});
      return { tooLarge: true };
    }
    parts.push(value);
  }
  return { text: Buffer.concat(parts).toString("utf8") };
}
