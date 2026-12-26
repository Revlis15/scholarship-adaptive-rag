# 04. Lộ trình học mã nguồn

18 chặng, mỗi chặng 30–90 phút. Mức ưu tiên của file (P0 đọc trước) ở [bản đồ mã nguồn](03_CODEBASE_MAP.md). Nếu chỉ có một ngày: chặng 1, 2, 5, 8, 9, 10, 14, 16.

Đường dẫn bắt đầu bằng `web/`, `src/` hoặc `research/` tính từ thư mục gốc.

### 1. Bức tranh chung
- **Mục tiêu:** nói được dự án làm gì trong một phút, và vì sao sản phẩm khác nghiên cứu.
- **Đọc:** `README.md` → [01](01_PROJECT_OVERVIEW.md) → [19](19_GLOSSARY.md).
- **Tự hỏi:** Điểm GAS 0,49 mô tả hệ thống nào? Sản phẩm dùng model nào?
- **Kết quả:** vẽ lại bảng "Hai phần tách biệt".

### 2. Chạy trên máy
- **Cần trước:** Git, uv, Node 22.
- **Đọc và làm:** [14](14_INSTALLATION_AND_SETUP.md), `scripts/setup.ps1`, `scripts/start-local.ps1`.
- **Tự hỏi:** Phần nào trong bản chạy thử là giả lập?
- **Kết quả:** mở được Khám phá và gửi một câu hỏi mẫu.

### 3. Kiến trúc
- **Đọc:** [02](02_SYSTEM_ARCHITECTURE.md), `docs/diagrams/system-architecture.mmd`.
- **Tự hỏi:** Vì sao tách web và API? API key nằm ở đâu?
- **Kết quả:** vẽ lại sơ đồ và chỉ ra ranh giới tin cậy.

### 4. Khung giao diện
- **Đọc:** `web/app/page.tsx` → `web/app/r3/App.tsx` → `web/app/r3/Shell.tsx`.
- **Hàm chính:** `Page`, `R3App`, `Sidebar`.
- **Tự hỏi:** Dữ liệu nào được lọc ở server trước khi xuống trình duyệt?
- **Kết quả:** thêm được một dòng chữ vào thanh bên và thấy nó.

### 5. Trạng thái và sự kiện
- **Đọc:** `web/app/r3/controller.ts`, `web/lib/r3/model.ts`.
- **Hàm chính:** `Controller.apply`, `send`, `ask`, `createModel`.
- **Tự hỏi:** Bấm một chương trình thì những hàm nào chạy? Vì sao phải hủy request cũ?
- **Kết quả:** theo được một cú bấm từ HTML tới hàm.

### 6. Khám phá và dữ liệu công khai
- **Đọc:** `web/app/r3/Learner.tsx` → `web/lib/r3/snapshot.ts` → `web/lib/r3/publication.mjs`.
- **Hàm chính:** `Explore`, `Detail`, `loadSnapshot`, `publicProjection`.
- **Tự hỏi:** Một trường chưa được duyệt thì đi đâu?
- **Kết quả:** giải thích được cổng công bố.

### 7. Đăng nhập và lưu trữ
- **Đọc:** `web/lib/auth.ts` → `web/lib/server/store.mjs` → migration đầu tiên của web.
- **Hàm chính:** `currentViewer`, `upsertGoogleUser`, `saveTurn`.
- **Tự hỏi:** Tài khoản bị xóa thì cookie cũ còn dùng được không?
- **Kết quả:** vẽ được quan hệ giữa bốn bảng.

### 8. Route chat
- **Cần trước:** chặng 5, 7.
- **Đọc:** `web/app/api/chat/route.ts` → `web/lib/server/ratelimit.mjs` → `web/lib/server/dispatch.mjs`.
- **Hàm chính:** `POST`, `admit`, `reserveBudget`, `runReserved`, `settleBudget`.
- **Tự hỏi:** Vì sao giữ chỗ trước khi gọi? Timeout thì tính bao nhiêu token?
- **Kết quả:** kể đúng thứ tự các bước mà không nhìn mã.

