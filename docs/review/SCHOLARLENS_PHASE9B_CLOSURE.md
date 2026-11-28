# ScholarLens · Phase 9B: đóng các finding và bàn giao cho review độc lập

28/11/2026 · branch `deploy/gcp-dev-v1.2` (local, chưa push).
- **Commit candidate (code): `b33e422f7ca258e12d0a60f90a46ce4011633a09` (`b33e422`).** Tài liệu bàn giao nằm ở commit ngay sau nó.
- Trạng thái: `PHASE9B_CLOSED_PENDING_OWNER_UI_ACCEPTANCE_AND_INDEPENDENT_REVIEW`.

Lượt review trước (`SCHOLARLENS_PHASE9B_INDEPENDENT_REVIEW.md`) là **self-review**. Tài liệu này không phải review độc lập. Gate review độc lập dành cho Codex, theo `CODEX_PHASE9B_INDEPENDENT_REVIEW_HANDOFF.md`.

## 1. Trạng thái finding

| ID | Quyết định của owner | Trạng thái | Thay đổi | Kiểm chứng |
|---|---|---|---|---|
| F-01 | Sửa | **FIXED** | RAG và r3:<br>- dòng chọn, ô chọn, vùng `aria-label`, dòng phạm vi của lượt, gợi ý và trang Chi tiết dùng "Chương trình tham chiếu";<br>- luôn hiện dòng "AI vẫn tra cứu toàn bộ dữ liệu đã lập chỉ mục.";<br>- mặc định "Chưa chọn".<br>Gemini và synthetic (hai backend nhận ngữ cảnh chương trình) giữ "Phạm vi". Không thêm lọc theo chương trình | Unit `F-01` (`r3-tables.test.mjs`); probe trên trang thật; Chi tiết → Chat 0 request, 0 lượt |
| F-02 | Bắt buộc sửa | **FIXED** | Xem mục 2 | 6 test API (Python), 4 test BFF (web), một kiểm tích hợp lệch cấu hình trên stack local |
| F-03 | Sửa | **FIXED** | "Tối đa sáu tin nhắn gần nhất, mỗi tin nhắn tối đa 1.500 ký tự." cho RAG và Gemini | Unit kiểm câu chữ; không còn "sáu lượt" |
| F-04 | Sửa | **FIXED** | Gate link sâu tự hiện lại màn do server render sau 3 giây. Thông báo "Trang chưa tải xong…" kèm liên kết tải lại xuất hiện sau 6 giây (ngay lập tức khi tắt JavaScript), ẩn khi app mount. Không đổi CSP | Probe: link sâu bình thường, bundle bị chặn (có và không giảm chuyển động), hydration chậm 5 giây, route lạ, không JS, route chat khi bundle bị chặn. CLS link sâu 0,0008 |
| F-05 | Chấp nhận | **ACCEPTED** | Không đổi | Khảo sát: 0 tràn ngang, 0 control bị che |
| F-06 | Chấp nhận có điều kiện | **ACCEPTED_WITH_CONDITIONS** | Repository giữ nội bộ, không push, không rewrite lịch sử. Gói ứng viên không chứa email vận hành, số project, OAuth client ID, IP Cloud SQL, đường dẫn local, và nay cả project ID thật | Kiểm dư lượng trong script và gitleaks trên gói |
| G-01 | Xử lý | **FIXED** | Script đóng gói kiểm mọi địa chỉ email, ở mọi tên miền: chỉ cho phép miền ví dụ (`example.*`, `.invalid`, `.test`, `bff.internal`) và 3 fixture khai báo rõ. Kiểm thêm mọi IPv4 công khai: chỉ cho phép dải tài liệu, dải nội bộ và 5 fixture test. Bỏ qua file nhị phân và file version lock. Chỉ báo tên file và số lần trùng | Gói thử đạt; lần chạy đầu bắt được (rồi khai báo) fixture `tester@example.com.evil`, `7.7.7.7` |
| G-02 | Xử lý | **FIXED** | Thiếu snapshot thì `check-r3-metadata.mjs` dừng với lời giải thích và hướng dẫn dùng hồ sơ synthetic. Vẫn fail-closed | Build mặc định trong gói: exit 1 với thông báo rõ |
| G-06 | Xử lý | **FIXED** | Chú giải trong Trợ giúp (ANSWER, ABSTAIN, E1/E2) theo dữ liệu của bản build. Bản không phải synthetic nói "các nguồn đã lập chỉ mục" và chỉ người dùng xem nhãn trên từng câu trả lời | tsc, unit |
| G-03, G-04, G-05 | Ghi nhận | Không đổi | — | — |

