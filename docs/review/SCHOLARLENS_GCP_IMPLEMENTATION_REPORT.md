# ScholarLens — Báo cáo triển khai chuẩn bị GCP

Ngày: 23/11/2026. Người thực hiện: Claude Code. Kết luận: **`GCP_READY_FOR_OWNER_APPROVED_PROVISIONING`**.

Code, container và migration đã sẵn sàng và kiểm thử local. **Chưa tạo, bật hay thay đổi tài nguyên cloud nào**, không deploy, không commit. Publication vẫn `PENDING_OWNER_PUBLICATION_APPROVAL`.

Tài liệu đi kèm:
- [Kiến trúc v1](SCHOLARLENS_GCP_ARCHITECTURE_V1.md)
- [Deployment readiness](SCHOLARLENS_GCP_DEPLOYMENT_READINESS.md), gồm audit và kiểm GCP read-only
- [Modular RAG design](SCHOLARLENS_MODULAR_RAG_DESIGN.md)
- [Execution plan](SCHOLARLENS_GCP_EXECUTION_PLAN.md), gồm chi phí
- Evidence: [gcp_readiness_evidence/](gcp_readiness_evidence/)

## 1. Kiến trúc thực tế sau rà soát

Modular monolith gồm:
- **2 Cloud Run service:** Next.js web và FastAPI;
- **Cloud Run Job dùng chung image Python:** ELT/embedding và migrate RAG;
- **migrate web:** chạy bằng image web;
- **dữ liệu:** một Cloud SQL PostgreSQL 17 (schema `public` + `rag`, pgvector); GCS gồm bucket raw đã có và bucket artifacts mới;
- **Secret Manager, Cloud Logging.**

Không có service hay hạ tầng phụ nào khác.

Phát hiện khi rà soát:
1. **Python core V3.2 đã có sẵn** parser, QA, chunker, BM25 + dense + RRF và answer service. Chúng in-memory và khóa theo hợp đồng nghiệm thu, nên lượt này dùng lại qua adapter và không viết lại.
2. **Cloud Run có thể chặn path kết thúc bằng `z`.** Vì vậy `/healthz` và `/readyz` của FastAPI không dùng được làm smoke path công khai.
3. **Web phụ thuộc Netlify ở bốn điểm**, tất cả đều có hành vi an toàn trên Cloud Run:
   - DB: `SARAG_DATABASE_URL` được ưu tiên;
   - client IP: mặc định `none`;
   - deploy gate: dùng `CONTEXT` qua build arg;
   - publication enforcement: `K_SERVICE`.
4. **Migrations web chỉ được Netlify tự áp**, nên cần runner riêng.
5. **GCP:**
   - project ACTIVE, billing bật;
   - đã có bucket `scholarlens-dev-799956999127-raw` (asia-southeast1, khoảng 1.821 object của luồng corpus);
   - các API Cloud Run, SQL Admin, Secret Manager và Artifact Registry **chưa bật**.

## 2. Code tái sử dụng

- Parser PDF/HTML và locator của chúng, `VietnameseTokenizer`, `HashingTestEmbedder`, `SentenceTransformerEmbedder`.
- `count_tokens` / `truncate_tokens`, `LLMPort` / `OpenAICompatibleLLM`, `content_id`.
- Toàn bộ web v1.2: auth, SEC-01/02/03, Gemini provider, store, ratelimit, dispatch.
- `lib/server/db.ts` (đọc URL socket Cloud SQL được, không cần sửa).
- Dockerfile API: giữ nguyên, chỉ thêm extra `gcp`.

## 3. Thay đổi

### Sửa file có sẵn (delta so với candidate đã nghiệm thu `d45cc4bc`)

| File | Thay đổi | Lý do |
|---|---|---|
| `src/sarag/app/http.py` | Thêm alias `/health`, `/ready` | Path dùng được trên Cloud Run |
| `web/app/api/ask/route.ts` | Thêm `X-Serverless-Authorization` khi đặt `SARAG_API_IAM_AUDIENCE`. Body vẫn chỉ `{query}`; `Authorization` vẫn là BFF assertion | Cloud Run IAM giữa web và API |
| `web/lib/chat/provider.mjs` | Fake Gemini base URL bị vô hiệu khi có `K_SERVICE` | Ngang với guard test clock của SEC-02 |
| `web/package.json` | Thêm `tests/gcp.test.mjs` vào `npm test` | — |
| `pyproject.toml`, `uv.lock` | Extra `gcp` (`psycopg[binary]`, `google-cloud-storage`); entry `sarag-job`; ruff per-file E501 cho SQL; mypy bỏ stub `google.*` | Job cần DB và GCS |
| `Dockerfile` | `uv sync --extra gcp`; cập nhật chú thích | Một image cho API và job |

