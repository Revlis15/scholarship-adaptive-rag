# ScholarLens: kiến trúc hệ thống (tài liệu tham chiếu chính)

Cập nhật 25/11/2026, branch `deploy/gcp-dev-v1.2`. Code tại commit `1b62122` (code giống `9e3934a`). **Kiến trúc đã đóng băng**: chỉ thay đổi khi có vấn đề thực tế hoặc khi tích hợp dataset. Trạng thái triển khai đang chạy nằm trong runbook §2.

Cập nhật 07/12/2026: Phase 9C đóng ở trạng thái `PHASE9C_LOCAL_ACCEPTED_WITH_LIMITATIONS`. Baseline code local được review độc lập chấp nhận là `e50dce2`; các mục schema (§6) và ingestion (§7) đã theo migration `0001`–`0008`. GCP dev không đổi trong Phase 9C (traffic vẫn ở revision `pf-1b62122`); corpus thật và deployment còn `BLOCKED` theo gate riêng (`docs/review/SCHOLARLENS_RELEASE_READINESS_CHECKPOINT.md`).

Cập nhật 07/12/2026 (GCP dev): baseline `e50dce2` được triển khai synthetic lên GCP dev (OPS-01) và đóng băng ở `GCP_DEV_FROZEN_ACCEPTED_WITH_LIMITATIONS`. Đây là thay đổi về **định danh runtime**, không phải kiến trúc ứng dụng: workload synthetic chạy bằng service account riêng, `sl-synth-web-run` cho web và harness, `sl-synth-elt-job` cho ELT. Hai SA này tách khỏi `sl-web-run`/`sl-elt-job`, vốn giữ credential của DB chính cho rollback `pf-1b62122` và ELT chính. Chi tiết: `docs/review/SCHOLARLENS_GCP_DEV_FREEZE.md`, runbook §2 và §5.

Tài liệu này là **nguồn tham chiếu chính** cho kiến trúc, cấu trúc module, biến môi trường, cấu hình provider, schema database và giao diện ingestion. Vận hành GCP dev nằm trong [SCHOLARLENS_GCP_OPERATIONS_RUNBOOK.md](SCHOLARLENS_GCP_OPERATIONS_RUNBOOK.md). Mục cuối liệt kê các tài liệu khác là tài liệu lịch sử hay tài liệu chuyên đề.

## 1. Thành phần

```
Trình duyệt ──▶ Next.js (web/, Cloud Run scholarlens-web | Netlify)
                 ├─ UI R3 (Explore, Detail, Chat, Saved, lịch sử)
                 ├─ BFF: NextAuth (Google), session, account, CSRF/origin, publication gate (SEC-01)
                 ├─ /api/chat   ── V12-SEC-02: admit → lease → reserve → dispatch → settle
                 │                 provider: gemini | rag | synthetic-double (build synthetic)
                 └─ /api/ask    ── {query} → FastAPI /api/v1/ask (trích xuất, không gọi LLM)
                          │  Cloud Run IAM (X-Serverless-Authorization) + assertion HS256 của BFF
                          ▼
               FastAPI (src/sarag/app, Cloud Run scholarlens-api, private)
                 ├─ /api/v1/ask     retrieval → context → trích xuất có cổng IDF → citation
                 └─ /api/v1/answer  retrieval → context → 1 lần gọi LLMPort → kiểm nhãn → citation + usage
                          ▼
               PostgreSQL 17 + pgvector (Cloud SQL sl-dev-pg)
                 ├─ public.*  tài khoản, saved, thread/message, rate limit, reservation, slot (web)
                 └─ rag.*     documents, chunks, embeddings, index_members, ingestion_runs, experiments
                          ▲
               ELT job (sarag-job elt, Cloud Run Job) ◀── GCS artifacts bucket: raw/ → parsed/ → curated/
```

**Phân vai.**
- Next.js giữ giao diện, xác thực, session, account và kiểm soát truy cập, quota.
- FastAPI giữ orchestration RAG (retrieval, context, generation, citation). FastAPI không bao giờ tự quyết quota.

## 2. Đường đi Chat thống nhất (Phase 8, `CHAT_PROVIDER=rag`)

