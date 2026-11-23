# ScholarLens — Kiến trúc GCP v1 (modular monolith)

Ngày: 23/11/2026. Người lập: Claude Code. Trạng thái: **thiết kế + code đã chuẩn bị và kiểm thử local; chưa tạo tài nguyên cloud nào.**

## 1. Nguyên tắc

- **Modular monolith, hai codebase sẵn có:**
  - Next.js giữ UI, BFF, auth, chat GeminiDirect và rate limit;
  - một Python package `sarag` phục vụ cả API lẫn batch job.
- **Không thêm** Kubernetes, Airflow, Kafka, Redis, API Gateway, vector DB riêng hay MLflow server.
  - Tách embedding, retrieval, reranking thành module trong package, không thành service.
- **PostgreSQL là kho trạng thái duy nhất:**
  - tài khoản, lịch sử, rate limit nguyên tử (SEC-02);
  - và tầng RAG (schema `rag`, pgvector).
- **Dữ liệu tuân theo cổng:**
  - publication gate (SEC-01) giữ nguyên;
  - chỉ tài liệu ADMITTED mới vào index; DB tự từ chối phần còn lại.

## 2. Sơ đồ

```mermaid
flowchart LR
  U[Browser: Guest / Google User / Admin] -->|HTTPS| W
  subgraph CR[Cloud Run — asia-southeast1]
    W[Service scholarlens-web<br/>Next.js 16.4.6, port 8080<br/>/api/health]
    A[Service scholarlens-api<br/>FastAPI sarag-api<br/>/health /ready — private, IAM invoker]
    J[Job scholarlens-elt<br/>sarag-job elt / migrate]
    M[Job scholarlens-web-migrate<br/>node scripts/migrate.mjs]
  end
  W -->|ID token: X-Serverless-Authorization<br/>+ BFF assertion: Authorization| A
  W -->|Gemini Developer API, server-side| G[Gemini API]
  W --> SQL
  A -. tương lai: retrieval .-> SQL
  J --> SQL[(Cloud SQL PostgreSQL 17<br/>public: web app<br/>rag: documents, chunks, pgvector)]
  M --> SQL
  J -->|đọc| RAW[(GCS raw bucket<br/>scholarlens-dev-…-raw — đã có)]
  J -->|ghi một lần| ART[(GCS artifacts bucket<br/>parsed/ curated/ experiments/)]
  SM[Secret Manager] --> W & A & J & M
  W & A & J --> LOG[Cloud Logging]
  OAuth[Google OAuth client<br/>ScholarLens Web] --> W
```

## 3. Thành phần

| Thành phần | Hiện thực | Trách nhiệm | Trạng thái |
|---|---|---|---|
| Cloud Run `scholarlens-web` | `web/Dockerfile` (Node 22, `next start -H 0.0.0.0 -p $PORT`, user `node`) | UI Khám phá/Chat, BFF `/api/ask` chỉ nhận `{query}`, `/api/chat` GeminiDirect, Google login tùy chọn, account/threads/saved, rate limit SEC-02, `/api/health` | Image build và smoke đạt local |
| Cloud Run `scholarlens-api` | `Dockerfile` gốc (Python 3.12, uv, `sarag-api`) | FastAPI R3 synthetic baseline (`/api/v1/ask` sau BFF assertion); `/health`, `/ready` | Image build và smoke đạt local |
| Cloud Run Job `scholarlens-elt` | Cùng image API, lệnh `sarag-job elt …` | RAW → parsed → QA → chunks → embeddings → index | Smoke trong container đạt (synthetic) |
| Cloud Run Job `scholarlens-rag-migrate` | Cùng image API, `sarag-job migrate` | Áp `src/sarag/storage/migrations/*.sql` (schema `rag`, extension `vector`) | Đạt trên PostgreSQL 17 + pgvector |
| Cloud Run Job `scholarlens-web-migrate` | Image web, `node scripts/migrate.mjs` | Áp `web/netlify/database/migrations/*.sql` (Netlify vẫn tự áp khi deploy Netlify) | Đạt; schema khớp với cách áp trực tiếp |
| Cloud SQL | PostgreSQL 17, Enterprise, shared-core hoặc 1 vCPU | Một instance, một database `scholarlens`: schema `public` (web) và `rag` (pipeline) | Chưa tạo |
| GCS | Bucket raw **đã có**; bucket artifacts mới | RAW chỉ đọc với job; artifacts ghi một lần (`if_generation_match=0`) | Raw có sẵn, artifacts chưa tạo |
| Secret Manager | Biến môi trường tham chiếu secret version | `NEXTAUTH_SECRET`, `GOOGLE_CLIENT_SECRET`, `GEMINI_API_KEY`, `SARAG_DATABASE_URL`, `SARAG_RAG_DATABASE_URL`, `SARAG_API_ASSERTION_KEY` | Chưa bật API |
| Cloud Logging | stdout JSON (`severity`, `message`) | Job log từng bước; không log văn bản tài liệu, prompt, key hay connection string | Định dạng đã kiểm |