Delta đầy đủ: [delta_vs_accepted_candidate_d45cc4bc.json](gcp_readiness_evidence/delta_vs_accepted_candidate_d45cc4bc.json). Các file khác của candidate không đổi. Candidate đã nghiệm thu được sao lưu nguyên vẹn ở `%TEMP%\sl-v12-accepted-d45cc4bc` (diff + tar untracked).

### File mới

| File | Nội dung |
|---|---|
| `web/Dockerfile`, `web/Dockerfile.dockerignore` | Image Next.js cho Cloud Run; build arg `SARAG_DEPLOY_CONTEXT=production` bật deploy gate và publication gate |
| `web/app/api/health/route.ts` | Liveness tĩnh |
| `web/lib/server/gcp-id-token.mjs` (+ `.d.mts`) | ID token từ metadata server, cache đến 5 phút trước khi hết hạn, fail closed |
| `web/scripts/migrate.mjs` | Migration runner: ledger, checksum, advisory lock, transaction |
| `src/sarag/pipeline/` | `config`, `chunkers` (fixed/recursive/section-aware), `embedding` (hashing/Gemini/local), `retrieval` (BM25, dense, RRF, rerank, query), `context` (budget, dedup, grounding), `experiments`, profile JSON |
| `src/sarag/storage/` | `postgres.py` (migrate, `RagRepository`, `PgIndexSearch`), `migrations/0001_rag_foundation.sql` |
| `src/sarag/adapters/blobstore.py` | Local/GCS, ghi một lần, `raw/` chỉ đọc |
| `src/sarag/jobs/` | `elt.py` (RAW → parsed → QA → chunks → embeddings → index), `cli.py` (`sarag-job migrate / elt`) |
| Test | `tests/test_gcp_pipeline.py` (23), `tests/test_gcp_storage_elt.py` (8, cần PostgreSQL + pgvector), `web/tests/gcp.test.mjs` (10) |
| Tài liệu | 5 tài liệu đã liệt kê ở đầu báo cáo, cùng evidence |

## 4. Chưa triển khai và lý do

| Hạng mục | Lý do |
|---|---|
| Tạo tài nguyên, bật API, IAM, secret, deploy, sửa OAuth | Cần owner duyệt ([execution plan](SCHOLARLENS_GCP_EXECUTION_PLAN.md)) |
| Nối RAG vào Chat / API | Corpus chưa sẵn sàng; Chat giữ GeminiDirect |
| Reranker thật, query rewriting/classifier | Giai đoạn nghiên cứu; đã có interface |
| Embedding Gemini thật, đa mô hình, benchmark E0/E1/E2 | Không tiêu quota; ngoài phạm vi |
| Xử lý corpus thật | Thuộc luồng khác; chỉ smoke bằng fixture tổng hợp |
| Next `output: "standalone"` để giảm image (620 MB) | Thay đổi cấu hình build riêng, cần kiểm lại trên Netlify |
| CI/CD, Workload Identity Federation | Không cần cho pha dev; quyết định sau |
| Fixture public riêng cho GCP dev | Không làm: tạo một snapshot "đã duyệt" giả sẽ là tự phê duyệt. Dev chạy với gate bật: guest thấy trang chờ, admin xem được |

## 5. Kết quả kiểm thử

Mọi test DB chạy trên PostgreSQL 17.12 + pgvector 0.8.7 (`pgvector/pgvector:pg17`, chỉ bind loopback, database tạo rồi xóa sau mỗi test). Gemini là fake hoặc bị sinkhole. Không có hosted DB, không gọi API Google ngoài lệnh read-only.

| Bộ | Kết quả |
|---|---|
| Python mới: pipeline (không DB) | 23/23 |
| Python mới: storage + ELT + pgvector (có DB) | 8/8 (không DB: 8 skip có lý do) |
| Python toàn bộ | **423 passed** (392 cũ + 31 mới) |
| ruff, ruff format (file mới), mypy strict | Sạch; mypy 69 file không lỗi |
| Web typecheck | PASS |
| Web unit | 179/182 (3 skip chỉ chạy trên PostgreSQL thật) |
| Web unit trên PostgreSQL thật (store, security, slots, dispatch, gcp) | **59/59** |
| Web build (bản sao sạch, Next.js 16.4.6) | PASS, metadata 0 problem, publication "not deployable", có route `/api/health` |
| E2E local engine | 57/58 (1 skip: PGlite không thực thi `statement_timeout`) |
| E2E PostgreSQL thật | **58/58** |
| SEC-02-R2 fault HTTP, hai instance, PostgreSQL thật | **9/9** (F1 reserve chậm 95 giây … F8 tranh slot), [log](gcp_readiness_evidence/sec02_http_faults.log) |
| Browser v1.2 (guest, user, admin; desktop và mobile) | 84/84, axe 13/13 |
| Browser R3 | 40/10/59/82/103/34/43, axe 35/35; 46 incomplete vẫn UNRESOLVED |
| Contract `/api/ask` | 243 lần gọi, 0 body có field ngoài `query` |
| Docker build API / web dev | PASS (369 MB / 620 MB) |
| Docker build web production | **Bị từ chối đúng** vì manifest PENDING |
| Smoke container web (`K_SERVICE`) | 11/11 |
| Smoke container API + job | Health/ready 200; migrate idempotent; ELT PARTIAL → REUSED; RAW không đổi; cấu hình sai → exit 2 |
| Repo hygiene (thường, `--r3-worktree`) | PASS |
| Gitleaks 8.24.3 `--redact` (diff + mọi file mới + evidence) | 0 findings |

