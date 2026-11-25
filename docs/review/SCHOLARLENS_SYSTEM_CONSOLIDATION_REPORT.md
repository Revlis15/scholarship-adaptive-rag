# ScholarLens · Phase 8–9: thống nhất Chat/RAG và tinh giản codebase

24/11/2026 · Branch `deploy/gcp-dev-v1.2` · commit `9e3934a` (code) và commit tài liệu kèm theo.

## A. Đường đi Chat → RAG thống nhất

**Trước Phase 8**, có hai đường riêng:
- `/api/chat` gọi thẳng Gemini (hoặc test double) từ Next.js, không có retrieval và không có trích dẫn;
- `/api/ask` gọi FastAPI, chỉ trích xuất và không qua SEC-02.

**Sau Phase 8** (`CHAT_PROVIDER=rag`):

```
Chat UI → /api/chat (BFF: auth, session, lịch sử, SEC-02 admit → lease → reserve → dispatch → settle)
        → lib/chat/rag-provider.mjs ── assertion {sub: SARAG_RAG_PRINCIPAL, rid, tok} + IAM
        → FastAPI POST /api/v1/answer → PgRag.answer: retrieval → context
        → GroundedGenerator: prompt baseline-grounded-v1 → 1 lần gọi LLMPort → kiểm nhãn
        → {action, answer, citations, usage} → settle theo usage → UI hiển thị trích dẫn
```

| Yêu cầu | Cách đáp ứng | Bằng chứng |
|---|---|---|
| Next.js giữ UI, auth, session, account, kiểm soát truy cập | Không có logic nào trong số này chuyển sang API. API chỉ thấy principal của BFF | `route.ts`, `rag-provider.mjs` |
| FastAPI điều phối RAG | `PgRag.answer` gồm retrieval, context, generation, citation | `pg_rag.py`, `generation.py` |
| Tận dụng module có sẵn | Dùng lại `pipeline.retrieval`, `pipeline.context`, `domain.answer.prompt` (render, schema, parse, LABEL), `LLMPort`/`ExtractiveTestLLM`, `adapters.llm.configured_generation_provider`, `assertion`, `runReserved` | diff `9e3934a` |
| Giữ `/api/ask` nhận `{query}` | Không đổi. API `/api/v1/ask` luôn trích xuất, không gọi LLM | test `test_answer_endpoint_needs_a_dispatch` |
| Bảo toàn rate limit, reservation, budget, settlement | Provider chạy trong `runReserved`. Reservation được định cỡ cho phần evidence (`reserveTokens`). Settle theo `usage` mà API báo về | harness `rag_settled_from_usage`: giữ 4837, tính 2130 = usage 1944+186 |
| Không tính quota hai lần | API không có quota. Sổ ngày bằng tổng phần đã tính của các reservation | `p9_synth_state.json`: used 56730 = 2480+2492+51758 |
| Không gọi LLM ngoài cơ chế kiểm soát | `/api/v1/answer` đòi claim `rid`/`tok` do BFF ký bên trong dispatch, thiếu thì 403 `DISPATCH_REQUIRED`. Không có lần gọi repair. Prompt cộng output được ép vừa `tok`, nếu không thì 422 trước khi gọi | `test_phase8_unified_answer.py` (16 test) |
| Thay được LLM, embedding, chunking, retrieval, rerank | LLM: `SARAG_GENERATION_PROVIDER`. Các phần còn lại: profile pipeline cùng `SARAG_RAG_PIPELINE` và `SARAG_RAG_INDEX_ID`. Web không phải đổi | `SCHOLARLENS_SYSTEM_ARCHITECTURE.md` §5 |
| Kiểm thử bằng synthetic và test double | Unit, DB thật cục bộ, harness local và harness trên GCP | mục Kiểm thử |