1. **Xác thực và tải lịch sử.** `POST /api/chat` kiểm origin và schema, rồi lấy viewer. Tài khoản dùng lịch sử lưu trên server; guest dùng lịch sử từ trình duyệt, đã cắt gọn.
2. **Chuỗi SEC-02.** `admit` (giới hạn theo phút/ngày) → `acquireLease` (mỗi chủ thể một câu đang chạy) → `reserveBudget` (giữ token ngân sách ngày và một slot toàn cục). Kích thước reservation lấy từ `provider.reserveTokens`: câu hỏi + lịch sử + `CHAT_RAG_CONTEXT_TOKENS` + phần prompt của API + `CHAT_MAX_OUTPUT_TOKENS`.
3. **Dispatch.** `runReserved` chuyển reservation sang DISPATCHED rồi gọi `lib/chat/rag-provider.mjs`. Provider gửi `POST /api/v1/answer` với body `{query, history≤6}`. Assertion có `sub = SARAG_RAG_PRINCIPAL` và **`rid` (mã reservation), `tok` (số token đã giữ)**.
4. **FastAPI.** API chỉ sinh câu trả lời khi có `rid`/`tok`; thiếu thì trả 403 `DISPATCH_REQUIRED`. Thứ tự xử lý:
   - `PgRag.answer`: retrieval hybrid → `assemble_context` → `GroundedGenerator`;
   - prompt `baseline-grounded-v1` (evidence được escape, output JSON strict);
   - đúng một lần gọi LLMPort, không có repair;
   - output allowance được thu nhỏ để prompt cộng output vừa `tok`; nếu không vừa thì trả 422 `BUDGET_TOO_SMALL` trước khi gọi;
   - nhãn citation chỉ được lấy từ evidence của chính request này.
5. **Kết quả và quyết toán.** API trả `{labels, action, answer, citations, usage, diagnostics}`. BFF settle reservation theo `usage`:
   - usage không rõ: tính đủ phần đã giữ;
   - ABSTAIN không gọi LLM: tính 1 token;
   - lỗi hoặc timeout: tính đủ phần đã giữ.
6. **Hiển thị và lưu.** UI hiển thị như câu trả lời ANSWER/ABSTAIN có trích dẫn. Tài khoản đăng nhập được lưu câu trả lời kèm danh sách nguồn (`label`, `source`, `doc`).

**Bất biến**
- Quota chỉ được tính ở BFF, nên không bị tính hai lần.
- LLM chỉ được gọi bên trong một reservation đã DISPATCHED. `/api/v1/ask` không bao giờ gọi LLM.
- Contract `/api/ask` giữ nguyên `{query}`.

## 3. Cấu trúc repository

| Đường dẫn | Vai trò |
|---|---|
| `web/app` | Route Next.js: `page.tsx`, `r3/*` (UI), `api/{chat,ask,saved,threads,account,auth,health}` |
| `web/lib/chat` | `provider.mjs` (Gemini, OpenAI smoke, chọn provider), `rag-provider.mjs` (Phase 8), `policy.mjs`, `chat-client.mjs`, `synthetic-double.mjs` (chỉ có trong build synthetic) |
| `web/lib/server` | `ratelimit.mjs` và `dispatch.mjs` (SEC-02), `store.mjs` (account), `db.ts` (pool), `gcp-id-token.mjs`, `client-identity.mjs` |
| `web/lib/r3` | snapshot và publication gate (`publication.mjs`, `snapshot.ts`, `metadata.mjs`), `ask-client.mjs` |
| `web/content`, `web/publication` | Snapshot HUST (manifest PENDING) và `dev_synthetic` (manifest OWNER_APPROVED, chỉ dùng cho synthetic) |
| `web/scripts` | `migrate.mjs`, `select-content-profile.mjs`, `content-profile.mjs`, `make-dev-synthetic.mjs`, `phase7-functional.mjs` (harness), `gcp-llm-smoke.mjs`, `ops-modules.mjs`, công cụ snapshot/publication |
| `src/sarag/app` | FastAPI `http.py`, `auth.py` (assertion và dispatch claims), `pg_rag.py`, `generation.py`, sandbox `bootstrap.py`/`cli.py` |
| `src/sarag/pipeline` | Pipeline cấu hình được: chunkers, embedding, retrieval (BM25, dense, RRF, rerank), context, profiles JSON |
| `src/sarag/domain` | Lõi hợp đồng V3.2 (M2B/M3): source, knowledge, index, retrieval, answer (LLMPort, prompt, ExtractiveTestLLM) |
| `src/sarag/storage` | `postgres.py` (repository, `PgIndexSearch`, migrate, runtime roles), `migrations/*.sql` |
| `src/sarag/jobs` | `sarag-job`: `migrate`, `bootstrap-roles`, `approve-seal` (authority duyệt seal, credential riêng), `elt` |
| `src/sarag/adapters` | Parser HTML/PDF, blob store (local/GCS), artifact store, LLM OpenAI-compatible, embedding local |
| `fixtures/` | Fixture synthetic (M1–M3) và `dev_synthetic` (RAW HTML cùng ELT manifest) |
| `scripts/gcp/scholarlens-synthetic.ps1` | Script tham chiếu để triển khai, kiểm thử và rollback môi trường synthetic trên GCP |