## 6. Bảo toàn

- **Không đổi:**
  - snapshot `HUST-R3-META-2.1.4`: `data.json` khớp HEAD, gate 0 problem;
  - corpus, Gold Dataset, QREL;
  - publication manifest (`07715a9f…`, PENDING);
  - quyền admin server-side;
  - `/api/ask` vẫn chỉ nhận `{query}`.
- **SEC-01/02/03 không đổi.** SEC-01 nay còn được thực thi thêm ở build image production và runtime Cloud Run.
- **Git:** HEAD vẫn `59cc2af`, branch `feat/staging-app`, index rỗng. Tracked diff `eda7a8c0…` (24 file), xem [identity_after.txt](gcp_readiness_evidence/identity_after.txt).
- **Netlify staging đang live không bị chạm.**

## 7. Blockers

1. Chưa bật API và chưa có tài nguyên. Cần owner duyệt từng bước 1–8 của execution plan.
2. Manifest PENDING: image production không build được (đúng thiết kế). Môi trường dev không phục vụ dữ liệu HUST cho guest.
3. OAuth chưa có redirect URI của Cloud Run (chỉ thêm được sau khi có URL thật).
4. Chưa xác minh key Gemini thuộc project nào và quota của nó.
5. Chưa đo `X-Forwarded-For` thật trên Cloud Run, nên guest dùng chung một giới hạn.
6. Candidate v1.2 cùng thay đổi GCP chưa được commit. Image phải build từ một commit đã duyệt.

## 8. Chi phí và rủi ro dự kiến

- **Dev với db-f1-micro:** khoảng **10–20 USD/tháng** trước thuế, chưa tính Gemini (chi tiết trong execution plan).
- **Cloud SQL là chi phí cố định chính.** Instance 1 vCPU / 3,75 GB khoảng 49 USD/tháng theo giá khởi điểm.
- **Rủi ro:**
  - Cloud SQL tính phí khi bật;
  - budget alert không tự chặn chi tiêu;
  - embedding toàn corpus bằng Gemini cần ước lượng token trước;
  - shared-core không có SLA;
  - pgvector trên Cloud SQL là 0.8.5 (đã test 0.8.7; SQL dùng tính năng có từ 0.5);
  - HNSW giới hạn 2000 chiều.

## 9. Quyết định cần owner phê duyệt

1. Region (`asia-southeast1` đề xuất), ngân sách tháng và người nhận cảnh báo.
2. Bật các API: `run`, `artifactregistry`, `secretmanager`, `sqladmin`, `iamcredentials`; thêm `cloudbuild` nếu build trên GCP.
3. Tier Cloud SQL (db-f1-micro cho dev, hoặc 1 vCPU), kết nối (connector qua IP công khai hay private IP), backup và retention.
4. Tạo 4 service account và quyền tối thiểu; bucket artifacts; 6 secret (owner tự nạp giá trị).
5. Mở URL web dev cho truy cập công khai, hay giữ private khi boot smoke.
6. Thêm redirect URI Cloud Run vào OAuth client.
7. Key Gemini và quota; live smoke tối đa 2 prompt (chỉ thị riêng).
8. Commit candidate v1.2 + thay đổi GCP (có thể tách commit), làm nguồn build image.
9. Manifest nguồn đầu tiên của luồng corpus cho job ELT smoke trên cloud.

## 10. Bước tiếp theo để triển khai thực tế

1. Owner duyệt mục 9.
2. Commit có chọn lọc; build image từ commit.
3. Thực hiện execution plan bước 1–4: project, SQL, secret/IAM, bucket.
4. Chạy migrate jobs; deploy API private, rồi web private.
5. Boot smoke; thêm redirect OAuth; mở URL dev nếu được duyệt.
6. Chạy job ELT `smoke-hashing` trên manifest nhỏ của luồng corpus.
7. Đo chi phí và latency; tinh chỉnh.

Chỉ chuyển sang RAG cho Chat khi corpus và kế hoạch đánh giá sẵn sàng.