**Giao diện**
- Câu trả lời RAG hiển thị như ANSWER/ABSTAIN, kèm danh sách nguồn và vị trí.
- Thread của tài khoản đăng nhập lưu `action` và danh sách nguồn. Khi mở lại, câu trả lời hiển thị dạng "RAG · Đã lưu" kèm nguồn.
- Dải trạng thái ghi rõ là AdaptiveRAG.

**Giới hạn đã biết**
- **Retrieval chỉ dùng câu hỏi.** Lịch sử hội thoại chỉ đi vào prompt; phạm vi chương trình mà người dùng chọn chưa truyền sang API.
- **Test double gác nhãn yếu.** `ExtractiveTestLLM` chấp nhận chỉ cần câu hỏi và evidence trùng một từ. Ví dụ câu hỏi về "Zephyr" (nguồn PENDING) vẫn được trả lời bằng đoạn "trợ cấp" từ các nguồn ADMITTED khác. Nguồn PENDING và REJECTED không bao giờ được trích, vì chúng không có trong index. Chất lượng grounding với LLM thật chưa được đánh giá.
- **`PgRag` chỉ nhận embedder local hoặc test.** Profile embedding Gemini chưa phục vụ được truy vấn online (xem checkpoint trước tích hợp corpus).

## B. Rà soát codebase: KEEP / CONSOLIDATE / ARCHIVE / REMOVE

Phương pháp: đếm tham chiếu (`git grep` theo tên file và module), xem ai import, và đối chiếu CI, Dockerfile, package.json, tài liệu.

| Thành phần | Phân loại | Bằng chứng / lý do | Thực hiện |
|---|---|---|---|
| `web/scripts/gemini-live-smoke.mjs` | **REMOVE** | 0 tham chiếu. Gọi Gemini trực tiếp, không qua SEC-02 và bộ đếm. Bị đóng gói vào image vì Dockerfile copy cả `scripts/`. `gcp-llm-smoke.mjs` (qua reservation và bộ đếm) đã thay thế | Đã xóa (`9e3934a`) |
| Chat trực tiếp và RAG riêng rẽ | **CONSOLIDATE** | Mục A | Đã làm |
| `adapters.llm.configured_generation_provider` | **CONSOLIDATE** | Trước đây ứng dụng không gọi tới. Nay là điểm cấu hình LLM duy nhất cho `/api/v1/answer` | Đã làm, docstring đã cập nhật |
| Kiểm hợp lệ câu trả lời API (`ask-client`) | **CONSOLIDATE** | `chat-client` dùng lại `validApiAnswer` thay vì viết bản thứ hai | Đã làm |
| `PgRag.ask` / `PgRag.answer` | **CONSOLIDATE** | Dùng chung `_retrieve` và `_result` | Đã làm |
| `phase7_gcp.ps1` → `scripts/gcp/scholarlens-synthetic.ps1` | **CONSOLIDATE** + **ARCHIVE** | Script mới có suffix tham số, tự chuyển traffic, startup probe 1 s, memory; hỗ trợ `-Rag`, `-Budget`. Bản Phase 7 giữ làm hồ sơ | Đã làm |
| `src/sarag/domain/{retrieval,answer}` (M2B/M3) và `src/sarag/pipeline/*` | **CONSOLIDATE (hoãn)** | Hai stack retrieval. `domain` là lõi hợp đồng V3.2, được backend `fixtures` dùng (Render staging, smoke trong `.github/workflows/ci.yml`, CLI sandbox) và có test hợp đồng. Gộp sẽ thay đổi hành vi đã được kiểm theo hợp đồng | Chưa làm. Đề xuất chuyển backend `fixtures` sang `pipeline` in-memory sau khi chốt corpus |
| `web/lib/chat/synthetic-double.mjs`, `make-dev-synthetic.mjs`, `phase7-functional.mjs` | **KEEP** | Chỉ có trong build synthetic (`select-content-profile.mjs` xóa khỏi build HUST) | — |
| `gcp-llm-smoke.mjs`, `migrate.mjs`, `smoke-api.mjs` (CI), công cụ snapshot/publication | **KEEP** | Có tham chiếu từ Dockerfile, CI, test hoặc job | — |
| `render.yaml`, `web/netlify.toml`, `@netlify/database` | **KEEP** | Netlify/Render không được thay đổi; `db.ts` dùng `@netlify/database` | — |
| Dependency Python (`pydantic`, `pdfplumber`, `fastapi`, `uvicorn`; extra `gcp`; dev `httpx2`, `reportlab`) | **KEEP** | Đều có dùng: `httpx2` cho TestClient, `reportlab` cho `scripts/generate_fixtures.py` | — |
| Dependency web | **KEEP** | 7 runtime và 5 dev, đều có dùng | — |
| Job `scholarlens-rag-check`, `scholarlens-s2s-check` | **ARCHIVE/REMOVE (đề xuất)** | Chẩn đoán một lần từ Phase 4–6. Không tốn phí khi rảnh | Không xóa. Owner quyết |
| Tài liệu thiết kế và kế hoạch trong `docs/review` | **ARCHIVE (đánh dấu)** | Đã bị `SCHOLARLENS_SYSTEM_ARCHITECTURE.md` và runbook thay thế. Không di chuyển file để giữ đường dẫn mà các báo cáo đang trỏ tới | Bản đồ tài liệu trong kiến trúc §10 |