Hai stack retrieval cùng tồn tại; xem đánh giá trong báo cáo consolidation.
- **`domain/*`:** lõi hợp đồng, phục vụ backend `fixtures` (Render staging, CI, CLI sandbox).
- **`pipeline/*`:** phục vụ Postgres/GCP và nghiên cứu.

## 4. Biến môi trường

### Web (Next.js)

| Nhóm | Biến |
|---|---|
| Site, auth | `NEXTAUTH_URL` (https, dùng cho kiểm origin), `NEXTAUTH_SECRET`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `SARAG_ADMIN_PREVIEW_EMAILS`, `SARAG_ALLOWED_EMAILS` (chỉ giới hạn `/api/ask`) |
| Database | `SARAG_DATABASE_URL` (ưu tiên; nếu không có thì dùng Netlify Database), `SARAG_DB_STATEMENT_TIMEOUT_MS` |
| Chat | `CHAT_PROVIDER` (`gemini`, `rag`, `synthetic-double`; để trống hoặc `r3` là chế độ R3 `/api/ask`), `CHAT_MAX_OUTPUT_TOKENS`, `CHAT_PROVIDER_TIMEOUT_MS`, `CHAT_RAG_CONTEXT_TOKENS` |
| Giới hạn SEC-02 | `CHAT_USER_PER_MINUTE`, `CHAT_USER_PER_DAY`, `CHAT_GUEST_PER_MINUTE`, `CHAT_GUEST_PER_DAY`, `CHAT_GUEST_GLOBAL_PER_DAY`, `CHAT_GLOBAL_INFLIGHT`, `CHAT_DAILY_TOKEN_BUDGET`, `CHAT_LEASE_SECONDS`, `CHAT_RESERVATION_SECONDS` |
| Backend API | `SARAG_API_URL`, `SARAG_API_ASSERTION_KEY` (≥32 byte), `SARAG_API_IAM_AUDIENCE` (Cloud Run), `SARAG_RAG_PRINCIPAL` (principal của BFF cho `rag`), `SARAG_RAG_GENERATION_LABEL` (chỉ là nhãn hiển thị) |
| Gemini (web) | `GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_FREE_TIER_VERIFIED`, `GEMINI_ALLOW_PREVIEW`, quota Gemini (`lib/server/ratelimit.mjs` `geminiQuota`) |
| OpenAI (chỉ smoke) | `OPENAI_ENABLED`, `OPENAI_API_KEY`, `OPENAI_MODEL`, `OPENAI_TIMEOUT_MS` |
| Khác | `SARAG_CLIENT_IP_MODE`, `SARAG_SHOW_DIAGNOSTICS`, `SARAG_REQUIRE_PUBLICATION_APPROVAL`; biến chỉ dùng trong test: `SARAG_TEST_*`, `GEMINI_TEST_BASE_URL` |
| Lúc build | `SARAG_CONTENT_PROFILE` (`hust`, `dev-synthetic`), `SARAG_DEPLOY_CONTEXT`, `NEXT_OUTPUT_STANDALONE` (Dockerfile) |

