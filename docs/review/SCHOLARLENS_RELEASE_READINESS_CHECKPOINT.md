# ScholarLens · Phase 9B: checkpoint sẵn sàng phát hành

25/11/2026 · Repository chính `D:\VSC\Đồ án 2026\ScholarLens-Dev`, branch `deploy/gcp-dev-v1.2` (local, chưa push).

**Trạng thái:** `RELEASE_CANDIDATE_PREPARED — PENDING_OWNER_UI_ACCEPTANCE_AND_INDEPENDENT_REVIEW`

**Chưa** chốt `SCHOLARLENS_CLEAN_CODEBASE_UI_POLISHED_RELEASE_CANDIDATE`, vì còn ba tiêu chí chưa đạt:
1. workspace còn 4 folder code, do worktree r3 chờ D1;
2. owner chưa nghiệm thu UI;
3. review độc lập chưa chạy.

Checkpoint này không có nghĩa là production-ready, sẵn sàng cho corpus, hay đã hoàn thành nghiên cứu Adaptive RAG.

## Lịch sử commit Phase 9B (`b5107bf..HEAD`)

| Commit | Nội dung |
|---|---|
| `dea77e8` | Inventory workspace; báo cáo và evidence GCP vào Git |
| `7f15657` | Xóa dead code; sửa hygiene gate (lỗi có sẵn từ `c5214be`); `.env.example` đầy đủ |
| `3eee18b` | UI: câu chữ luồng dữ liệu đúng theo backend; nguồn trích dẫn gọn; nhãn tiếng Việt; WCAG 2.4.11 |
| `0a12ec1` | Hiệu năng: link sâu không còn nháy màn mặc định (CLS 0,0825 → 0,0007) |
| `4b66cbb` | README theo hệ thống hiện tại; script sinh Submission Candidate |
| `ed3f4fb` | Sửa script release: giải nén đúng với đường dẫn tiếng Việt; từ chối candidate rỗng |
| (commit này) | Báo cáo Phase 9B, gói review, ảnh before/after |

## Tiêu chí nghiệm thu

| Nhóm | Tiêu chí | Trạng thái | Bằng chứng |
|---|---|---|---|
| Workspace | Tối đa 3 folder code | **CHƯA**: hiện có `ScholarLens-Dev`, `scholarship-adaptive-rag` (repo gốc, workstream dataset), `scholarship-adaptive-rag-r3` (chờ D1), `ScholarLens-Submission` (sinh tự động) | `SCHOLARLENS_WORKSPACE_INVENTORY.md` |
| | Một repository; không có repo độc lập trùng codebase | **ĐẠT**: một `.git`, các folder code còn lại là worktree | `git worktree list` |
| | Không mất commit hay dữ liệu; backup khôi phục được | **ĐẠT**: bundle 11/11 branch; 1.958 file có checksum; đã khôi phục thử | `D:\VSC\ScholarLens-Backup-20261125\RESTORE.md` |
| Mã nguồn | Cấu trúc rõ ràng, ít trùng lặp, không có dead code đã xác nhận | **ĐẠT** (giữ hai stack `domain`/`pipeline` có lý do) | `SCHOLARLENS_CODEBASE_REFINEMENT_REPORT.md` |
| | Cấu hình nhất quán, dependency hợp lý, test và tài liệu đủ | **ĐẠT** | `.env.example`, README, kiến trúc, runbook |
| UI/UX | Bản cải thiện vòng 1 cùng ảnh before/after | **ĐẠT** | `SCHOLARLENS_UI_UX_REFINEMENT_REPORT.md`, `phase9b_ui_evidence/` |
| | Owner nghiệm thu thiết kế | **CHƯA** | Các lựa chọn thiết kế ở UI §5 |
| | Không có lỗi nghiêm trọng trên desktop hoặc mobile (tự động) | **ĐẠT**, có 1 điểm cần kiểm thủ công: `target-size` ở 1024 px phụ thuộc vị trí cuộn | 54 lần chụp |
| Hiệu năng | Có số liệu trước/sau; không giảm ổn định; không tăng chi phí | **ĐẠT** | `SCHOLARLENS_PERFORMANCE_BEFORE_AFTER.md` |
| Submission | Candidate sạch, tái lập được từ commit, không có secret hay cache | **ĐẠT** | Mục dưới |
| Review | Một vòng review độc lập | **CHƯA CHẠY**: gói đã chuẩn bị | `SCHOLARLENS_PHASE9B_REVIEW_PACKAGE.md` |

