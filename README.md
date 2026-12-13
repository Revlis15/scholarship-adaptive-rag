# ScholarLens (scholarship-adaptive-rag)

Đồ án tốt nghiệp ĐHBK Hà Nội 2026: trợ lý tra cứu học bổng và chương trình trao đổi quốc tế cho sinh
viên HUST, dựa trên Adaptive RAG. Gồm web Next.js (giao diện, đăng nhập Google, BFF) và dịch vụ
FastAPI (retrieval, context, generation, citation) trên PostgreSQL + pgvector, triển khai thử trên
Google Cloud (GCP dev).

> **Trạng thái:** release candidate của nền tảng, đã kiểm thử bằng dữ liệu tổng hợp (synthetic) và
> mô hình thử nghiệm (test double). **Chưa** production-ready, **chưa** tích hợp corpus HUST thật,
> **chưa** gọi LLM thật (Gemini/OpenAI đang chờ điều kiện), và manifest công bố dữ liệu HUST vẫn
> `PENDING_OWNER_PUBLICATION_APPROVAL`. Chi tiết:
> `docs/review/SCHOLARLENS_RELEASE_READINESS_CHECKPOINT.md` (chỉ có trong repository, không có trong bản Submission).

## Tài liệu tham chiếu chính

| Tài liệu | Nội dung |
|---|---|
| [`docs/SCHOLARLENS_SYSTEM_ARCHITECTURE.md`](docs/SCHOLARLENS_SYSTEM_ARCHITECTURE.md) | Kiến trúc, cấu trúc module, đường đi Chat → RAG, biến môi trường, cấu hình LLM/embedding/pipeline, schema và migration, giao diện ingestion corpus, chiến lược embedding |
| [`docs/SCHOLARLENS_GCP_OPERATIONS_RUNBOOK.md`](docs/SCHOLARLENS_GCP_OPERATIONS_RUNBOOK.md) | Vận hành GCP dev: tài nguyên, triển khai, kiểm thử, rollback, IAM |
| [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) | Triển khai Netlify (web) và Render (API staging) |
| [`docs/CONTRACT_NOTES.md`](docs/CONTRACT_NOTES.md), [`docs/EXTENSION_POINTS.md`](docs/EXTENSION_POINTS.md), [`docs/decisions/`](docs/decisions/) | Hợp đồng V3.2, điểm mở rộng, quyết định của owner |

## Cấu trúc repository

```
web/                 Next.js 16: app/ (giao diện R3, route API/BFF), lib/ (chat, server, r3), scripts/,
                     tests/, content/ (snapshot metadata), publication/ (manifest công bố), Dockerfile
src/sarag/
  app/               FastAPI (http.py), xác thực BFF (auth.py), RAG Postgres (pg_rag.py),
                     generation (generation.py), CLI sandbox
  pipeline/          pipeline cấu hình được: chunking, embedding, retrieval (BM25/dense/RRF/rerank),
                     context; profiles/*.json
  domain/            lõi hợp đồng V3.2 (M0–M3): source, knowledge, index, retrieval, answer
  storage/           PostgreSQL/pgvector, migrations/*.sql, runtime roles
  jobs/              sarag-job: migrate, bootstrap-roles, elt
  adapters/          parser HTML/PDF, blob store (local/GCS), LLM OpenAI-compatible, embedder local
tests/               pytest (Python); web/tests: node --test (unit, e2e)
fixtures/            fixture synthetic (M1–M3) và dev_synthetic (RAW HTML + ELT manifest)
scripts/             hygiene gate, sinh fixture, gcp/ (triển khai), release/ (Submission Candidate)
Dockerfile           image API + job;  web/Dockerfile: image web (standalone)
```

## Chạy local