### API (FastAPI) và jobs

| Nhóm | Biến |
|---|---|
| Dịch vụ | `SARAG_ENV`, `SARAG_DEMO_ENABLED`, `SARAG_API_ASSERTION_KEY`, `SARAG_TESTERS` (danh sách principal, gồm cả `SARAG_RAG_PRINCIPAL`), `SARAG_RATE_PER_MINUTE`, `SARAG_GIT_COMMIT`, `PORT` |
| RAG | `SARAG_RAG_BACKEND` (`fixtures`, `postgres`), `SARAG_RAG_DATABASE_URL` (role chỉ đọc), `SARAG_RAG_INDEX_ID`, `SARAG_RAG_PIPELINE` (profile), `SARAG_RAG_PRELOAD` (mặc định 1) |
| Generation | `SARAG_GENERATION_PROVIDER` (`test-double`, `gemini`, `openai`; để trống thì không có `/api/v1/answer`), `SARAG_GENERATION_MAX_OUTPUT_TOKENS` (64–4000), `SARAG_GENERATION_TIMEOUT_S` (1–25); provider thật cần thêm `GEMINI_*` (có `GEMINI_FREE_TIER_VERIFIED=1`) hoặc `OPENAI_ENABLED=true` cùng `OPENAI_*` |
| Jobs | `SARAG_ARTIFACT_STORE`, `SARAG_RAW_STORE`, `SARAG_APP_ROLE`, `SARAG_RAG_ROLE`, `SARAG_READER_ROLE`, `SARAG_REPLAY_ROLE`, `SARAG_APPROVER_ROLE`, `APP_PW`, `RAG_PW`, `READER_PW`, `REPLAY_PW`, `APPROVER_PW`, `SARAG_RESTRICT_CONNECT`; riêng `approve-seal`: `SARAG_APPROVER_DATABASE_URL`, `SARAG_APPROVER_TRUSTED_KEYS`, `SARAG_APPROVER_MIN_EPOCH` (không bao giờ cấp cho job ELT) |
| Sandbox | `SARAG_FIXTURES_DIR`, `SARAG_ARTIFACT_BACKEND`, `SARAG_ARTIFACT_STORE_DIR` |

Mọi giá trị bí mật (DSN, khóa, mật khẩu) trên GCP đến từ Secret Manager vào lúc chạy, không đi vào image.

## 5. Cấu hình LLM, embedding và pipeline

- **Profile pipeline** (`src/sarag/pipeline/profiles/*.json`) gồm các phần: `chunking`, `embedding`, `retrieval` (bm25, dense, hybrid_rrf, top_k), `rerank`, `query`, `context` (`token_budget`, `max_chunks`, `dedupe`), `generation`. `config_hash` gắn vào `build_id` của mọi câu trả lời. Đổi chunking, embedding, retrieval hoặc rerank nghĩa là tạo profile mới và chạy lại ELT với `--pipeline <profile> --index-id <mới>`. Index cũ được giữ nguyên.
- **Có sẵn:** `smoke-hashing` (embedder test, 64 chiều) và `gemini-001-768-recursive`.
- **LLM của đường RAG** (`SARAG_GENERATION_PROVIDER`):
  - `test-double`: `ExtractiveTestLLM`, không gọi mạng, usage là ước lượng;
  - `gemini` và `openai`: `OpenAICompatibleLLM` (`sarag.adapters.llm`), mỗi provider có opt-in riêng.

  Thay LLM không làm đổi web, vì web chỉ thấy `usage` và `labels`. Label `LIVE_LLM` thay cho `TEST_DOUBLE` khi dùng provider thật.
- **LLM của chat trực tiếp** (`CHAT_PROVIDER=gemini`): giữ nguyên như v1.2. Gemini và OpenAI vẫn **BLOCKED** cho tới khi owner xác nhận RPM/TPM/RPD, Project ID và spend limit.

## 6. Database và migration