Thêm (phát hiện trong lượt này): chữ "Chương trình tham chiếu" dài hơn làm dòng phạm vi vỡ bố cục trên mobile, và đẩy ô nhập khỏi màn hình ở 360×420. Đã sửa: nhãn nằm một hàng riêng, nút không xuống dòng, dòng gợi ý ẩn khi chiều cao dưới 520 px (nhãn vẫn còn). Xác nhận bằng khảo sát cuối.

## 2. F-02: xác minh provider giữa BFF và FastAPI

| Lớp | Cơ chế |
|---|---|
| Cấu hình BFF | `SARAG_RAG_GENERATION_LABEL` giờ là **chế độ generation được phép**: chỉ nhận `test-double`, `gemini` hoặc `openai`. Thiếu hoặc giá trị khác thì `CHAT_PROVIDER=rag` coi như chưa cấu hình: không dispatch, và không có cam kết quyền riêng tư nào |
| Ủy quyền | BFF ký chế độ vào assertion của dispatch (claim `gen`, cùng HMAC với `rid`/`tok`). API chỉ nhận claim `gen` thuộc tập hợp hợp lệ, nếu không thì trả 401 |
| Thực thi trước khi gọi | `/api/v1/answer` so `gen` với chế độ của generator (`SARAG_GENERATION_PROVIDER`). Lệch hoặc thiếu thì trả **409 `GENERATION_MODE_MISMATCH`**, trước retrieval và trước mọi lời gọi mô hình. Generator không thể khai `test-double` cho một mô hình remote (`ValueError` khi khởi tạo) |
| Kiểm sau khi nhận | BFF đòi câu trả lời mang nhãn của chế độ (`TEST_DOUBLE` cho test double, `LIVE_LLM` cho Gemini/OpenAI) và không mang nhãn kia. Sai thì trả `PROVIDER_BAD_RESPONSE`, không hiển thị câu trả lời, ghi cảnh báo |
| Quyết toán | 409 được map thành `PROVIDER_NOT_CONFIGURED`, thuộc nhóm "bị từ chối trước generation" sẵn có, nên chỉ tính phí ước lượng input. Nhãn sai được tính đủ reservation. Không đổi `dispatch.mjs`, `ratelimit.mjs`, `route.ts` |
| Câu chữ | Trợ giúp và dòng hướng dẫn ở ô nhập dựng từ chính chế độ đã được ủy quyền và thực thi. Với `gemini`/`openai`, câu chữ nói rõ câu hỏi, lịch sử (≤ 6 tin, ≤ 1.500 ký tự) và đoạn trích được gửi tới provider. Chế độ không rõ thì không có cam kết |
| Không đổi | `/api/ask` vẫn chỉ nhận `{query}` và không đi qua generator |

**Kiểm tích hợp local:**
- **Cấu hình:** API ở chế độ test-double; một web phụ dùng `SARAG_RAG_GENERATION_LABEL=gemini`.
- **Kết quả:**
  - API ghi `generation mode mismatch: authorised=gemini configured=test-double` và trả 409;
  - người dùng nhận 503 `PROVIDER_NOT_CONFIGURED`, không thấy câu trả lời;
  - reservation chuyển `SETTLED` / `PROVIDER_NOT_CONFIGURED`, phí 4.419 trên 4.819 token đã giữ (ước lượng input);
  - 0 reservation còn mở.
