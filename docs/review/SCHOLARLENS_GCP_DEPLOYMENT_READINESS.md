# ScholarLens — GCP deployment readiness

Ngày: 23/11/2026. Người lập: Claude Code.

**Kết luận: code và container sẵn sàng cho pha GCP dev. Hạ tầng chưa sẵn sàng; không tạo hay thay đổi tài nguyên nào.**

## 1. Rà soát codebase (Phase A)

| # | Thành phần | Hiện trạng | Phân loại |
|---|---|---|---|
| 1 | Next.js app, API routes, auth (next-auth 4, Google, JWT uid/gsub, CSRF theo `NEXTAUTH_URL`) | Chạy được ngoài Netlify; `NEXTAUTH_URL` phải là URL `run.app` thật | **Tái sử dụng ngay** |
| 2 | FastAPI (`sarag.app.http`): BFF assertion, rate limit trong bộ nhớ, header bảo mật, `/healthz` `/readyz` | Cloud Run có thể chặn path kết thúc bằng `z` ở front end | **Đã sửa tối thiểu**: thêm `/health`, `/ready` (giữ path cũ cho Render) |
| 3 | Gemini provider + rate limit SEC-02 (PostgreSQL) | Không phụ thuộc Netlify; guard test clock đã có `K_SERVICE`; guard fake provider chỉ có `NETLIFY` | **Đã sửa**: thêm `!K_SERVICE` cho fake provider |
| 4 | DB web (`lib/server/db.ts`): `SARAG_DATABASE_URL` được ưu tiên trước Netlify resolver; pool max 3, `statement_timeout` | URL Unix socket Cloud SQL (`?host=/cloudsql/…`) được `pg` hiểu (đã kiểm) | **Tái sử dụng**; không đổi code |
| 5 | Migrations web (`netlify/database/migrations`) | Netlify tự áp; Cloud Run thì không | **Bổ sung**: `web/scripts/migrate.mjs` (ledger + checksum + advisory lock + transaction) |
| 6 | Phụ thuộc Netlify runtime | `@netlify/database` (bỏ qua khi có URL), `SITE_ID`/`NETLIFY` trong client-identity, deploy gate theo tín hiệu Netlify | **Giữ nguyên**: trên Cloud Run có hành vi an toàn mặc định; deploy gate dùng `CONTEXT` qua build arg |
| 7 | Ingestion, parse, QA, chunking (core V3.2) | In-memory, theo hợp đồng | **Tái sử dụng** qua adapters; không viết lại |
| 8 | Retrieval/RAG (core: BM25 + dense + RRF baseline, answer service) | Baseline cố định, in-memory | **Tái sử dụng**; thêm lớp `sarag.pipeline` cấu hình được |
| 9 | Env, secrets, deploy config | `.env.example` (Netlify), `render.yaml`, `Dockerfile` (API) | **Bổ sung**: `web/Dockerfile`, extra `gcp`, danh mục secret (mục 4) |
| 10 | Kiểm thử | Unit, E2E, browser, Python, PGlite và PostgreSQL thật | **Bổ sung**: 10 test web và 31 test Python mới |

**Để giai đoạn nghiên cứu sau:** reranker thực, query rewriting/classifier, nối RAG vào Chat, đánh giá E0/E1/E2, embedding đa mô hình.

## 2. Kết quả chuẩn bị Cloud Run

