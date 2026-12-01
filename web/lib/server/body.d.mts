export function readBounded(
  request: { headers: Headers; body: ReadableStream<Uint8Array> | null },
  maxBytes: number,
): Promise<{ text: string } | { tooLarge: true }>;
