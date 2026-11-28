# ScholarLens · Phase 9B: gói review độc lập (một vòng)

**Repository:** `D:\VSC\Đồ án 2026\ScholarLens-Dev`, branch `deploy/gcp-dev-v1.2` (local, chưa push).

**Phạm vi:** `b5107bf..b33e422`. `b33e422` là commit candidate (code). Các commit sau đó chỉ là tài liệu bàn giao.

```bash
git log --oneline b5107bf..b33e422
git diff b5107bf..b33e422 -- . ':!docs/review/phase9b_ui_evidence' ':!docs/review/gcp_dev_deploy_evidence'
```

Không review lại các phase trước. Không chạy LLM thật, không dùng corpus HUST cho RAG, không chạy embedding hay RAG evaluation, không động tới GCP.

## Các commit

| Commit | Nội dung | Rủi ro cần soi |
|---|---|---|
| `dea77e8` | Inventory; báo cáo và evidence GCP vào Git | Dữ liệu cá nhân và định danh vận hành trong `docs/review` (F-06: chấp nhận khi repo nội bộ) |
| `7f15657` | Xóa dead code; ngoại lệ hygiene cho `web/content/dev_synthetic`; `.env.example` | Ngoại lệ có đúng 5 tên file không; có đường dẫn nào lách được không |
| `3eee18b`, `0a12ec1` | UI vòng 1; script gợi ý route cho link sâu | Hydration; CSP |
| `4b66cbb`, `ed3f4fb`, `66406d1` | README, script Submission bản đầu, báo cáo | Đã được thay ở các commit sau |
| `1af7469` | UI vòng 2: badge thử nghiệm, dòng phạm vi, dải thông báo, khung Chat, câu chữ quyền riêng tư | Accessibility; bố cục mobile và viewport thấp |
| `6dc5cd1`, `574e6d2`, `0f8156a` | Submission không có snapshot HUST; thay thế dữ liệu cá nhân; script GCP tham số hóa | Packaging; dư lượng dữ liệu |
| `0ba3d59`, `e3a70a0` | Báo cáo vòng 2; bản ghi self-review | Chỉ tài liệu |
| **`96e340d`** | **Đóng finding:** F-01, F-02, F-03, F-04, G-01, G-02, G-06 | **Trọng tâm review, xem mục dưới** |
| `eab86fa`, `09bdd42` | Bộ quét dư lượng bỏ qua file nhị phân; khai báo fixture test | Allowlist có quá rộng không |
| `b33e422` | Dòng "Chương trình tham chiếu" trên mobile; hội thoại giữ chiều cao khi panel phạm vi mở | Bố cục |

## Điểm kiểm tra bắt buộc

1. **Hygiene allowlist** (`scripts/check_repo_hygiene.py:300–317`, `tests/test_repo_hygiene_r3.py`).
   - Thử đường dẫn lách: chữ hoa, `..`, `./`, `//`, thư mục con, hậu tố.
   - Kiểm các test `@needs_hust` chỉ skip khi vắng snapshot.
2. **Release packaging** (`scripts/release/make-submission.ps1`).
   - Loại snapshot HUST và manifest PENDING bằng `select-content-profile.mjs`.
   - Các luật thay thế dữ liệu (Gmail, project ID, số project, đường dẫn local).
   - Kiểm dư lượng: mọi email phải thuộc miền ví dụ hoặc fixture khai báo; mọi IPv4 công khai phải là fixture; giá trị thật của `config.local.ps1`.
   - Bỏ qua file nhị phân (NUL hoặc UTF-8 không hợp lệ): có thể thành lỗ hổng không?
   - Tái lập từ commit (`SHA256SUMS.txt`).
   - Hồ sơ synthetic bị từ chối với mọi tín hiệu deploy.
3. **Secret và dữ liệu cá nhân.**
   - gitleaks (hoặc công cụ tương đương) trên `b5107bf..b33e422` và trên gói thử.
   - Hai phát hiện đã được người thực hiện xếp loại false positive (`PHASE9B_REVIEW_TEST_RESULTS.json`).
   - Không in giá trị secret.