| Hạng mục | Kết quả local |
|---|---|
| Image web | `scholarlens-web:gcp-dev` 620 MB; Node 22; user `node`; không có file `.env*` trong image; build context 1.02 MB (allow-list `web/Dockerfile.dockerignore`) |
| Image production web | Bị từ chối khi build: `R3 METADATA FAIL publication: status PENDING_OWNER_PUBLICATION_APPROVAL`. R3 deploy gate (Python) vẫn đạt; chỉ publication chặn |
| Port binding | `next start -H 0.0.0.0 -p $PORT` (mặc định 8080); `/api/health` trả lời sau ~0,4 giây kể cả khởi động container |
| Smoke web với `K_SERVICE` | 11/11. Health 200, không có `X-Powered-By`, CSP và `X-Frame-Options` còn. Guest thấy trang "đang chờ phê duyệt". `/api/chat` trả 503 `PUBLICATION_UNAVAILABLE` trước khi gọi provider. Cross-origin 403, field lạ 422, threads/saved/ask ẩn danh 401 |
| SIGTERM | Web thoát 143 (do signal), API thoát 0 |
| Image API/job | `scholarlens-api:gcp-dev` 369 MB; `uv sync --locked --no-dev --extra gcp`; user `app` |
| Smoke API | `/health` và `/ready` 200, `/api/v1/ask` 404 khi chưa cấu hình demo, header bảo mật còn |
| Job migrate RAG | dry-run → apply → re-apply (không còn gì): exit 0 |
| Job ELT | Lần 1 PARTIAL, exit 1: 3 indexed, 1 PENDING bị loại, 1 PDF hỏng FAILED. Lần 2: tất cả REUSED, idempotent. RAW không đổi (so checksum). Thiếu cấu hình → exit 2 |
| Job migrate web | Áp 4 migration; chạy lại không làm gì; thiếu URL → exit 2 |

## 3. PostgreSQL / Cloud SQL

- **Migrations:**
  - web: 4 file, áp bằng `migrate.mjs`. Đã kiểm schema (cột và constraint) giống hệt khi áp trực tiếp; file đã sửa sau khi áp bị từ chối; migration lỗi được rollback và không ghi ledger.
  - RAG: `0001_rag_foundation.sql`, áp bằng `sarag-job migrate`.
- **pgvector:** đã thử 0.8.7 (image `pgvector/pgvector:pg17`). Theo tài liệu Google, Cloud SQL hỗ trợ pgvector 0.8.5 cho PostgreSQL 13 trở lên. SQL chỉ dùng `vector`, HNSW, `vector_cosine_ops` và ép kiểu chiều, đều có từ 0.5. Cần smoke lại trên Cloud SQL thật.
- **Quyền:** `CREATE EXTENSION vector` cần role thuộc `cloudsqlsuperuser`, nên migration job dùng identity riêng. Web và job runtime dùng role chỉ DML.
- **Pool và timeout:**
  - web: max 3 kết nối/instance, `statement_timeout` 10 giây, `query_timeout` 15 giây;
  - job: một kết nối, `connect_timeout` 10 giây.
  - Với `max-instances` 2 (web) + 1 job + migration, tổng khoảng 8 kết nối. db-f1-micro có giới hạn kết nối thấp; cần kiểm `max_connections` của tier được chọn.
- **SEC-02 trên PostgreSQL thật:**
  - unit 59/59 (gồm dispatch và slots);
  - E2E 58/58;
  - fault HTTP hai instance: xem báo cáo implementation.
- **Không chạy migration nào lên database hosted.**

## 4. Danh mục cấu hình (tên biến, không có giá trị)

| Service / job | Secret (Secret Manager) | Cấu hình thường |
|---|---|---|
| web | `NEXTAUTH_SECRET`, `GOOGLE_CLIENT_SECRET`, `GEMINI_API_KEY`, `SARAG_DATABASE_URL`, `SARAG_API_ASSERTION_KEY` (nếu bật R3) | `NEXTAUTH_URL` (URL `run.app` thật), `GOOGLE_CLIENT_ID`, `CHAT_PROVIDER=gemini`, `GEMINI_MODEL`, các `CHAT_*`, `SARAG_ADMIN_PREVIEW_EMAILS`, `SARAG_ALLOWED_EMAILS`, `SARAG_API_URL` + `SARAG_API_IAM_AUDIENCE` (nếu bật R3), `SARAG_CLIENT_IP_MODE=auto` |
| api | `SARAG_API_ASSERTION_KEY` (nếu demo) | `SARAG_ENV`, `SARAG_DEMO_ENABLED`, `SARAG_TESTERS` |
| elt job | `SARAG_RAG_DATABASE_URL`; `GEMINI_API_KEY` chỉ khi profile dùng Gemini | `SARAG_RAW_STORE=gs://scholarlens-dev-799956999127-raw`, `SARAG_ARTIFACT_STORE=gs://<artifacts bucket>` |
| migrate jobs | URL của identity migration | — |

