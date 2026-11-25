# ScholarLens · Phase 9B: gói review độc lập (một vòng)

**Repository:** `D:\VSC\Đồ án 2026\ScholarLens-Dev`, branch `deploy/gcp-dev-v1.2` (local, chưa push).

**Phạm vi:** `git diff b5107bf..ed3f4fb` (6 commit, không tính evidence).

Đây không phải audit toàn hệ thống. Không review lại các phase trước, không chạy LLM thật, không dùng corpus thật, không chạy RAG evaluation.

## Các thay đổi cần review

| Commit | Nội dung | Rủi ro cần soi |
|---|---|---|
| `dea77e8` | Inventory workspace; đưa báo cáo và evidence GCP vào Git | Có secret hay dữ liệu cá nhân trong `docs/review/gcp_dev_deploy_evidence/` không |
| `7f15657` | Xóa `build_prompt`/`grounding_report`/`isLocalPreview`; hygiene cho phép `web/content/dev_synthetic`; `.env.example` | Ngoại lệ hygiene có quá rộng không (chỉ đúng 5 tên file?). Gate production còn chặn được dữ liệu ngoài danh sách không |
| `3eee18b` | `chatBackend()`; câu chữ luồng dữ liệu; nguồn trích dẫn gọn; nhãn tiếng Việt; `scroll-padding` | Câu chữ quyền riêng tư có khớp đúng luồng dữ liệu (`rag-provider.mjs` gửi `{query, history}`, không gửi mã chương trình) |
| `0a12ec1` | Script inline gợi ý route; `<main>` ẩn tới khi mount | CSP; route không hợp lệ hoặc admin; trường hợp không có JavaScript; trạng thái `data-mounted` khi HMR hoặc điều hướng |
| `4b66cbb`, `ed3f4fb` | README; `scripts/release/make-submission.ps1` | Candidate có thể chứa secret, file chưa track hay `docs/review` không. Bộ lọc secret có bỏ sót không. Có tái lập được từ commit không |

## Bất biến không được thay đổi

- `/api/ask` chỉ nhận `{query}`. Chat đi theo đường RAG thống nhất. Không có lời gọi generation nào ngoài reservation (`rid`/`tok`).
- Quota không bị tính hai lần. API luôn private. Dữ liệu PENDING/REJECTED không bao giờ đến người dùng.
- Manifest HUST giữ `PENDING_OWNER_PUBLICATION_APPROVAL`.

## Cách kiểm chứng

```bash
uv sync --extra gcp && uv run pytest && uv run ruff check src tests scripts && uv run mypy src
uv run python scripts/check_repo_hygiene.py
cd web && npm ci && npm test && npx tsc --noEmit -p . && npm run build && npm run test:e2e
# Submission Candidate từ đúng commit:
pwsh scripts/release/make-submission.ps1 -Commit ed3f4fb -Out <thư mục trống>
```

**Kết quả của người thực hiện:**
- Python 443 pass; web unit 198, e2e 57 pass; hygiene 0.
- Candidate `ed3f4fb` có 291 file, checksum 0 lệch. Build và test trong môi trường sạch đều đạt; smoke `/api/health` và `/health` đạt.

## Yêu cầu với reviewer

- Chỉ báo vấn đề có ảnh hưởng thật (bug, hồi quy, rò rỉ, sai bất biến), mỗi vấn đề kèm file:dòng và kịch bản tái hiện.
- Phân loại: **blocker**, **nên sửa**, **ghi nhận**.
- Không đề xuất refactor theo sở thích.
