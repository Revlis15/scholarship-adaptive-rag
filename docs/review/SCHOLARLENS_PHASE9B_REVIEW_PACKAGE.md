# ScholarLens · Phase 9B: gói review độc lập (một vòng)

**Repository:** `D:\VSC\Đồ án 2026\ScholarLens-Dev`, branch `deploy/gcp-dev-v1.2` (local, chưa push).

**Phạm vi:** toàn bộ thay đổi từ `b5107bf` (checkpoint pre-corpus đã đóng băng) tới **HEAD của branch tại thời điểm review**:

```bash
git log --oneline b5107bf..HEAD
git diff b5107bf..HEAD -- . ':!docs/review/phase9b_ui_evidence' ':!docs/review/gcp_dev_deploy_evidence'
```

Đây không phải audit toàn hệ thống. Không review lại các phase trước, không chạy LLM thật, không dùng corpus thật, không chạy RAG evaluation, không triển khai GCP.

## Các commit

| Commit | Nội dung | Rủi ro cần soi |
|---|---|---|
| `dea77e8` | Inventory workspace; đưa báo cáo và evidence GCP vào Git | Có secret hay dữ liệu cá nhân trong `docs/review/gcp_dev_deploy_evidence/` không |
| `7f15657` | Xóa `build_prompt`/`grounding_report`/`isLocalPreview`; hygiene cho phép `web/content/dev_synthetic`; `.env.example` | Ngoại lệ hygiene có quá rộng không (đúng 5 tên file?). Gate production còn chặn dữ liệu ngoài danh sách không |
| `3eee18b` | `chatBackend()`; câu chữ luồng dữ liệu; nguồn trích dẫn gọn; nhãn tiếng Việt; `scroll-padding` | Câu chữ quyền riêng tư có khớp luồng thật không |
| `0a12ec1` | Script inline gợi ý route; `<main>` ẩn tới khi mount | CSP; route không hợp lệ hoặc admin; không có JavaScript; `data-mounted` khi HMR hoặc điều hướng |
| `4b66cbb`, `ed3f4fb` | README; `make-submission.ps1` bản đầu | (đã được thay ở `6dc5cd1`..`0f8156a`) |
| `66406d1` | Báo cáo Phase 9B vòng 1 | Chỉ tài liệu |
| `1af7469` | **UI vòng 2:** badge "Chế độ thử nghiệm"; dòng phạm vi thu gọn; dải thông báo một dòng, mục Giới thiệu; khung Chat (hội thoại cuộn riêng, ô nhập không đè); câu chữ quyền riêng tư theo nhãn LLM của RAG; `ui-survey.mjs` mở rộng | Xem các mục kiểm tra 3–6 dưới đây |
| `6dc5cd1`, `574e6d2`, `0f8156a` | **Đóng gói Submission:** loại snapshot HUST (hồ sơ fixture `dev-synthetic`); thay email, số project, đường dẫn local; `scripts/gcp/config.ps1` + `config.local.ps1` (git-ignored); `test:fixture`; test cần snapshot HUST tự skip khi vắng snapshot | Xem mục 1–2 |
| (commit báo cáo cuối) | Báo cáo vòng 2, gói review này, checkpoint | Chỉ tài liệu |

## Các điểm kiểm tra bắt buộc

1. **Hygiene allowlist** (`scripts/check_repo_hygiene.py`, `tests/test_repo_hygiene_r3.py`).
   - Ngoại lệ `web/content/dev_synthetic/` chỉ nhận đúng các tên trong `R3_FILES`?
   - Một file khác cùng thư mục, tên gần giống, hay đường dẫn chuẩn hóa lệch (`..`, chữ hoa, Unicode) có bị chặn không?
   - Các test `@needs_hust` mới chỉ skip khi thiếu snapshot? Trong Dev chúng vẫn chạy không?
2. **Release packaging** (`scripts/release/make-submission.ps1`).
   - Gói có thể chứa file chưa track, `docs/review`, `config.local.ps1`, `.env`, client JSON không?
   - Mặc định có loại `web/content/hust_r3` và `web/publication/PUBLICATION_MANIFEST.json` không?
   - Hồ sơ `dev-synthetic` có bị từ chối trong deploy build không (`content-profile.mjs`; thử `SARAG_DEPLOY_CONTEXT=production`)?
   - Các luật thay thế (Gmail, số project 12 chữ số, đường dẫn `VSC`/`Users`) có bỏ sót hoặc làm hỏng mã không? Kiểm tra dư lượng có bắt được giá trị thật của `config.local.ps1` không?
   - Gói có tái lập được từ commit không (`SHA256SUMS.txt`, `RELEASE.json`)?
