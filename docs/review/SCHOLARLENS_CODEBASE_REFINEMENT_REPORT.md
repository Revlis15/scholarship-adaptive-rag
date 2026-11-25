# ScholarLens · Phase 9B.2: rà soát và tinh giản mã nguồn

25/11/2026 · `ScholarLens-Dev`, branch `deploy/gcp-dev-v1.2` · từ `b5107bf` tới `ed3f4fb` (local, chưa push).

## 1. Baseline (tại `b5107bf`)

| Hạng mục | Giá trị |
|---|---|
| Python `src/` | 71 file, 9.191 dòng. Lớn nhất: `domain/index/builder.py` 697, `storage/postgres.py` 521, `app/cli.py` 433, `app/http.py` 359 |
| Web `app/`, `lib/`, `scripts/` (không tính `.d.mts`) | 56 file, 6.783 dòng. Lớn nhất: `r3/controller.ts` 571, `r3/Learner.tsx` 531, `globals.css` 424, `r3/Chat.tsx` 420 |
| Test | Python 28 file, 7.254 dòng (442 test); web 29 file, 5.995 dòng (196 unit, 57 e2e) |
| Dependency trực tiếp | Python 4 runtime + extra `gcp` 2 + dev 5; web 7 runtime + 5 dev |
| Lint/type theo cấu hình dự án | ruff 0, mypy 0, `tsc` 0 |
| Kiểm mở rộng (chạy một lần, không đổi cấu hình) | `tsc --noUnusedLocals --noUnusedParameters`: 0. ruff `F,ERA,T20,BLE,C901,PIE,SIM,RET`: 14 C901, 9 BLE001, 6 T201 (xem §3) |
| Hygiene gate | **8 lỗi**: 5 lỗi có sẵn từ `c5214be`, 3 lỗi do commit evidence ở `dea77e8` |

## 2. Đã thay đổi

| Commit | Thay đổi | Lý do và bằng chứng |
|---|---|---|
| `7f15657` | Xóa `build_prompt`, `grounding_report`, `PROMPT_VERSIONS` (`pipeline/context.py`, −30 dòng) | Không còn code chạy thật nào gọi tới (quét tham chiếu: chỉ test dùng). Trùng chức năng với prompt chính thức `baseline-grounded-v1` (`domain/answer/prompt.py`) mà `generation.py` dùng. Kiểm grounding vẫn có test qua `GroundedGenerator` (`INVALID_CITATION`, `UNCITED_ANSWER`) |
| `7f15657` | Xóa export `isLocalPreview` (`web/lib/auth.ts`) | 0 tham chiếu ở source và test |
| `7f15657` | Hygiene gate cho phép đúng 5 file của profile synthetic (`web/content/dev_synthetic`); mọi file khác dưới `web/content` vẫn bị từ chối. Có test mới | Gate đã **fail trên branch này từ `c5214be`** mà không ai phát hiện (image dev bỏ qua gate). Một bản build web **production** sẽ bị chặn |
| `7f15657` | Bỏ file zip evidence và 2 file `.jsonl` khỏi Git (chuyển sang `D:\VSC\ScholarLens-Archive\gcp-dev-evidence`, có checksum) | Vi phạm luật hygiene "file data ngoài fixtures"; số liệu đã có trong báo cáo tối ưu |
| `7f15657` | `.env.example` (API, jobs) viết lại; `web/.env.example` bổ sung 6 biến | Đối chiếu tự động biến code đọc với file mẫu: API thiếu 28 biến (file mẫu còn từ M0–M1); web thiếu `SARAG_RAG_PRINCIPAL`, `CHAT_RAG_CONTEXT_TOKENS`, `SARAG_RAG_GENERATION_LABEL`, `SARAG_API_IAM_AUDIENCE`, `SARAG_DB_STATEMENT_TIMEOUT_MS`, `GEMINI_ALLOW_PREVIEW` |
| `3eee18b` | Hàm `chatBackend()` thay các regex model rải rác ở `App.tsx`, `Chat.tsx`, `Dialogs.tsx` | Một nguồn sự thật duy nhất; sửa lỗi nội dung RAG bị mô tả là "gửi tới Google Gemini" (báo cáo UI) |
| `4b66cbb`, `ed3f4fb` | README viết lại; script `scripts/release/make-submission.ps1` | README cũ mô tả trạng thái M0–M2B ("no HTTP API, no LLM, no deployment") |