| Phần | Migration | Bảng chính | Role runtime |
|---|---|---|---|
| Web (`public`) | `web/netlify/database/migrations/*.sql` (4 file, áp bằng `node scripts/migrate.mjs`, ledger `web_schema_migrations`) | `users`, `saved_programmes`, `chat_threads`, `chat_messages`, `rate_counters`, `chat_leases`, `chat_budget_days`, `chat_reservations`, `chat_global_slots` | `sl_app` / `sl_synth_app` |
| RAG (`rag`) | `src/sarag/storage/migrations/0001`–`0008` (`sarag-job migrate`, ledger `rag_schema_migrations`) | `ingestion_runs`, `documents`, `document_steps`, `parsed_documents`, `chunk_sets`, `chunks`, `embedding_models`, `chunk_embeddings` (pgvector), `indexes`, `index_members`, `experiments`, `approval_revocations`, `policy_state`, `seal_approvals` | `sl_rag` (ELT ghi; lifecycle index chỉ qua hàm SECURITY DEFINER), approver (chỉ đọc revocation và ghi thêm `seal_approvals`), `sl_synth_reader` (API chỉ đọc) |

- **Database:** `scholarlens` (môi trường chính, manifest HUST PENDING) và `scholarlens_synth` (synthetic, `REVOKE CONNECT FROM PUBLIC`). Cả hai nằm chung instance `sl-dev-pg` (db-f1-micro).
- **Role:** `sarag-job bootstrap-roles` tạo role và cấp quyền. Lệnh này idempotent.

## 7. Giao diện ingestion corpus

1. **Đặt dữ liệu RAW (write-once)** dưới `raw/<corpus_label>/` của bucket artifacts, kèm manifest `raw/manifests/<corpus_label>.json`:
   ```json
   {"manifest_version": 1, "corpus_label": "<label>",
    "documents": [{"document_id": "...", "raw_key": "raw/<label>/<file>", "sha256": "<hex>",
                   "mime": "text/html|application/pdf", "admission": "ADMITTED|PENDING|REJECTED",
                   "title": "...", "url": "...", "metadata": {...}}]}
   ```
2. **Authority duyệt seal (operator, credential riêng):** `sarag-job approve-seal --manifest raw/manifests/<label>.json --allowlist raw/manifests/<label>.allowlist.json --pipeline <profile> --index-id <index>` với `SARAG_APPROVER_DATABASE_URL` (role approver) và `SARAG_APPROVER_TRUSTED_KEYS`. Lệnh kiểm chữ ký Ed25519, trusted key, digest manifest, cấu hình, binding index, epoch, cửa sổ hiệu lực và revocation, rồi ghi một dòng `rag.seal_approvals` (append-only; role ELT không ghi được). Dòng này lưu cả những gì đã xác minh: bản ghi binding, cấu hình chunking và embedding, và với mỗi tài liệu job sẽ admit thì digest, edition, MIME, object key, parser, title, URL, metadata. `rag.seal_index` chỉ seal khi có dòng này cho đúng index và binding, còn trong cửa sổ hiệu lực tại thời điểm seal (sau khi chờ khóa), và dữ liệu thật khớp với nó: JSON binding cùng các cột của index, model embedding đã đăng ký, từng chunk set thành viên (parser, chunking, một chunk set mỗi tài liệu) và row tài liệu được phục vụ (F1-A, migration `0005`; F1-D, migration `0006`). Vị trí của tài liệu được so chính xác: `raw_uri` phải bằng `<store root>/<object key đã ký>`. Store root (bucket hoặc thư mục, là cấu hình) lấy từ `manifest_uri` của run được seal, bỏ đi `manifest_key` đã ký, và phải đúng dạng `gs://<bucket>` hoặc `file:///…` (migration `0007`). Mọi lần seal, kể cả tập member rỗng, phải truyền run đã build index: run đó phải đang `RUNNING`, thuộc đúng index, có manifest digest, manifest key và cấu hình pipeline đã duyệt, nếu không thì `DENY_APPROVAL_RUN`. Seal khóa run trước mọi bước kiểm. Định danh của run (index, manifest, cấu hình, thời điểm bắt đầu) không đổi được, và run kết thúc đúng một lần (migration `0008`).
3. **Chạy ELT:** `sarag-job elt --manifest raw/manifests/<label>.json --allowlist raw/manifests/<label>.allowlist.json --pipeline <profile> --index-id <index>`. Trước mọi lần đọc bytes, tra cache parse hay ghi dòng tài liệu, job đối chiếu allowlist do owner ký (Ed25519; `SARAG_ELT_TRUSTED_KEYS`; schema `sarag-elt-allowlist-v2`) với ID, khóa đối tượng, SHA-256, MIME, edition, admission, privacy, parser và corpus label, và cả lượt chạy với manifest (khóa, SHA-256), `config_hash` của pipeline và index đích; sai bất kỳ ràng buộc nào thì tài liệu bị EXCLUDED kèm mã lý do, hoặc cả lượt bị từ chối trước khi ghi trạng thái (SEC9C-04, C1, C6). Corpus thật chỉ được duyệt từ namespace `sanitized-strict/` hoặc `sanitized-extended/`; `raw/` và class `synthetic` chỉ dành cho bytes fixture đã track (`sarag.jobs.synthetic_registry`); không có RAW fallback. Các bước sau đó, theo từng tài liệu: kiểm policy thu hồi/hết hạn → đọc có giới hạn đúng khóa → kiểm kích thước, sha256, MIME thực trên bytes vừa đọc (trước mọi cache) → import sanitized JSON (lineage, locator) hoặc parse PDF/HTML (cache chỉ dùng lại khi digest artifact khớp) → ghi dòng tài liệu → QA → chunk (theo document/edition) → embed. Cuối lượt, nếu không có lỗi và phê duyệt còn hiệu lực, index được seal cùng member set trong một transaction (C1/C3/C6). Mọi bước được ghi vào `rag.ingestion_runs`.
4. **Trỏ API sang index:** đặt `SARAG_RAG_INDEX_ID` và `SARAG_RAG_PIPELINE`.