3. **Secret và dữ liệu cá nhân** trong lịch sử Git mới (`b5107bf..HEAD`), evidence và gói ứng viên.
   - Chạy gitleaks hoặc grep: khóa API, token, DSN có mật khẩu, email thật, OAuth client secret.
   - Lưu ý: email tài khoản vận hành và OAuth client ID (không phải secret) vẫn có trong lịch sử cũ và trong runbook ở Dev. Gói ứng viên thay chúng bằng placeholder.
4. **Khởi tạo deep link và hydration** (`web/app/layout.tsx`, `globals.css`, `App.tsx`).
   - Không nháy màn Chat; `suppressHydrationWarning` chỉ trên `<html>`; route lạ hoặc route admin không làm trang trống vĩnh viễn.
5. **Câu chữ quyền riêng tư** (`web/lib/r3/model.ts`: `privacyText`, `composerSentTo`, `scopeNote`, `scopeReachesBackend`) so với luồng thật:
   - `web/lib/chat/rag-provider.mjs` gửi `{query, history ≤ 6}`, không gửi chương trình;
   - `src/sarag/app/generation.py` đưa câu hỏi, lịch sử và evidence vào một lời gọi LLM;
   - `web/app/api/chat/route.ts`: Gemini và synthetic-double nhận ngữ cảnh chương trình qua `systemFor`.

   Nhãn `SARAG_RAG_GENERATION_LABEL` quyết định câu chữ. Nhãn không rõ thì không được tuyên bố "không gửi ra ngoài".
6. **Bố cục ô nhập và accessibility** (`web/app/globals.css` khối "Phase 9B round 2", `Chat.tsx`).
   - Không control nào bị ô nhập hay thanh điều hướng che ở mọi vị trí cuộn.
   - Focus nhìn thấy được; badge `<details>` dùng được bằng bàn phím và cảm ứng.
   - Chiều cao thấp và bàn phím ảo.
   - Công cụ: `node web/tests/ui-survey.mjs <cap> <base> <out> <label>` trên build synthetic.
7. **Publication isolation.** Không có dữ liệu PENDING/REJECTED tới người dùng. Manifest HUST giữ `PENDING_OWNER_PUBLICATION_APPROVAL`. Các e2e SEC-01 vẫn đạt.
8. **Bất biến SEC-01/02/03.**
   - `/api/ask` chỉ nhận `{query}`.
   - Chat đi theo đường RAG thống nhất.
   - Không có lời gọi generation nào ngoài reservation (`rid`/`tok`).
   - Quota không bị tính hai lần.
   - API luôn private.

   Vòng 2 không sửa `route.ts`, `rag-provider.mjs`, `dispatch.mjs`, `store.mjs` hay mã Python của API (kiểm bằng `git diff --stat b5107bf..HEAD`).

## Cách kiểm chứng

```bash
uv sync --extra gcp && uv run pytest && uv run ruff check src tests scripts && uv run mypy src
uv run python scripts/check_repo_hygiene.py
cd web && npm ci && npm test && npx tsc --noEmit -p . && npm run build && npm run test:e2e
# Gói ứng viên thử (KHÔNG phải bản Submission chính thức):
pwsh -NoProfile -File scripts/release/make-submission.ps1 -Commit HEAD -Out <thư mục trống ngoài workspace>
#   trong gói: uv sync --extra gcp; uv run pytest; cd web; npm ci; npm run test:fixture;
#   SARAG_CONTENT_PROFILE=dev-synthetic npm run build
```

**Kết quả của người thực hiện (26/11/2026):**

| Kiểm tra | Kết quả |
|---|---|
| Dev | pytest 434 pass, 9 skip; ruff, mypy sạch; hygiene 0; web unit 200 pass; `tsc` sạch; build HUST đạt; e2e 57 pass, 1 skip |
| Harness chức năng RAG local | 31/31 |
| Gói thử từ `0f8156a` (287 file) | checksum 0 lệch; không còn email, số project, đường dẫn local; pytest 424 pass, 19 skip; ruff, mypy sạch; `npm ci`; `test:fixture` 152 pass, 7 skip; `tsc` sạch; build synthetic đạt; build mặc định (HUST) dừng vì thiếu snapshot, như thiết kế; synthetic + `SARAG_DEPLOY_CONTEXT=production` bị từ chối; smoke `/`, `/api/health`, `sarag-api /health` đạt |
| Khảo sát UI | 76 lần chụp: 0 control bị che, 0 vi phạm axe, 0 focus bị che, 0 tràn ngang, 0 lỗi trang |

## Yêu cầu với reviewer

- Chỉ báo vấn đề có ảnh hưởng thật (bug, hồi quy, rò rỉ, sai bất biến), mỗi vấn đề kèm file:dòng và kịch bản tái hiện.
- Phân loại: **blocker**, **nên sửa**, **ghi nhận**.
- Không đề xuất refactor theo sở thích.
