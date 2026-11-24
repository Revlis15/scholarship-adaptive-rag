# ScholarLens · Phase 7C: RAG đầu-cuối trên dữ liệu synthetic

24/11/2026 · Branch `deploy/gcp-dev-v1.2` · code `c5214be` (backend Postgres RAG `src/sarag/app/pg_rag.py`).

**Kết quả:** chuỗi RAW → parse → QA → chunk → embed → pgvector → retrieval → context → answer → citation chạy được trên GCP dev, đi từ web qua BFF tới FastAPI private.

Đây là kiểm thử tích hợp chức năng, không phải đánh giá chất lượng RAG: không đo Recall, Precision hay F2, không benchmark embedding. Embedder là profile hashing `smoke-hashing`. Câu trả lời được trích xuất từ chunk; không có LLM generation.

## Đường đi đã kiểm

```
Harness (Cloud Run Job, ID token) ─▶ web /api/ask  (BFF: session + SARAG_ALLOWED_EMAILS, body {query})
   ─▶ FastAPI /v1/ask (private: IAM X-Serverless-Authorization + BFF assertion, SARAG_TESTERS)
   ─▶ PgRag: BM25 (bộ nhớ) + pgvector dense ─▶ RRF ─▶ assemble_context ─▶ trích xuất có cổng IDF
   ─▶ ANSWER + citations (anchor: chunk_id, document_id, build_id, locator) | ABSTAIN NO_EVIDENCE
```

- **Contract:** `/api/ask` vẫn chỉ nhận `{query}`.
- **Đọc dữ liệu:** API dùng role chỉ-đọc `sl_synth_reader`. Role này chỉ có SELECT trên schema `rag`; đã có test xác nhận nó không ghi được.

## Ingestion (ELT) trên Cloud SQL

- **Nguồn RAW:** `gs://scholarlens-dev-799956999127-artifacts/raw/dev-synthetic-phase7/`, gồm 7 file HTML cùng manifest `raw/manifests/dev-synthetic-phase7.json`. Upload write-once (`--no-clobber`).
- **Job:** `scholarlens-synth-elt`, execution `scholarlens-synth-elt-46hpx`, run `8a8b7fa8…`, kết thúc **SUCCEEDED**.
  - fetch, parse, qa: 7/7;
  - chunk, embed, index: 5/5;
  - 2 tài liệu bị loại khỏi index: `SYN-DOC-MERIDIAN-DRAFT` (admission PENDING) và `SYN-DOC-LANTERN-OLD` (admission REJECTED).
- **Index:** `dev-synthetic-phase7`, pipeline `smoke-hashing`, config `d18bb8e4…98a1`.

## Truy vấn qua BFF (GCP, execution `scholarlens-synth-functional-jjwjn`)

| Kiểm tra | Câu hỏi | Kết quả | Trích dẫn | Thời gian (ms) |
|---|---|---|---|---|
| `ask_by_name` | Aurora Exchange Lab là chương trình gì? | ANSWER | `SYN-DOC-AURORA-CALL` | 1296 (lần đầu: retrieval 1132 ms, tải index) |
| `ask_deadline` | Hạn nộp hồ sơ Meridian là ngày nào? | ANSWER, có "20/01/2027" | `SYN-DOC-MERIDIAN-GUIDE` | 67 |
| `ask_multi_source` | Hạn nộp hồ sơ Aurora và hạn nộp hồ sơ Lantern là khi nào? | ANSWER | `SYN-DOC-AURORA-CALL`, `SYN-DOC-LANTERN-CALL` | 95 |
| `ask_pending_not_retrieved` | Trợ cấp đặc biệt Zephyr là bao nhiêu? | ABSTAIN `NO_EVIDENCE` | — | 57 |
| `ask_rejected_not_retrieved` | Chứng nhận Obsidian hạng 7 là gì? | ABSTAIN `NO_EVIDENCE` | — | 56 |
| `ask_no_evidence` | Học bổng chính phủ Atlantis toàn phần năm 2030? | ABSTAIN `NO_EVIDENCE` | — | 65 |
| `ask_invite_only` | — | Tài khoản không được mời và guest đều nhận 401 | — | — |

- **Diagnostics của mỗi câu:** 5 hit, chạy cả hai nhánh `bm25` và `dense`. Khi warm: retrieval 3,8–7,1 ms, context 13–16 ms, bước trích xuất dưới 1 ms.
- **Tính nhất quán:** lần chạy thứ hai (`…-6mtj7`) cho cùng kết quả.

## Giới hạn

- **Không có LLM generation.** Câu trả lời là đoạn trích có kiểm soát. Chat UI (`/api/chat`) và RAG (`/api/ask`) vẫn là hai đường đi riêng; việc thống nhất thuộc Phase 8–9.
- **Embedder là hashing** (smoke), không phải embedding ngữ nghĩa. Kết quả chỉ chứng minh hệ thống được nối đúng, không phản ánh chất lượng truy hồi.
- **Bộ dữ liệu nhỏ:** 5 tài liệu. BM25 được dựng trong bộ nhớ theo từng instance.