**Cấu hình cứng hoặc phân tán đã xác định**
- **Đã gom vào tài liệu kiến trúc §4:** env web và API, profile pipeline.
- **Còn cứng, có chủ ý:**
  - account và project trong script vận hành, theo quy tắc của owner;
  - `PROVIDER_DEADLINE_MS`, `DISPATCH_*` (bất biến của SEC-02);
  - bảng giá `OPENAI_PRICES` (chỉ dùng cho smoke);
  - `LABELS` của API.
- **Ghi nhận:** principal `chat@bff.internal` xuất hiện ở cả `SARAG_RAG_PRINCIPAL` (web) và `SARAG_TESTERS` (API), và phải khớp nhau. Runbook có mục xử lý sự cố cho trường hợp lệch.

## Kiểm thử (chỉ phần liên quan đến thay đổi)

| Bộ test | Kết quả |
|---|---|
| Python (`uv run pytest`, gồm PostgreSQL 17 + pgvector cục bộ) | 442 pass (16 test mới cho Phase 8, cộng phần DB của `test_phase7_synthetic`) |
| ruff, ruff format, mypy (src) | Sạch |
| Web unit (`npm test`) | 196 pass, 0 fail, 3 skip (6 test mới trong `phase8.test.mjs`; `gcp.test.mjs` cập nhật theo CMD standalone) |
| `tsc --noEmit` | Sạch |
| Build HUST và e2e HUST | Build đạt; 57 pass, 0 fail, 1 skip |
| Harness local, chế độ RAG (web standalone + FastAPI + PG local) | 31/31 |
| Harness local, chế độ synthetic-double (hồi quy) | 30/30 (không chạy budget) |
| Harness GCP, chế độ RAG, `scholarlens-synth-functional-99687` | **31/31** |
| Harness GCP, chế độ RAG + budget, `…-98zcq` | 28/32: 4 check RAG nhận `BUDGET_EXHAUSTED` vì sổ ngày đã đầy (56730/60000); `budget_exhausted` và `nothing_held` đạt. Đây là hành vi đúng, nhưng cũng có nghĩa là các check RAG **không** được chạy lại đầy đủ trên revision `p9-probe` |

Chưa kiểm:
- chế độ synthetic-double trên GCP với image `9e3934a` (chỉ kiểm ở local);
- LLM thật (Gemini/OpenAI vẫn BLOCKED);
- trình duyệt thật trên đường RAG (owner chưa nghiệm thu giao diện RAG).
