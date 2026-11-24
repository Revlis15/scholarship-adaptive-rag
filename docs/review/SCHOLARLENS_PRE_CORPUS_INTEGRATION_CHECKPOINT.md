# ScholarLens · Checkpoint trước tích hợp corpus

24/11/2026 · Branch `deploy/gcp-dev-v1.2` (local, chưa push). Code `9e3934a`.

**Trạng thái:** `GCP_DEV_STACK_OPTIMIZED_READY_FOR_CORPUS_INTEGRATION`

Phạm vi: nền tảng (đường Chat → RAG thống nhất, tinh giản, tối ưu GCP, tài liệu) đã được triển khai và kiểm thử bằng dữ liệu synthetic cùng test double. Checkpoint này **không** có nghĩa là production-ready, **không** có live LLM PASS, và **không** nói gì về chất lượng RAG.

## Tiêu chí và bằng chứng

| Tiêu chí | Bằng chứng |
|---|---|
| Đường Chat → BFF → FastAPI → retrieval → context → generation → citation | Harness GCP `…-99687`: 31/31. Harness local ở cả hai chế độ đều đạt. 16 test Python và 6 test web mới |
| SEC-02 được bảo toàn, không tính quota hai lần, không gọi LLM ngoài kiểm soát | `rag_settled_from_usage`; sổ ngân sách ngày khớp tổng phần đã tính; endpoint trả 403 `DISPATCH_REQUIRED` khi thiếu claim |
| `/api/ask` giữ `{query}` | Các check `ask_*` đạt trên GCP |
| Tinh giản có bằng chứng | `SCHOLARLENS_SYSTEM_CONSOLIDATION_REPORT.md` |
| Tối ưu có số liệu trước và sau | `SCHOLARLENS_GCP_OPTIMIZATION_REPORT.md`: image web −44,6 %, startup web −1 s và API −2 s, request API đầu tiên từ 1149 ms còn 30–46 ms |
| Tài liệu tham chiếu chính | `docs/SCHOLARLENS_SYSTEM_ARCHITECTURE.md`, `docs/SCHOLARLENS_GCP_OPERATIONS_RUNBOOK.md` |
| Rollback | Baseline `b66e1d0` / `00001-wdn` đã được khôi phục, cả hai private (ẩn danh 403) |

## Việc phải làm trước hoặc khi nạp corpus thật (cần owner)

1. **Phê duyệt và nạp dữ liệu:**
   - phê duyệt manifest HUST (vẫn PENDING);
   - quyết định phạm vi corpus và bucket;
   - chạy ELT với profile thật vào database chính.
2. **Embedding cho truy vấn:** `PgRag` hiện chỉ nhận embedder local hoặc test. Dùng profile `gemini-001-768-recursive` thì mỗi truy vấn sẽ gọi embedding trả phí. Cần quyết định cách kiểm soát chi phí (đưa vào reservation, hoặc dùng embedder local).
3. **LLM thật:** cần RPM/TPM/RPD của Gemini, và Project ID cùng spend limit của OpenAI. Sau đó đặt `SARAG_GENERATION_PROVIDER` và kiểm thử với tối đa 2 prompt cho mỗi provider.
4. **Hiệu chỉnh cho corpus thật:**
   - thay label `SYNTHETIC_ONLY` của API;
   - tính lại `CHAT_RAG_CONTEXT_TOKENS` và `CHAT_DAILY_TOKEN_BUDGET`;
   - chuyển API sang pool kết nối.
5. **Gộp hai stack retrieval** (`domain` và `pipeline`): hoãn, xem báo cáo consolidation.
6. **IAM đang chờ quyết định:** `roles/editor` của default compute SA, `run.invoker` của `sl-web-run` trên web, `cloudsql.client` của `sl-api-run`. Ngoài ra còn việc dọn job chẩn đoán và đặt cleanup policy cho Artifact Registry.

## Chưa kiểm

- Chế độ synthetic-double trên GCP với image `9e3934a` (chỉ kiểm local).
- Các check RAG trên revision `p9-probe`: ngân sách token ngày đã cạn (56730/60000) nên không chạy lại được.
- Owner chưa nghiệm thu giao diện RAG trên trình duyệt.
- LLM thật, tải lớn, chất lượng truy hồi.