Corpus thật, Golden Dataset và QREL không nằm trong repo này. Việc nạp corpus thật cần owner quyết định (xem checkpoint trước tích hợp corpus).

## 8. Phát triển local

1. **PostgreSQL 17 + pgvector:** chạy `pgvector/pgvector:pg17`, đặt `SARAG_TEST_RAG_ADMIN_URL`. Test Python dùng database tạm và role riêng cho từng lần chạy.
2. **Python:**
   ```
   uv sync --extra gcp
   uv run pytest
   uv run ruff check src tests
   uv run mypy src
   ```
3. **Web:**
   ```
   cd web
   npm ci
   npm test
   npx tsc --noEmit
   npm run build
   npm run test:e2e
   ```
   E2E chạy với build HUST.
4. **Stack synthetic đầu-cuối:**
   1. Build web synthetic: `node scripts/select-content-profile.mjs dev-synthetic`, sau đó `SARAG_CONTENT_PROFILE=dev-synthetic npm run build` (làm trên một bản copy, vì script sửa thư mục làm việc).
   2. Chạy `uv run sarag-api` với `SARAG_RAG_BACKEND=postgres` và `SARAG_GENERATION_PROVIDER=test-double`.
   3. Chạy `next start` với `CHAT_PROVIDER=rag`, `SARAG_RAG_PRINCIPAL` và `NEXTAUTH_URL=https://scholarlens.example`.
   4. Chạy harness: `PHASE7_BASE=http://127.0.0.1:<port> PHASE7_ORIGIN=https://scholarlens.example PHASE7_ASK=1 PHASE8_RAG=1 node scripts/phase7-functional.mjs`.

## 9. Chiến lược embedding (thiết kế, chưa triển khai)

Owner chưa chọn embedding model chính thức. Kiến trúc giữ được cả ba loại embedder và nhiều cấu hình chạy song song.

| Loại | Provider (`pipeline/embedding.py`) | Dùng cho |
|---|---|---|
| Hashing | `hashing_test` | Chỉ test và synthetic. Không có nghĩa ngữ nghĩa và không bao giờ dùng cho corpus thật |
| Local | `sentence_transformers` (`adapters/embeddings.py`, model ghim theo revision 40-hex, không tải từ mạng) | Thực nghiệm. Không tốn chi phí theo request |
| Cloud | `gemini` (ví dụ profile `gemini-001-768-recursive`) | Thực nghiệm. Tốn chi phí cho cả ingestion lẫn mỗi truy vấn |

