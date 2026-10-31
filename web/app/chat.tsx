"use client";

import { useState, type FormEvent } from "react";

type Locator = { kind: string; [key: string]: unknown };
type Citation = {
  label: string;
  excerpt: string;
  source_label: string;
  span_refs: Locator[];
  anchor: { citation_id: string; chunk_id: string; build_id: string };
};
type Answer = {
  labels: string[];
  action: "ANSWER" | "ABSTAIN" | "CLARIFY";
  answer: string | null;
  reason_code: string | null;
  citations: Citation[];
  trace_id: string;
  build_id: string;
  diagnostics: Record<string, unknown>;
};
type ApiError = { error: { code: string; message: string; trace_id?: string } };

const REASONS: Record<string, string> = {
  NO_EVIDENCE: "Không tìm thấy tài liệu liên quan trong dữ liệu thử nghiệm.",
  INSUFFICIENT_CONTEXT_BUDGET: "Bằng chứng vượt quá giới hạn ngữ cảnh.",
  MODEL_REPORTED_INSUFFICIENT: "Bằng chứng tìm được không đủ để trả lời câu hỏi này.",
  INVALID_CITATION: "Câu trả lời bị từ chối vì trích dẫn nguồn không hợp lệ.",
  UNCITED_ANSWER: "Câu trả lời bị từ chối vì không có trích dẫn nguồn.",
};

function locatorText(loc: Locator): string {
  if (loc.kind === "pdf") return `PDF trang ${String(loc.page)}`;
  if (loc.kind === "html") return `HTML ${String(loc.element_path)}`;
  return loc.kind;
}

function renderAnswer(text: string, labels: Set<string>) {
  return text.split(/(\[E\d+\])/g).map((part, i) => {
    const m = /^\[(E\d+)\]$/.exec(part);
    return m && labels.has(m[1]) ? (
      <a key={i} className="cite" href={`#cite-${m[1]}`}>
        {m[1]}
      </a>
    ) : (
      <span key={i}>{part}</span>
    );
  });
}

export default function Chat({ showDiagnostics }: { showDiagnostics: boolean }) {
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<Answer | null>(null);
  const [error, setError] = useState<ApiError["error"] | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!query.trim() || loading) return;
    setLoading(true);
    setError(null);
    setResult(null);
    try {
      const response = await fetch("/api/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query }),
      });
      const data = (await response.json()) as Answer | ApiError;
      if ("error" in data) setError(data.error);
      else setResult(data);
    } catch {
      setError({ code: "NETWORK", message: "Không kết nối được tới máy chủ." });
    } finally {
      setLoading(false);
    }
  }

  const cited = new Set(result?.citations.map((c) => c.label) ?? []);
  return (
    <section>
      <form onSubmit={submit} className="card">
        <label htmlFor="q">Câu hỏi</label>
        <textarea
          id="q"
          value={query}
          maxLength={1000}
          rows={3}
          placeholder="Ví dụ: Hồ sơ cần nộp gồm những gì?"
          onChange={(e) => setQuery(e.target.value)}
        />
        <button type="submit" disabled={loading || !query.trim()}>
          {loading ? "Đang tìm…" : "Hỏi"}
        </button>
      </form>

      {loading && <p className="muted" aria-live="polite">Đang truy xuất và tạo câu trả lời…</p>}

      {error && (
        <div className="card error" role="alert">
          {error.code === "BACKEND_WAKING"
            ? "Máy chủ đang khởi động (gói miễn phí). Vui lòng thử lại sau khoảng 1 phút."
            : `Lỗi ${error.code}: ${error.message}`}
          {error.trace_id && <div className="muted">trace {error.trace_id}</div>}
        </div>
      )}

      {result && (
        <div className="card">
          <div className="tags">
            {result.labels.map((l) => (
              <span key={l} className="tag">
                {l}
              </span>
            ))}
          </div>
          {result.action === "ANSWER" && result.answer ? (
            <p className="answer">{renderAnswer(result.answer, cited)}</p>
          ) : (
            <p className="abstain">
              {REASONS[result.reason_code ?? ""] ?? "Hệ thống không đưa ra câu trả lời."}
            </p>
          )}
          {result.citations.length > 0 && (
            <ol className="citations">
              {result.citations.map((c) => (
                <li key={c.anchor.citation_id} id={`cite-${c.label}`}>
                  <strong>{c.label}</strong> · {c.source_label} ·{" "}
                  {c.span_refs.map(locatorText).join(", ")}
                  <blockquote>{c.excerpt}</blockquote>
                </li>
              ))}
            </ol>
          )}
          {showDiagnostics && (
            <details>
              <summary>Chẩn đoán kỹ thuật (dev)</summary>
              <pre>
                {JSON.stringify(
                  { trace_id: result.trace_id, build_id: result.build_id, ...result.diagnostics },
                  null,
                  2,
                )}
              </pre>
            </details>
          )}
        </div>
      )}
    </section>
  );
}
