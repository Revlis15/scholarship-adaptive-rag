# ScholarLens · Phase 9B: checkpoint sẵn sàng phát hành

26/11/2026 · Repository chính `D:\VSC\Đồ án 2026\ScholarLens-Dev`, branch `deploy/gcp-dev-v1.2` (local, chưa push).

**Trạng thái:** `RELEASE_CANDIDATE_PREPARED — UI_ROUND2_DONE — PENDING_OWNER_UI_ACCEPTANCE_AND_INDEPENDENT_REVIEW`

**Chưa** chốt `SCHOLARLENS_CLEAN_CODEBASE_UI_POLISHED_RELEASE_CANDIDATE`, vì còn ba tiêu chí chưa đạt:
1. workspace còn 4 folder code, do worktree r3 chờ D1;
2. owner chưa nghiệm thu UI vòng 2;
3. review độc lập chưa chạy.

Bản Submission chính thức **chưa** được sinh lại; chỉ sinh lại sau khi UI và review hoàn tất. Checkpoint này không có nghĩa là production-ready, sẵn sàng cho corpus, hay đã hoàn thành nghiên cứu Adaptive RAG.

## Lịch sử commit Phase 9B (`b5107bf..HEAD`)

| Commit | Nội dung |
|---|---|
| `dea77e8` | Inventory workspace; báo cáo và evidence GCP vào Git |
| `7f15657` | Xóa dead code; sửa hygiene gate (lỗi có sẵn từ `c5214be`); `.env.example` đầy đủ |
| `3eee18b` | UI vòng 1: câu chữ luồng dữ liệu theo backend; nguồn trích dẫn gọn; nhãn tiếng Việt; WCAG 2.4.11 |
| `0a12ec1` | Hiệu năng: link sâu không còn nháy màn mặc định (CLS 0,0825 → 0,0007) |
| `4b66cbb`, `ed3f4fb` | README; script Submission bản đầu |
| `66406d1` | Báo cáo Phase 9B vòng 1 |
| `1af7469` | UI vòng 2 (A1–A5) |
| `6dc5cd1`, `574e6d2`, `0f8156a` | Đóng gói Submission không có snapshot HUST và dữ liệu cá nhân; script GCP tham số hóa |
| (commit này) | Báo cáo vòng 2, gói review, checkpoint |

## Tiêu chí nghiệm thu

| Nhóm | Tiêu chí | Trạng thái | Bằng chứng |
|---|---|---|---|
| Workspace | Tối đa 3 folder code | **CHƯA**: `ScholarLens-Dev`, `scholarship-adaptive-rag` (workstream dataset), `scholarship-adaptive-rag-r3` (chờ D1), `ScholarLens-Submission` (sinh tự động) | `SCHOLARLENS_WORKSPACE_INVENTORY.md` |
| | Một repository; không mất commit hay dữ liệu; backup khôi phục được | **ĐẠT**; backup bổ sung các commit Phase 9B mới (bundle tăng dần, đã thử khôi phục) | Inventory §Backup bổ sung |
| Mã nguồn | Cấu trúc, dead code, cấu hình, tài liệu | **ĐẠT** | `SCHOLARLENS_CODEBASE_REFINEMENT_REPORT.md` |
| UI/UX | Vòng 1 và vòng 2 cùng ảnh before/after | **ĐẠT** | UI report §3–4, §7 |
| | Không control bị che, không focus bị che, không tràn ngang (tự động, 76 lần chụp) | **ĐẠT**: 0 / 0 / 0; axe 0 | UI report §7.2 |
| | Owner nghiệm thu thiết kế | **CHƯA** | UI report §7.3 |
| Hiệu năng | Số liệu trước/sau; không giảm ổn định | **ĐẠT** (vòng 2 không đổi đường tải trang) | `SCHOLARLENS_PERFORMANCE_BEFORE_AFTER.md` |
| Submission | Script tạo gói sạch: không có snapshot HUST chưa duyệt, không có email, số project hay đường dẫn local; tái lập được | **ĐẠT** (gói thử từ `0f8156a`, đã kiểm trong môi trường sạch). Bản chính thức: **chưa sinh lại** | Mục dưới |
| Review | Một vòng review độc lập | **CHƯA CHẠY**: gói đã cập nhật cho `b5107bf..HEAD` | `SCHOLARLENS_PHASE9B_REVIEW_PACKAGE.md` |