**Sau thay đổi:**
- Python `src/` 71 file, 9.169 dòng (−22). Web 56 file, 6.814 dòng (+31; phần tăng là `chatBackend` và nội dung theo backend).
- Hygiene 0 lỗi. ruff, mypy, `tsc` vẫn 0.
- Python 443 pass. Web 198 unit, 57 e2e.

## 3. Đã rà soát, giữ nguyên có lý do

| Phát hiện | Quyết định |
|---|---|
| Hai stack `domain/*` và `pipeline/*` | **Giữ ranh giới.** Phần dùng chung đã được dùng chung: `pipeline` gọi `VietnameseTokenizer` và `count_tokens`/`truncate_tokens` của `domain`. Phần còn lại khác bản chất: `domain` là các stage gắn hợp đồng V3.2 (gate build, ACL, admission; được backend `fixtures`, CLI sandbox, CI smoke và Render staging dùng); `pipeline` là các port cấu hình được trên Postgres cho nghiên cứu. Gộp sẽ thay đổi hành vi đã kiểm theo hợp đồng |
| C901 (14 hàm, nặng nhất `http.create_app` 42) | `create_app` là composition root của FastAPI, mỗi nhánh là một route hoặc một cấu hình. Tách ra chỉ phân tán logic bảo mật đang được đọc liền mạch. Các hàm còn lại (chunking, quality, builder) gắn với hợp đồng và có test chi tiết. Không refactor khi chưa có lỗi thực tế |
| BLE001 (9 `except Exception`) | Đều là handler biên: ghi incident riêng rồi trả envelope đã che thông tin (`http.py`), hoặc job ghi trạng thái lỗi rồi tiếp tục. Đã có ghi chú tại chỗ |
| T201 (6 `print`) | Là output có chủ ý của `sarag-job` (log JSON lên Cloud Logging) |
| `.mjs` cùng `.d.mts` (16 file khai báo kiểu) | Giữ. Module dùng chung cho Next.js và cho test `node --test` không qua bước build; chuyển sang `.ts` sẽ cần thêm bước transpile cho test |
| Mục "chỉ test dùng" (test double như `InMemory*`, `HashingEmbedder`, `ExtractiveTestLLM`; hàm kiểm dữ liệu như `hasDocType`) | Có chủ đích: đây là test double hoặc predicate cho test dữ liệu |
| Dependency | Không có gói thừa: mọi gói đều có import thật (`httpx2` cho TestClient, `reportlab` cho script sinh fixture, `@netlify/database` cho Netlify) |
| `@ts-ignore` / `any` | Không có `@ts-ignore`. `any` còn 5 chỗ: 2 trong `.d.mts` (kiểu row của `pg`, data của account API; có `eslint-disable` kèm lý do) và 3 trong chú thích JSDoc của module `.mjs` (dữ liệu JSON chưa kiểm schema ở biên, rồi được kiểm ngay sau đó) |

## 4. Kiểm thử

- **Python:**
  - `uv run pytest`: 443 pass (PostgreSQL 17 + pgvector cục bộ);
  - ruff, ruff format, mypy: sạch;
  - hygiene: 0 lỗi.
- **Web:**
  - `npm test`: 198 pass, 0 fail, 3 skip;
  - `tsc`: sạch;
  - build HUST đạt; `test:e2e`: 57 pass, 0 fail, 1 skip.
- **Harness chức năng local, chế độ RAG, code cuối:** 31/31.
