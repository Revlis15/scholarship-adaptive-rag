# Bàn giao cho Codex: review độc lập Phase 9B

Bạn là reviewer độc lập. Mọi thay đổi trong phạm vi này, kể cả lượt self-review trước, đều do một agent khác (Claude) thực hiện. Đừng coi kết luận của agent đó là bằng chứng: hãy tự kiểm lại.

## Đầu vào

| Mục | Giá trị |
|---|---|
| Worktree | `D:\VSC\Đồ án 2026\ScholarLens-Dev` (worktree của repository `D:\VSC\Đồ án 2026\scholarship-adaptive-rag`) |
| Branch | `deploy/gcp-dev-v1.2` (local, chưa push) |
| Base | `b5107bf` |
| Commit candidate (code) | `b33e422f7ca258e12d0a60f90a46ce4011633a09` |
| Gói review | `docs/review/SCHOLARLENS_PHASE9B_REVIEW_PACKAGE.md` (8 điểm kiểm tra bắt buộc) |
| Bối cảnh | `docs/review/SCHOLARLENS_PHASE9B_CLOSURE.md` (trạng thái F-01…F-06, G-01…G-06, thiết kế F-02); `docs/review/SCHOLARLENS_PHASE9B_INDEPENDENT_REVIEW.md` (bản ghi self-review, **không** phải review độc lập) |
| Kết quả của người thực hiện | `docs/review/PHASE9B_REVIEW_TEST_RESULTS.json`, `docs/review/SUBMISSION_SECURITY_CHECKLIST.md` |
| UI local (nếu stack còn chạy) | http://127.0.0.1:3399/ (bản synthetic, RAG test-double) |

Trước khi review, xác minh branch, HEAD và commit candidate. Ghi rõ commit mà bạn đã review.

## Trọng tâm

1. **F-02:** BFF ký chế độ generation (claim `gen`); FastAPI từ chối trước retrieval và trước mọi lời gọi mô hình nếu chế độ lệch; BFF kiểm nhãn `TEST_DOUBLE`/`LIVE_LLM`. Tìm mọi đường khiến câu chữ quyền riêng tư sai so với provider thật, hoặc làm hỏng reservation, dispatch, settlement.
2. **Packaging Submission:** không có snapshot HUST hay manifest PENDING; không có dữ liệu cá nhân, định danh vận hành, đường dẫn local; tái lập được; hồ sơ synthetic không build được bản triển khai.
3. **Secret scanning** trên `b5107bf..b33e422` và trên gói thử. Không in giá trị.
4. **F-01, F-03, F-04, G-01, G-02, G-06:** đúng như mô tả trong tài liệu đóng finding.
5. **Publication isolation, SEC-01/02/03, `/api/ask` `{query}`.**

## Giới hạn

- Không sửa code, không commit thay đổi code, không push, không deploy, không sửa GCP hay IAM.
- Không gọi Gemini/OpenAI thật; không chạy embedding, indexing hay RAG evaluation; không dùng dữ liệu HUST cho RAG.
- Không đụng vào corpus, RAW, Golden Dataset, QREL, các snapshot lịch sử; manifest HUST giữ PENDING.
- Không đụng worktree `scholarship-adaptive-rag` (workstream dataset) và `scholarship-adaptive-rag-r3` (D1). Không đọc, sao chép hay xóa `web/.env.local` hay bất kỳ file secret nào.
- Không sinh bản Submission chính thức. `ScholarLens-Submission` (`ed3f4fb`) là **SUPERSEDED — DO NOT DISTRIBUTE**.
- Test DB: chỉ dùng PostgreSQL tạm trên loopback (xem gói review), không dùng database GCP.

## Thiết bị và môi trường không có

Google OAuth thật, iOS Safari, bàn phím ảo thật, trình đọc màn hình: ghi `NOT_VERIFIED_ON_DEVICE` / `NOT_VERIFIED` nếu bạn cũng không có. `web/tests/r3.browser.mjs` đang ở trạng thái NOT_RUN (bộ test cũ giả định ô chọn chương trình luôn hiện). Bạn có thể xác nhận hoặc bác bỏ đánh giá này.

## Deliverable

- `docs/review/SCHOLARLENS_PHASE9B_CODEX_REVIEW.md`: mỗi finding có mức độ, file và dòng, bằng chứng, ảnh hưởng, cách tái hiện, điều kiện đóng.
- Kết luận `PASS`, `PASS_WITH_LIMITATIONS` hoặc `CHANGES_REQUIRED`.
- Liệt kê riêng các gate không xác minh được.
- Chỉ khuyến nghị sinh Submission chính thức khi không còn blocker về secret, privacy, packaging và publication isolation.