## Submission Candidate

**Thay đổi so với bản `ed3f4fb`:**
- **Snapshot HUST:** mặc định không đưa vào gói, vì manifest vẫn PENDING. Gói dùng hồ sơ fixture `dev-synthetic`, chuyển bằng chính `select-content-profile.mjs`. Hồ sơ này bị từ chối trong deploy build, nên không vượt publication gate. Snapshot gốc trong Dev không đổi.
- **Dữ liệu cá nhân và máy local:** địa chỉ Gmail, số project GCP và đường dẫn máy local được thay bằng placeholder. Nếu còn sót, hoặc còn giá trị thật của `config.local.ps1`, script dừng.
- **Script GCP:** đọc tài khoản, project, số project và OAuth client ID từ `scripts/gcp/config.local.ps1` (git-ignored; đã tạo sẵn ở máy này với giá trị hiện tại) hoặc từ biến môi trường.
- **Test:** `npm run test:fixture` chạy các test web không cần snapshot HUST. Các test web và Python cần snapshot HUST tự skip khi vắng snapshot; trong Dev chúng vẫn chạy.

**Gói thử (thư mục tạm, đã xóa sau khi kiểm):** commit `0f8156a`, 287 file.
- Checksum 0 lệch; không còn email, số project hay đường dẫn local.
- pytest 424 pass, 19 skip.
- `test:fixture` 152 pass, 7 skip.
- `tsc` sạch; build synthetic đạt.
- Synthetic trong deploy build bị từ chối.
- Smoke web và API đạt.

**Bản chính thức (`ScholarLens-Submission`):** vẫn là bản cũ từ `ed3f4fb`, có snapshot HUST và email. **Cần sinh lại** sau khi owner nghiệm thu UI và review xong:

```powershell
pwsh -NoProfile -File scripts/release/make-submission.ps1 -Commit <commit đã nghiệm thu> -Out <thư mục trống>
```

**Owner quyết định:**
- giữ snapshot HUST trong gói (`-IncludeHustSnapshot`) hay không;
- project ID `scholarlens-dev` (tên, không phải secret) vẫn còn trong tài liệu của gói.

## PASS / BLOCKED / chưa kiểm

| PASS | BLOCKED (chờ owner) | Chưa kiểm |
|---|---|---|
| Inventory, backup, hợp nhất D2–D5, backup bổ sung | D1: gỡ worktree r3 (chờ xử lý `web/.env.local`) | Thiết bị di động thật, bàn phím ảo thật, trình đọc màn hình |
| Dọn mã nguồn, hygiene, cấu hình | Nghiệm thu UI vòng 2 (UI report §7.3) | Review độc lập |
| UI vòng 1 và vòng 2; 0 control bị che, axe 0 | Đổi tên repo gốc (workstream dataset đang chạy) | `r3.browser.mjs` (đã sửa câu chữ, không chạy lại) |
| CLS 0,0825 → 0,0007 | Secret ở gốc workspace (D6) | Triển khai Phase 9B lên GCP dev (chưa được phép) |
| Script Submission mới, gói thử đạt môi trường sạch | Sinh lại Submission chính thức (sau UI và review) | LLM thật, corpus thật, đánh giá RAG |

## Môi trường GCP

**Không thay đổi trong Phase 9B.** Traffic vẫn ở `scholarlens-web-pf-1b62122` và `scholarlens-api-pf-1b62122`, cả hai private.

Script GCP đã được tham số hóa nhưng tạo cùng giá trị cũ. Đã kiểm bằng cách dot-source và đọc lại `--account`, `--project`, URL, bucket, Cloud SQL và service account.

Khi triển khai bản Phase 9B sau này, cần đặt `SARAG_RAG_GENERATION_LABEL` đúng với `SARAG_GENERATION_PROVIDER` của API, để câu chữ quyền riêng tư đúng với cấu hình.