## 4. Luồng chính

1. **Guest/User xem Khám phá.**
   - Server render public projection. Trên Cloud Run, `K_SERVICE` bật enforcement, nên khi manifest chưa `OWNER_APPROVED`, guest chỉ thấy trang "đang chờ phê duyệt". Smoke đã kiểm điều này.
   - Admin (do server xác định) xem admin projection.
2. **Chat AI hiện tại: GeminiDirect.** Thứ tự xử lý là CSRF → giới hạn → publication → reserve → dispatch → Gemini → settle.
   - Chưa chuyển sang RAG; corpus chưa sẵn sàng.
3. **`/api/ask` (R3 synthetic).**
   - BFF ký assertion 60 giây trong `Authorization`.
   - Trên Cloud Run, BFF thêm `X-Serverless-Authorization: Bearer <ID token>` lấy từ metadata server, khi đặt `SARAG_API_IAM_AUDIENCE`.
   - API private, chỉ service account của web có `roles/run.invoker`.
4. **ELT.**
   - Nhóm corpus đặt RAW và `raw/manifests/<name>.json` vào bucket raw.
   - Owner chạy job. Job kiểm SHA-256, parse, QA; chỉ chunk/embed/index tài liệu ADMITTED và qua QA.
   - Chạy lại thì tái sử dụng kết quả cũ.
5. **RAG truy vấn (giai đoạn sau).**
   - `Retriever(PipelineConfig)` + `PgIndexSearch(index_id)` (BM25 + pgvector + RRF) → `assemble_context` → `LLMPort`.
   - Sẽ được nối vào API khi corpus và đánh giá sẵn sàng.

## 5. Ranh giới bảo mật giữ nguyên

| Bảo vệ | Cơ chế | Trên Cloud Run |
|---|---|---|
| SEC-01 | Publication manifest whitelist; deploy build từ chối PENDING; runtime enforcement (`K_SERVICE`) | Image production bị từ chối khi build (đã thử); image dev vẫn chặn khi chạy |
| SEC-02 | Reserve/dispatch/settle nguyên tử trong PostgreSQL, `statement_timeout` | Không đổi; chạy lại unit, E2E và fault trên PostgreSQL thật |
| SEC-03 | `SARAG_CLIENT_IP_MODE`; Netlify chỉ tin qua `SITE_ID` | Mặc định `auto` → `none` trên Cloud Run, nên mọi guest dùng chung một giới hạn chặt. `xff-hops:N` chỉ bật sau khi đo thực tế |
| Admin | Server-side (`SARAG_ADMIN_PREVIEW_EMAILS` + DB) | Không đổi |
| Test switch | Fake provider và test clock chỉ hoạt động khi không có `NETLIFY` / `K_SERVICE` | Đã thêm guard `K_SERVICE` cho fake provider |

## 6. Điều cố ý không làm

- Không tách service cho embedding, retrieval hay rerank.
- Không dùng vector DB riêng: pgvector trong cùng Cloud SQL, mỗi model một partial HNSW index.
- Không dùng Load Balancer, Cloud Armor hay VPC connector trong pha dev. Cloud SQL kết nối qua Cloud SQL connector tích hợp của Cloud Run (Unix socket `/cloudsql/...`).
- Không dùng CI/CD phức tạp. Build image từ commit đã duyệt; CD/WIF là quyết định sau.
- Không chuyển Netlify staging đang live; Netlify vẫn là kênh v1.1.