### 9. Từ web sang API
- **Đọc:** `web/lib/chat/rag-provider.mjs` → `web/lib/assertion.mjs` → `src/sarag/app/auth.py` → `src/sarag/app/http.py` → `src/sarag/app/replay.py`.
- **Tự hỏi:** Kẻ gian bắt được assertion thì làm được gì?
- **Kết quả:** giải thích ba lỗi 409.

### 10. Trả lời một câu hỏi
- **Đọc:** `src/sarag/app/pg_rag.py` → `src/sarag/pipeline/retrieval.py` → `src/sarag/pipeline/context.py` → `src/sarag/app/generation.py` → `src/sarag/domain/answer/prompt.py`.
- **Hàm chính:** `PgRag.answer`, `Retriever.retrieve`, `assemble_context`, `GroundedGenerator.generate`, `parse`.
- **Tự hỏi:** Hệ thống từ chối ở những điểm nào? Model bịa nhãn `[E9]` thì sao?
- **Kết quả:** viết lại luồng F1 trên giấy.

### 11. Phạm vi và trích dẫn
- **Đọc:** `src/sarag/app/product_scope.py`, `src/sarag/app/citation_support.py`, `web/lib/r3/evidence.mjs`.
- **Tự hỏi:** "Học bổng ở Đức" khi danh mục không có Đức thì trả gì?
- **Kết quả:** nêu được một trường hợp quy tắc có thể bỏ sót.

### 12. Model và chi phí
- **Đọc:** `src/sarag/domain/answer/llm.py` → `src/sarag/adapters/llm.py` → `src/sarag/app/llm_budget.py`.
- **Tự hỏi:** Chạm trần USD thì ai trả lời? Sổ chi tiêu hỏng thì sao?
- **Kết quả:** phân biệt trần token của web và trần USD của API.

### 13. Dựng index
- **Đọc:** `src/sarag/jobs/elt.py` → `src/sarag/jobs/admission.py` → `src/sarag/pipeline/chunkers.py` → `src/sarag/storage/postgres.py`.
- **Tự hỏi:** Sửa một byte của tài liệu đã duyệt thì job làm gì?
- **Kết quả:** giải thích "niêm phong".

### 14. Thuật toán
- **Đọc:** [09](09_ALGORITHM_GUIDE.md), rồi `research/stage_f/adaptive/pipeline.py` (99 dòng).
- **Tự hỏi:** Tính tay BM25 và RRF cho ví dụ trong tài liệu.
- **Kết quả:** viết được công thức GAS và quy tắc Adaptive từ trí nhớ.

### 15. Dữ liệu
- **Đọc:** [10](10_DATASET_GUIDE.md), `web/content/hust_r3/data.json`.
- **Tự hỏi:** 150 câu thành 139 câu như thế nào?
- **Kết quả:** phân biệt bốn tập dữ liệu.

### 16. Đánh giá và thống kê
- **Đọc:** [11](11_EVALUATION_GUIDE.md) → `research/experiment_scripts/stage_c/execution/stagec_gas.py` → `research/stage_f/scripts/analyze_fg.py` → `research/stage_g/scripts/analyze_g.py`.
- **Tự hỏi:** Vì sao H1 chưa xác lập dù khoảng tin cậy không chứa 0?
- **Kết quả:** trình bày bảng kết quả mà không nói quá.

### 17. Kiểm thử
- **Đọc:** [16](16_TESTING_GUIDE.md), `tests/test_phase8_unified_answer.py`, `web/tests/phase8.test.mjs`.
- **Làm:** `scripts/verify-local.ps1`.
- **Kết quả:** sửa hỏng một hằng số, thấy test đỏ, rồi hoàn lại.

### 18. Bảo vệ
- **Đọc:** [17](17_THESIS_CODE_MAPPING.md), [18](18_KNOWN_LIMITATIONS.md).
- **Tự hỏi:** Ba điểm yếu lớn nhất là gì, và bạn nói về chúng thế nào?
- **Kết quả:** mở đúng file cho bất kỳ bảng nào ở Chương 4 và 5.