## Submission Candidate

| Trường | Giá trị |
|---|---|
| Thư mục | `D:\VSC\Đồ án 2026\ScholarLens-Submission\` |
| Commit | `ed3f4fbb3f650fcbdfd540f3e59793d491987440` (tree `9d26a5cabb86724d9ce45367e56875bb75166639`) |
| Nội dung | 291 file, 2,32 MB: mã nguồn web và API, migration, pipeline, ELT, profile, test, lockfile, Dockerfile, `.env.example`, README, tài liệu kiến trúc/runbook/triển khai, `docs/decisions` |
| Loại trừ | `docs/review` (báo cáo nội bộ và evidence), lịch sử Git, file chưa track/ignored, dependency, cache, secret |
| Checksum | `SHA256SUMS.txt` (291 dòng), SHA-256 của chính file này: `3d6116e9d67e436a2f302728197908099e25e166c0f6037e8d49f45d201f1a61` |
| Kiểm thử trong môi trường sạch (chép sang thư mục tạm) | checksum 0 lệch; `uv sync`; pytest 443 pass; ruff, mypy sạch; `npm ci`; web unit 198 pass; `tsc` sạch; build HUST đạt; smoke `next start` (`/`, `/api/health`, provider Google) và `sarag-api` (`/health`, `/ready`) đều đạt |
| Ghi chú cho owner | Candidate chứa snapshot metadata HUST (`web/content/hust_r3`, bắt buộc để build) với manifest công bố vẫn PENDING. Script GCP chứa tài khoản owner và project ID. Owner quyết định giữ hay lọc các phần này trước khi nộp chính thức |

**Tái lập:** `scripts/release/make-submission.ps1 -Commit ed3f4fb -Out <thư mục trống>`.

## PASS / BLOCKED / chưa kiểm

| PASS | BLOCKED (chờ owner) | Chưa kiểm |
|---|---|---|
| Inventory, backup, hợp nhất D2–D5 | D1: gỡ worktree r3 (chờ xử lý `web/.env.local`) | Trình duyệt thật trên thiết bị mobile, bàn phím ảo, trình đọc màn hình |
| Dọn mã nguồn, hygiene gate, cấu hình | Nghiệm thu UI và các lựa chọn thiết kế (UI §5) | Review độc lập |
| UI vòng 1 (P1–P5), WCAG 2.4.11 | Đổi tên repo gốc thành `ScholarLens-Research` (workstream dataset đang chạy) | Triển khai các thay đổi Phase 9B lên GCP dev (chưa được yêu cầu) |
| CLS 0,0825 → 0,0007 | Secret ở gốc workspace (D6) | Đăng nhập Google thật với các thay đổi Phase 9B |
| Submission Candidate và kiểm thử trong môi trường sạch | Gemini/OpenAI, manifest HUST, corpus thật | LLM thật, corpus thật, đánh giá RAG |

## Kiểm thử cuối (code `ed3f4fb`)

- **Python:** 443 pass; ruff, ruff format, mypy sạch; hygiene 0 lỗi.
- **Web:** unit 198 pass, 3 skip; `tsc` sạch; build HUST đạt; e2e 57 pass, 1 skip.
- **Harness chức năng local, chế độ RAG:** 31/31. Bao gồm SEC-02, quyết toán theo usage, publication isolation, `/api/ask` `{query}`, tài khoản, lịch sử.
- **Khảo sát UI:** 54 lần chụp. 0 tràn ngang, 0 target dưới 24 px, 0 focus bị che, 2 nút `target-size` phụ thuộc vị trí cuộn.

## Môi trường GCP

**Không thay đổi trong Phase 9B.** Traffic vẫn ở `scholarlens-web-pf-1b62122` và `scholarlens-api-pf-1b62122`, cả hai private. Theo chính sách của brief, deployment candidate chỉ được chuẩn bị sau khi owner nghiệm thu UI và review không còn blocker.