4. **Link sâu, hydration, CSP, không JS** (`web/app/layout.tsx`, `web/app/globals.css` gate `sl-reveal` và `#boot-note`). Thử các kịch bản:
   - bundle bị chặn hoặc chậm;
   - không JavaScript;
   - route lạ, route admin với khách;
   - `prefers-reduced-motion`.

   CLS của link sâu không được tăng (mốc 0,0007).
5. **Câu chữ quyền riêng tư và F-02 (trọng tâm).**
   - `web/lib/chat/rag-provider.mjs`: `GENERATION_MODES`, claim `gen`, kiểm nhãn `TEST_DOUBLE`/`LIVE_LLM`, map 409.
   - `web/lib/assertion.mjs`.
   - `src/sarag/app/auth.py`: claim `gen`.
   - `src/sarag/app/generation.py`: `mode` phải khớp backend.
   - `src/sarag/app/http.py`: 409 `GENERATION_MODE_MISMATCH`, trước retrieval.
   - `web/lib/r3/model.ts`: `ragLlm`, `privacyText`, `HISTORY_TEXT`.

   Câu hỏi cần trả lời:
   - Có đường nào khiến câu "không có dữ liệu nào được gửi tới nhà cung cấp AI bên ngoài" hiển thị trong khi API gọi provider remote không?
   - Có làm hỏng reservation, dispatch hay settlement không?
   - `/api/ask` có còn chỉ nhận `{query}` không?
6. **F-01.**
   - `scopeWords`, `scopeNote`, `promptHint` (`web/lib/r3/model.ts`); `Chat.tsx` (ScopePicker, dòng phạm vi của lượt, CLARIFY); `Learner.tsx` (Chi tiết).
   - Với RAG và r3: "Chương trình tham chiếu" và "AI vẫn tra cứu toàn bộ dữ liệu đã lập chỉ mục."; không lọc theo chương trình.
   - Chi tiết → Chat không tự gửi câu hỏi.
7. **Bố cục ô nhập và accessibility.**
   - Không control nào bị che ở mọi vị trí cuộn, kể cả khi mở panel phạm vi.
   - Focus nhìn thấy được.
   - Badge `<details>` dùng được bằng bàn phím.
   - Viewport thấp.
   - Công cụ: `node web/tests/ui-survey.mjs <cap> <base> <out> <label>` trên build synthetic.
8. **Publication isolation và SEC-01/02/03.**
   - e2e SEC (cần `SARAG_TEST_PG_ADMIN_URL` cho SEC-02-R2).
   - Harness synthetic.
   - Manifest HUST giữ PENDING.
   - Quota không bị tính hai lần.
   - API luôn private.

## Cách kiểm chứng

```bash
# PostgreSQL tạm (loopback) cho các test DB:
#   docker run -d --name <tên> -e POSTGRES_PASSWORD=<ngẫu nhiên> -p 127.0.0.1:<port>:5432 pgvector/pgvector:pg17
export SARAG_TEST_RAG_ADMIN_URL=postgresql://postgres:<pw>@127.0.0.1:<port>/postgres
export SARAG_TEST_PG_ADMIN_URL=$SARAG_TEST_RAG_ADMIN_URL
uv sync --extra gcp && uv run pytest && uv run ruff check src tests scripts && uv run mypy src
uv run python scripts/check_repo_hygiene.py
cd web && npm ci && npm test && npx tsc --noEmit -p . && npm run build && npm run test:e2e
# Gói thử (KHÔNG phải bản Submission chính thức), ngoài workspace:
pwsh -NoProfile -File scripts/release/make-submission.ps1 -Commit b33e422 -Out <thư mục trống>
```

**Kết quả của người thực hiện** (không thay thế review độc lập): xem `SCHOLARLENS_PHASE9B_CLOSURE.md`, `PHASE9B_REVIEW_TEST_RESULTS.json`, `SUBMISSION_SECURITY_CHECKLIST.md`.

## Yêu cầu với reviewer

- Chỉ báo vấn đề có ảnh hưởng thật (bug, hồi quy, rò rỉ, sai bất biến).
- Mỗi vấn đề cần: file và dòng, kịch bản tái hiện, điều kiện đóng.
- Phân loại: **blocker**, **nên sửa**, **ghi nhận**.
- Không đề xuất refactor theo sở thích.
- Kết luận: `PASS`, `PASS_WITH_LIMITATIONS` hoặc `CHANGES_REQUIRED`.
