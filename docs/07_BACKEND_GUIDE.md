# 07. Hướng dẫn backend

Sơ đồ: [`diagrams/backend-architecture.mmd`](diagrams/backend-architecture.mmd), [`diagrams/class-diagram.mmd`](diagrams/class-diagram.mmd). Python 3.12, FastAPI, Pydantic, psycopg.

## Điểm vào

| Lệnh | Mã | Dùng cho |
|---|---|---|
| `sarag-api` | `src/sarag/app/http.py` `main` | Dịch vụ HTTP |
| `sarag` | `src/sarag/app/cli.py` | Sandbox với fixture tổng hợp |
| `sarag-job` | `src/sarag/jobs/cli.py` `main` | Migration, vai trò database, dựng index |

## Khởi động API

`create_app` đọc `ApiSettings.from_env`. Mặc định `SARAG_DEMO_ENABLED=false`: chỉ có health và ready. Khi bật, cần khóa assertion và danh sách principal, nếu thiếu thì dừng ngay.

Hai backend:

- `fixtures`: tài liệu tổng hợp trong bộ nhớ, không cần database. Dùng cho CI và học mã.
- `postgres`: index đã niêm phong. Sản phẩm dùng chế độ này. `/ready` chỉ trả 200 khi index đã mở và BGE-M3 đã nạp.

## `PgRag`: trung tâm của sản phẩm

`src/sarag/app/pg_rag.py`, phương thức `answer`:

1. `_decide` gọi `resolve` và `check_premise` trong `product_scope.py`. Chương trình không tồn tại, sai quốc gia hoặc sai loại chương trình thì dừng, không gọi model. Câu hỏi nêu sai năm chỉ tạo ghi chú `CYCLE_YEAR` hiện cùng câu trả lời; model vẫn được gọi.
2. `_retrieve` chạy `Retriever` trên các tài liệu trong phạm vi, rồi `assemble_context_batch`.
3. `_authorize` kiểm mọi đoạn và mọi nguồn của lịch sử còn được phép.
4. `_fit_history` giữ các lượt cũ còn hợp lệ và đúng phạm vi.
5. `generator.generate` gọi model một lần.
6. `_still_allowed` kiểm quyền lần cuối, rồi `_result` gắn trích dẫn.

## Sinh câu trả lời

| Thành phần | Vai trò |
|---|---|
| `domain/answer/prompt.py` | `SYSTEM_PROMPT`, `RESPONSE_SCHEMA`, `parse` |
| `app/generation.py` `render` | Ghép lịch sử, bằng chứng đã escape và câu hỏi |
| `domain/answer/llm.py` `LLMPort` | Giao diện chung của mọi model |
| `adapters/llm.py` | `OpenAIResponsesLLM`, `OpenAICompatibleLLM` |
| `app/llm_budget.py` | `PgSpendLedger` giữ trần USD, `FallbackLLM` chuyển Gemini |
| `app/citation_support.py` | Chọn đoạn trích, gắn nhãn khi câu trả lời thiếu |

Ba cách từ chối đầu ra của model, không có bước sửa:

- JSON sai cấu trúc: lỗi 502 `OUTPUT_SCHEMA_INVALID`.
- Câu trả lời không có nhãn: ABSTAIN, `UNCITED_ANSWER`.
- Nhãn không có trong context, ví dụ `[E9]`: ABSTAIN, `INVALID_CITATION`.

## Bảo mật

| Biện pháp | Mã |
|---|---|
| Assertion HS256, so sánh thời gian hằng | `app/auth.py` `AssertionVerifier` |
| Dùng một lần, bền qua restart | `app/replay.py` `PgReplayStore` |
| Đích mạng cố định, cấm redirect | `adapters/egress.py` |
| Role chỉ đọc cho index | `storage/postgres.py` `bootstrap_runtime_roles` |
| Lỗi công khai không lộ chi tiết | `app/errors.py`, `contracts/errors.py` |

## Sandbox

`app/bootstrap.py` dựng một hệ thống nhỏ từ `fixtures/synthetic`: sổ nguồn, parser, index BM25 và vector, câu trả lời trích xuất. Nó dùng `domain/`, không dùng `PgRag`. Kết quả luôn mang nhãn `SYNTHETIC_ONLY`, `NON_BENCHMARK`.