- **Cấu hình khớp:** harness RAG 31/31.

**Lưu ý triển khai:** API và web phải được triển khai cùng nhau. Một API mới sẽ từ chối dispatch thiếu `gen` của web cũ (409). Script `scripts/gcp/scholarlens-synthetic.ps1` đã đặt `test-double` ở cả hai phía.

## 3. Kiểm thử cuối

Chi tiết và số liệu: `PHASE9B_REVIEW_TEST_RESULTS.json`. Kiểm tra gói: `SUBMISSION_SECURITY_CHECKLIST.md`.

| Nhóm | Kết quả |
|---|---|
| Python | **450 pass, 0 skip**. 9 test cần DB trước đây bị skip, nay chạy trên PostgreSQL + pgvector tạm, chỉ ở loopback, dùng xong xóa |
| Web unit | **208 pass, 0 skip** (có migration trên PostgreSQL thật) |
| Web e2e | **58/58 pass, 0 skip**, gồm SEC-02-R2 `statement_timeout` |
| Build HUST, `tsc`, ruff, mypy, hygiene | Đạt |
| Harness RAG synthetic (local) | 31/31 |
| Publication isolation | e2e SEC-01; harness `guest_no_unpublished`, `rag_pending_not_cited`, `ask_pending_not_retrieved`, `ask_rejected_not_retrieved` |
| Khảo sát UI (76 lần chụp, build `b33e422`) | 0 control bị che, 0 focus bị che, 0 vi phạm axe, 0 tràn ngang, 0 target < 24 px, 0 ô nhập ngoài màn hình, 0 lỗi trang |
| Gói ứng viên thử | Tái lập được (hai lần sinh cho `SHA256SUMS` giống hệt); kiểm trong môi trường sạch đạt; mọi tín hiệu deploy từ chối hồ sơ synthetic |
| gitleaks 8.30.1 (Docker, `--redact`) | Lịch sử `b5107bf..HEAD`: 1 phát hiện, là digest `sha256` công khai của image trong log push (`docs/review`, không có trong gói). Gói thử: 1 phát hiện, là tên revision Cloud Run trong script. Cả hai là false positive; không có giá trị nào bị in ra |
| `web/tests/r3.browser.mjs` | **NOT_RUN**. Đã dựng đủ môi trường (build HUST, API sandbox, PostgreSQL), nhưng bộ test cũ dừng ở bước dựng trạng thái vì giả định ô chọn chương trình luôn hiện (khoảng 25 chỗ dùng trực tiếp `#scope-p`/`#scope-c`). Viết lại là mở rộng phạm vi. Phần lớn nội dung đã được e2e, harness, khảo sát UI và các probe bao phủ |
| Không xác minh | Google OAuth thật, iOS Safari, bàn phím ảo thật, trình đọc màn hình: **NOT_VERIFIED** |

## 4. Bàn giao

- **URL local để owner nghiệm thu UI:** http://127.0.0.1:3399/ (bản synthetic, Chat RAG qua FastAPI test-double và PostgreSQL local).
- **Review độc lập:** `CODEX_PHASE9B_INDEPENDENT_REVIEW_HANDOFF.md` và `SCHOLARLENS_PHASE9B_REVIEW_PACKAGE.md` (phạm vi `b5107bf..` commit candidate).
- **Submission:**
  - `ScholarLens-Submission` (`ed3f4fb`) vẫn **SUPERSEDED — DO NOT DISTRIBUTE**.
  - Chưa sinh bản chính thức.
  - Không deploy GCP, không push.
- **D1:** vẫn chờ owner xử lý `web/.env.local`. Không đọc hay xóa file này.
- **Phase 9B dừng phát triển** sau commit này.