Yêu cầu: Python 3.12 + [uv](https://docs.astral.sh/uv/), Node.js 22, Docker (cho PostgreSQL test).

```bash
# Python (API, jobs, pipeline)
uv sync --locked --extra gcp
uv run pytest                      # test cần DB sẽ skip nếu thiếu SARAG_TEST_RAG_ADMIN_URL
uv run ruff check src tests scripts && uv run ruff format --check src tests scripts && uv run mypy src
uv run python scripts/check_repo_hygiene.py

# PostgreSQL 17 + pgvector cho test tích hợp
docker run -d --name sl-pgvector-test -e POSTGRES_USER=sltest -e POSTGRES_PASSWORD=<local> \
  -e POSTGRES_DB=scholarlens_test -p 127.0.0.1:55433:5432 pgvector/pgvector:pg17
export SARAG_TEST_RAG_ADMIN_URL=postgresql://sltest:<local>@127.0.0.1:55433/scholarlens_test

# Web
cd web && npm ci
npm test && npx tsc --noEmit -p .
npm run build && npm run test:e2e   # e2e chạy trên build HUST (manifest PENDING: trang rỗng có chủ đích)
```

### Regression harness synthetic trên Windows x64

Dùng checkout sạch với CPython 3.12, không nạp cấu hình operator hoặc thông tin truy cập cloud.
Chạy từ thư mục gốc sau khi đồng bộ môi trường app theo lock ở trên.
Các lệnh PowerShell sau dùng thư mục dependency riêng cho test, không thay pin của runtime mô hình.
Không đặt biến đường dẫn projection, checkpoint, tokenizer hoặc biến xuất evidence của thí nghiệm.

```powershell
$python = (Resolve-Path .venv/Scripts/python.exe).Path
$deps = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
uv pip install --python $python --target $deps --require-hashes --no-deps -r env/harness-test-windows.txt
if ($LASTEXITCODE) { throw "Harness dependency installation failed" }
$previous = $env:PYTHONPATH
$env:PYTHONPATH = "$deps;$PWD/src"
Push-Location research/stage_a_harness
try {
    & $python -B -m unittest discover -s tests
    if ($LASTEXITCODE) { throw "Harness regression failed" }
    & $python -B -O -m unittest discover -s tests -p test_runtime_integrity.py
    if ($LASTEXITCODE) { throw "Optimized-mode integrity checks failed" }
} finally {
    Pop-Location
    $env:PYTHONPATH = $previous
}
```

Chỉ khi cập nhật lock test có chủ đích, chạy
`uv pip compile --python .venv/Scripts/python.exe --generate-hashes --no-header --no-annotate env/harness-test-windows.in -o env/harness-test-windows.txt`.
Kiểm tra diff và chạy lại regression. Không dùng lock test để build image nghiên cứu.

Biến môi trường: `.env.example` (API, jobs) và `web/.env.example` (web). Không commit giá trị thật.

**Stack synthetic đầu-cuối** (web → BFF → FastAPI → RAG trên PostgreSQL, dữ liệu hư cấu): làm theo
`docs/SCHOLARLENS_SYSTEM_ARCHITECTURE.md` §8. Có ba công cụ kiểm thử thủ công:
- `web/scripts/phase7-functional.mjs`: harness chức năng;
- `web/tests/ui-survey.mjs`: ảnh chụp và kiểm accessibility ở 6 viewport;
- `web/tests/perf-probe.mjs`: đo hiệu năng frontend.

## Workflow nghiên cứu (Adaptive RAG)

1. Mỗi cấu hình là một profile trong `src/sarag/pipeline/profiles/`, quy định chunking, embedding,
   retrieval, rerank, query, context và generation. `config_hash` của profile gắn vào `build_id` của
   mọi câu trả lời.
2. Lập chỉ mục: `sarag-job elt --manifest raw/manifests/<label>.json --allowlist
   raw/manifests/<label>.allowlist.json --pipeline <profile> --index-id <index>`. Job chỉ đọc tài
   liệu mà allowlist do owner ký (Ed25519, `sarag-job keygen` / `sign-allowlist`) phê duyệt đúng
   ID, khóa đối tượng, SHA-256, MIME, edition, admission, privacy và parser; khóa công khai nằm
   trong `SARAG_ELT_TRUSTED_KEYS` (SEC9C-04). Allowlist (`sarag-elt-allowlist-v2`) còn ràng buộc
   đúng manifest (khóa và SHA-256), `config_hash` của pipeline và index đích. Index chỉ được seal
   khi lượt chạy không lỗi; sau đó member set bất biến, không append được (C1). Thu hồi phê duyệt
   bằng `sarag-job revoke`, có hiệu lực ở lần kiểm tiếp theo của job và của API (C6). Tài liệu
   sanitized JSON (`application/json`, profile `synthetic-json-v1`) được nhập trực tiếp, giữ
   nguyên locator block/cell/page/bbox (C3).
3. Trỏ API sang index bằng `SARAG_RAG_PIPELINE` và `SARAG_RAG_INDEX_ID`. Chọn LLM bằng
   `SARAG_GENERATION_PROVIDER` (`test-double` | `gemini` | `openai`, mỗi provider có opt-in riêng).
   Endpoint sinh câu trả lời cần `SARAG_REPLAY_DATABASE_URL` (C2). Index không phải synthetic (xác
   định theo bytes fixture) chỉ được phục vụ với `SARAG_RAG_PUBLICATION_APPROVED_INDEX=<index>@<identity>`.
4. Thông tin thực nghiệm được ghi vào `rag.experiments` (`src/sarag/pipeline/experiments.py`).
   Đánh giá (E0/E1/E2) là việc của giai đoạn sau.

Lõi hợp đồng M0–M3 vẫn chạy được qua CLI sandbox (chỉ dữ liệu synthetic, NON_BENCHMARK):

```bash
uv run sarag verify-fixtures
uv run sarag ingest t06_table_ok --chunk
uv run sarag index-sandbox
uv run sarag search-sandbox --embedder test-hashing
uv run sarag ask-sandbox "Hồ sơ cần nộp gồm những gì?" --embedder test-hashing --llm test-extractive
```

**Embedder local (tùy chọn, không chạy trong CI):**
- Môi trường ghim trong `env/local-model-requirements-{windows,linux}.txt`.
- Revision của model phải là commit 40 ký tự hex, và nạp offline.
- Embedder hashing chỉ là test double, không mang nghĩa ngữ nghĩa.
- Model embedding chính thức chưa được chọn. Chiến lược nằm ở kiến trúc §9.

## Tích hợp corpus

Giao diện ingestion (manifest RAW, admission, ELT, index) nằm ở kiến trúc §7. Corpus thật, Golden
Dataset và QREL được quản lý **ngoài** repository này. Việc tích hợp cần owner phê duyệt manifest
công bố HUST và chọn embedding model.

## Triển khai

- **GCP dev:** `scripts/gcp/scholarlens-default.ps1` (bản mặc định, HUST-pending) và
  `scripts/gcp/scholarlens-synthetic.ps1` (môi trường synthetic). Xem runbook.
- **Netlify/Render:** `docs/DEPLOYMENT.md`.

## Submission Candidate

`scripts/release/make-submission.ps1 -Commit <sha> -Out <thư mục>` sinh một bản mã nguồn sạch từ một
commit đã nghiệm thu, kèm `RELEASE.json` và `SHA256SUMS.txt`. Bản này không có lịch sử Git, không
có `docs/review` (báo cáo nội bộ và evidence), dependency, cache hay secret.

- **Snapshot HUST:** mặc định không đưa vào gói, vì manifest công bố vẫn PENDING. Gói chuyển sang hồ sơ
  fixture `dev-synthetic` bằng chính `web/scripts/select-content-profile.mjs`; hồ sơ này bị từ chối trong
  mọi bản build triển khai, nên publication gate không bị vượt qua. `-IncludeHustSnapshot` giữ snapshot
  (quyết định của owner). Trong gói, `npm run test:fixture` chạy các test không cần snapshot HUST.
- **Dữ liệu cá nhân và máy local:** địa chỉ Gmail, số project GCP và đường dẫn máy local được thay bằng
  placeholder; còn sót thì script dừng. `SUBMISSION_NOTES.md` ghi lại mọi biến đổi.
- **Script GCP** (`scripts/gcp/*.ps1`) đọc tài khoản, project, số project và OAuth client ID từ
  `scripts/gcp/config.local.ps1` (git-ignored, mẫu ở `config.example.ps1`) hoặc biến môi trường.

## Quy tắc dữ liệu

- Chỉ commit fixture synthetic do script sinh ra.
- Không commit API key, `.env`, dữ liệu cá nhân, Golden/QREL hay file corpus RAW.
- `scripts/check_repo_hygiene.py` (CI và deploy gate) và gitleaks thực thi các quy tắc này.
- Dữ liệu synthetic (`[SYNTHETIC]`, `SYN-*`) chỉ dùng để kiểm thử, không phải thông tin học bổng thật.