**Nhiều cấu hình.** Mỗi cấu hình là một profile, tức một `config_hash`, và được build thành một index riêng (`--index-id`). Các bảng `rag.embedding_models` và `rag.index_members` tách vector theo model và chiều. Để thực nghiệm, chỉ cần đổi `SARAG_RAG_PIPELINE` và `SARAG_RAG_INDEX_ID`; index cũ được giữ nguyên.

**Kiểm soát chi phí khi embedding truy vấn bằng embedder cloud.** Hiện chưa có cơ chế này, nên `PgRag` từ chối mọi embedder không phải local hoặc test. Phải triển khai các bước sau trước khi bỏ chặn:
1. **Chỉ embedding bên trong một reservation.** BFF cộng hạn mức embedding vào `reserveTokens`. Assertion mang thêm claim `etok`. API chỉ gọi embedder cloud khi có `etok`, và chỉ một lần, không retry. `/api/v1/ask` (không có reservation) chỉ được dùng embedder local hoặc test.
2. **Quota riêng.** Sổ ngày riêng cho embedding, theo khóa `(day, kind='embedding', config_hash)`, cạnh `chat_budget_days`. Giới hạn bằng `CHAT_EMBED_DAILY_TOKENS`. Embedding hết quota thì trả `BUDGET_EXHAUSTED` trước khi gọi provider. Cần một migration web mới.
3. **Cache theo model và cấu hình.** Khóa là `sha256(model_id | revision | dimension | task_type | câu hỏi đã chuẩn hóa NFC)`. Có hai tầng: LRU trong process, và tùy chọn bảng `rag.query_embedding_cache` có TTL. Truy vấn trúng cache được báo `embed_usage=0`, nên không bị tính phí.
4. **Quyết toán.** API trả `usage.embedding_tokens`. BFF settle theo usage đó; nếu usage không rõ thì tính đủ phần đã giữ, như với LLM.
5. **Ingestion bằng embedder cloud.** Chỉ chạy trong ELT job, có cờ trần (ví dụ `--max-embed-tokens`) ước lượng từ manifest, và cần owner duyệt trước. Không bao giờ chạy trong đường request.

Không chạy benchmark embedding và không lập chỉ mục corpus HUST ở giai đoạn này.

## 10. Bản đồ tài liệu

| Tài liệu | Trạng thái |
|---|---|
| `docs/SCHOLARLENS_SYSTEM_ARCHITECTURE.md` (tài liệu này) | **Chính**: kiến trúc, module, env, provider, schema, ingestion, local dev |
| `docs/SCHOLARLENS_GCP_OPERATIONS_RUNBOOK.md` | **Chính**: vận hành GCP dev, deploy, rollback |
| `docs/DEPLOYMENT.md` | Chính cho Netlify và Render (v1.1/v1.2); không áp dụng cho GCP |
| `docs/CONTRACT_NOTES.md`, `docs/EXTENSION_POINTS.md`, `docs/decisions/*` | Chính cho hợp đồng V3.2 và các quyết định owner |
| `docs/review/SCHOLARLENS_GCP_ARCHITECTURE_V1.md`, `..._MODULAR_RAG_DESIGN.md`, `..._MULTI_LLM_PROVIDER_DESIGN.md`, `..._GCP_EXECUTION_PLAN.md`, `..._GCP_DEPLOYMENT_READINESS.md`, `..._GCP_IMPLEMENTATION_REPORT.md`, `GCP_DEV_SYSTEM_OPTIMIZATION_REPORT.md` | Thiết kế và kế hoạch trước triển khai (lịch sử). Phần nào mâu thuẫn với tài liệu này thì theo tài liệu này |
| `docs/review/GCP_DEV_*`, `SCHOLARLENS_PHASE7_*`, `SCHOLARLENS_*_REPORT.md`, `*_CHECKPOINT.md` | Báo cáo theo phase, là bằng chứng lịch sử, không sửa lại |
| `docs/review/gcp_dev_deploy_evidence/*` | Log và script làm bằng chứng. `phase7_gcp.ps1` là hồ sơ Phase 7; script dùng hiện tại là `scripts/gcp/scholarlens-synthetic.ps1` |
