# ScholarLens

**Hệ thống hỗ trợ sinh viên Đại học Bách khoa Hà Nội tra cứu học bổng và chương trình trao đổi quốc tế.**

Prototype học thuật, không phải dịch vụ chính thức của HUST.

## Chức năng và phạm vi

- Khám phá, lọc, chi tiết: snapshot metadata HUST đã lọc, không truy vấn corpus trực tiếp.
- Backend Python 3.12/FastAPI/Pydantic: đọc PDF/HTML (pdfplumber/pypdfium2), QA, chunking, provenance, index.
- Baseline cố định BM25 + dense + RRF; context, prompt, LLM adapter và kiểm tra citation có code.
- HTTP staging dùng synthetic fixtures và test doubles. Smoke không phải benchmark ngữ nghĩa.
- Frontend Next.js 16/React 19/TypeScript, NextAuth; Gemini chat riêng, chưa phải RAG xác minh trên HUST. Có code PostgreSQL cho tài khoản, chương trình đã lưu, lịch sử hội thoại.
- Corpus loader và evaluation có code, không kèm corpus/Gold riêng. Chưa xác nhận end-to-end corpus thật → retrieval → LLM thật → frontend. Reranking/Adaptive RAG là hướng phát triển.

## Cấu trúc

`web/`: frontend/BFF; `src/sarag/`: backend/RAG; `tests/`: backend tests; `scripts/`: ingestion/thí nghiệm; `fixtures/synthetic/`: fixtures; `docs/`: quyết định, triển khai và nghiên cứu. Giữ cấu trúc package để bảo toàn import và CI.

## Backend

Cần Python 3.12 và uv. Chạy tại root:

```sh
uv sync --locked
uv run sarag verify-fixtures
uv run sarag ask-sandbox "Hồ sơ cần nộp gồm những gì?" --embedder test-hashing --llm test-extractive
uv run sarag-api
```

API có `/healthz`, `/readyz`. Demo hỏi đáp cần `SARAG_DEMO_ENABLED=true`, `SARAG_API_ASSERTION_KEY` (ít nhất 32 byte ngẫu nhiên), `SARAG_TESTERS`. Cấu hình qua shell hoặc nền tảng triển khai; không giả định `.env` tự nạp. Xem `.env.example`, `docs/DEPLOYMENT.md` và `src/sarag/app/http.py`.

## Frontend

Cần Node >=20.9. Trong `web/`:

```sh
npm ci
npm run dev
```

Tạo `.env.local` từ `.env.example`, không commit giá trị thật. `SARAG_LOCAL_PREVIEW=1` cho preview local. Luồng staging dùng `SARAG_API_URL`, assertion key khớp backend và Google OAuth theo file mẫu. `CHAT_PROVIDER=gemini` chọn `/api/chat`, cần `GEMINI_API_KEY`, `GEMINI_MODEL`; để trống CHAT_PROVIDER để dùng `/api/ask` synthetic.

Account store cần `SARAG_DATABASE_URL` hoặc Netlify Database. Với database PostgreSQL mới, áp dụng SQL `web/netlify/database/migrations/20261106120000_v1_2_user_data.sql` bằng công cụ PostgreSQL. Kiểm tra và sao lưu trước khi áp dụng lên database có dữ liệu. Thiếu store, chức năng lưu báo không khả dụng. Gemini/OAuth/database thật cần cấu hình và kiểm chứng riêng.

## Kiểm thử

```sh
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
uv run python scripts/check_repo_hygiene.py
cd web
npm run typecheck
npm test
npm run build
npm run test:e2e
```

Không có script frontend lint riêng. Tests corpus skip khi dataset riêng vắng mặt; tests provider giả không chứng minh dịch vụ production hoạt động.

## Nghiên cứu và dữ liệu

`uv run python scripts/run_baseline_experiment.py --help` mô tả dataset, E0/E1/E2, embedding và giới hạn request/token/chi phí. Corpus và Gold phải được cấp riêng với quyền sử dụng; không gửi ra provider khi chưa được phép. Adapter embedding thật tùy chọn có hướng dẫn trong `docs/development/LEGACY_README.md`. Baseline không cấu hình vector database.

Không commit secret, dữ liệu cá nhân, raw corpus, Gold/qrels hoặc build artifacts. Metadata ngoại lệ HUST phải khớp manifest, SHA-256, digest và quyết định phê duyệt. CI chạy hygiene và gitleaks. Đánh giá BM25-only, dense-only và hybrid trên cùng corpus/qrels trước khi thêm reranking hoặc Adaptive RAG.