Không bao giờ đặt trên Cloud Run: `SARAG_TEST_MODE`, `GEMINI_TEST_BASE_URL`, `SARAG_TEST_CLOCK_OFFSET_MS`, `SARAG_LOCAL_PREVIEW`. Ngay cả nếu bị đặt nhầm, các switch này vẫn bị vô hiệu khi có `K_SERVICE`, trừ `SARAG_LOCAL_PREVIEW` vốn chỉ chạy ở `NODE_ENV=development`.

## 5. Kiểm tra GCP read-only (23/11/2026)

Tài khoản `nguyenxnghia151@gmail.com`, project `scholarlens-dev`. Mọi lệnh đều có `--account` và `--project` tường minh, cùng `--quiet`.

| Mục | Kết quả |
|---|---|
| Project | `scholarlens-dev`, number `799956999127`, `ACTIVE`, tạo 06/11/2026 |
| Billing | `billingEnabled: True`. Chưa đọc loại tài khoản, credit hay budget (cần quyền billing account) |
| IAM | Một binding `roles/owner` cho tài khoản owner; chưa có service account runtime nào được gán |
| API đã bật (23) | `storage`, `logging`, `monitoring`, `cloudtrace`, `sql-component`, BigQuery và các API mặc định. **Chưa bật:** `run`, `artifactregistry`, `cloudbuild`, `secretmanager`, `sqladmin`, `iam`/`iamcredentials`, `generativelanguage` |
| Cloud Run / Cloud SQL / Secret Manager | Không liệt kê được vì API chưa bật. Không gọi để tránh lời nhắc bật API. Suy ra chưa có tài nguyên |
| GCS | Có sẵn bucket **`scholarlens-dev-799956999127-raw`**: `ASIA-SOUTHEAST1`, `STANDARD`, uniform access, `public_access_prevention: enforced`, soft delete 7 ngày, versioning tắt, tạo 23/11/2026 11:25 UTC, prefix `raw/<DOC-ID>/`, 1.821 object, ~122,7 MB. Do luồng corpus quản lý; lượt này không đọc nội dung object |
| OAuth client | Không đọc lại được qua CLI (chỉ có Console). Lần xác minh gần nhất (08/11, Codex): client `ScholarLens Web`, redirect duy nhất là Netlify, Audience External/Testing. **Chưa có callback Cloud Run.** |

## 6. Blockers trước khi triển khai thực

1. Owner duyệt bật API, chọn region, đặt ngân sách và tạo tài nguyên (xem execution plan).
2. Publication manifest còn PENDING: image production không build được. Image dev chạy được nhưng guest không thấy dữ liệu HUST và Chat trả `PUBLICATION_UNAVAILABLE`. Đây là hành vi mong muốn cho tới khi owner duyệt.
3. OAuth: thêm đúng URL callback `https://<web>.run.app/api/auth/callback/google` sau khi có URL thật. Cần owner thao tác trên Console.
4. Gemini: xác minh key thuộc project nào, quota và giới hạn key trước live smoke.
5. Kết nối guest: mặc định `none` (giới hạn chung). Muốn bật `xff-hops:N` phải đo header `X-Forwarded-For` thật trên Cloud Run trước.
6. Chưa có dữ liệu ADMITTED thật trong bucket artifacts/DB. Job đã sẵn sàng nhưng chờ manifest nguồn của luồng corpus.
