# ScholarLens · Phase 9B.1: kiểm kê và hợp nhất workspace

25/11/2026 · Workspace `D:\VSC\Đồ án 2026\` · Backup `D:\VSC\ScholarLens-Backup-20261125\` (ngoài workspace).

## 1. Git: một repository, các worktree

Repository duy nhất là `scholarship-adaptive-rag` (thư mục chứa `.git`), remote `origin` = `github.com/Revlis15/scholarship-adaptive-rag`. Không có stash, tag hay Git LFS object.

| Branch | HEAD | Upstream | Ghi chú |
|---|---|---|---|
| `deploy/gcp-dev-v1.2` | `b5107bf` | **chỉ local** | Codebase chính (checkpoint mới nhất) |
| `feat/hust-v21-ingestion` | `3161ac9` | **chỉ local** | Là tổ tiên của `deploy`. Đang chạy workstream dataset (có thay đổi chưa commit) |
| `hotfix/nextjs-16.4.6` | `d69c0f4` | **chỉ local** | 1 commit không nằm trong `deploy`; nội dung (Next 16.4.6) đã có trong `deploy` qua commit khác |
| `release/thesis-hust-2026` | `c9faedd` | origin, đồng bộ | 1 commit không nằm trong `deploy`; đã có trên origin |
| `feat/staging-app` (Netlify staging), `main`, `feat/m0-m1`, `feat/m2*`, `feat/m3-baseline-rag`, `fix/m1-v32` | — | origin | Đều là tổ tiên của `deploy` (trừ `main` và `m0-m1` đang chậm hơn origin) |

## 2. Inventory folder

Dung lượng đo trước khi dọn. Cột "Duy nhất" là số file chưa commit mà **không có** bản giống hệt ở bất kỳ đâu trong lịch sử Git (so bằng hash nội dung).

| Folder | Dung lượng | Git HEAD / branch | Chưa commit (sửa / mới) | Duy nhất | Dependency/cache | Phân loại |
|---|---|---|---|---|---|---|
| `ScholarLens-Dev` (trước là `scholarship-adaptive-rag-gcp-deploy`) | 643 MB | `b5107bf` / `deploy/gcp-dev-v1.2` | 0 / 54 | 53 (evidence GCP, báo cáo `GCP_DEV_0x`) | node_modules 400, .venv 157, .next 66 MB | **KEEP**: repository làm việc chính |
| `scholarship-adaptive-rag` | 670 MB | `3161ac9` / `feat/hust-v21-ingestion` | 30 / 55 | 25 code và tài liệu (`research/ledger.py`, `run_baseline_experiment.py`, 3 test, README, CI…), cùng `dataset/` 60 MB (ignored) | 350 + 137 + 103 MB | **REVIEW_REQUIRED**: chứa `.git`, workstream dataset đang chạy. Sẽ thành `ScholarLens-Research` khi workstream đó commit hoặc tạm dừng |
| `scholarship-adaptive-rag-r3` | 1.057 MB | `59cc2af` / `feat/staging-app` | 24 / 1.126 | 772, tất cả là báo cáo và evidence review (`CLAUDE_R3_*`, `CODEX_R3_*`, bundle zip, `docs/review/*_evidence`). Mọi file code đều đã có trong Git | 400 + 157 MB (đã dọn) | **DELETE_CANDIDATE** (chờ owner duyệt). Netlify staging build từ GitHub, không từ folder này |
| `scholarship-adaptive-rag-nextup` | 527 MB | `d69c0f4` / `hotfix/nextjs-16.4.6` | 0 / 37 | 35 (evidence nâng Next.js, báo cáo) | 350 + 132 + 42 MB (đã dọn) | **DELETE_CANDIDATE** (chờ duyệt). Branch được giữ trong Git và bundle |
| `scholarship-adaptive-rag-release` | 653 MB | `c9faedd` / `release/thesis-hust-2026` | 0 / 0 | 0 (ignored: `release-source-fingerprints.local.json` đã sao lưu) | 400 + 166 + 70 MB (đã dọn) | **DELETE_CANDIDATE** (chờ duyệt). Branch có trên origin |
| `SCHOLARLENS_CODEX_HANDOFF_20261123` | 471 MB | không phải Git | — | — | — | **KEEP**: workstream dataset/Codex **đang chạy** (sửa lúc 14:04 ngày 25/11). Không đụng tới |
| `datn-corpus-qa` | 100 MB (.venv 82) | không phải Git | — | — | .venv 82 MB | **KEEP**: không gian QA corpus (dataset, quản lý riêng) |
| `scholarlens-stitch` | 48 MB | không phải Git | — | — | — | **ARCHIVE** (đề xuất): asset thiết kế Stitch R2 |
| `v32_review_exports` | 0,2 MB | không phải Git | — | — | — | **ARCHIVE** (đề xuất): bản export review hợp đồng V3.2 |
| `.agents`, `.claude`, `.firecrawl`, `.playwright-cli` | < 1 MB | — | — | — | — | **KEEP**: cấu hình công cụ agent |
| File ở gốc workspace (xlsx, pdf, zip handoff, `codex-*-location.txt`, review Stitch) | khoảng 16 MB | — | — | — | — | **KEEP** (đã sao lưu) |
| `client_secret_799956999127-….json`, `geminiapikey.txt` (gốc workspace); `.env`, `client_secret_503408597129-….json` (repo chính); `web/.env.local` (r3) | nhỏ | — | — | — | — | **REVIEW_REQUIRED (secret)**: không sao lưu. Đề xuất chuyển vào nơi lưu trữ an toàn và xóa khỏi workspace. Khóa Gemini và OAuth secret thật đã nằm trong Secret Manager |
| `%TEMP%\sl-p7`, `sl-p7-syn`, `sl-6b-ui`, `sl-p8-syn` | 468 MB mỗi folder | bản sao working tree dùng để build/test | — | — | — | **DELETE_CANDIDATE** (chờ duyệt): bản sao mã nguồn do Claude tạo; log harness local đã sao lưu |

Kiểm đường dẫn cứng: không script hay cấu hình IDE nào trỏ tới tên folder cũ. Tên folder cũ chỉ còn xuất hiện trong tài liệu lịch sử (`docs/decisions/UI_V1_1_OWNER_ACCEPTANCE.md`, `docs/review/R3_INTEGRATION_HANDOFF.md`…), là bằng chứng nên giữ nguyên.

## 3. Backup (đã kiểm khôi phục)

Xem `RESTORE.md` trong thư mục backup.

| Phần | Nội dung | Kiểm chứng |
|---|---|---|
| `git/scholarship-adaptive-rag-all.bundle` (1,2 MB) | Mọi ref (`--all`), gồm 3 branch chỉ có ở local | `git bundle verify` OK. Mirror clone ra 11/11 branch giống hệt; `git fsck` sạch; có `b5107bf` |
| `worktree-files/` (1.958 file) | Mọi file Git không giữ ở 5 worktree (sửa, chưa track, ignored có giá trị, `dataset/`) | Hash SHA-256 của mọi file khớp bản gốc (0 lệch). Clone `deploy` cộng file chép lại cho `git status` giống hệt (54/54) |
| `workspace-root-files/`, `local-run-logs/` | File ở gốc workspace (trừ secret) và log harness local Phase 8 | Có trong `SHA256SUMS.txt` |
| `secrets-not-copied.txt` | Chỉ ghi tên 5 file secret | — |

## 4. Đã thực hiện (an toàn, không mất dữ liệu)

| Hành động | Kết quả |
|---|---|
| `git worktree move scholarship-adaptive-rag-gcp-deploy → ScholarLens-Dev` | Liên kết Git được cập nhật hai chiều. HEAD `b5107bf`, đủ 54 file chưa track |
| Tạo lại `.venv` của Dev (entry script giữ đường dẫn cũ) | Python 442 pass; web unit 196 pass |
| Xóa `node_modules`, `.venv`, `.next` ở r3, nextup, release | Giải phóng 1.716 MB; số file chưa commit không đổi |
| Xóa `%TEMP%\sl-build-*` (bản `git archive` của các commit), `sl-p7-artifacts-1` | Tái tạo được chính xác từ Git |
| Docker: gỡ image ScholarLens cũ ở local (đều có trên Artifact Registry hoặc build lại được), `docker builder prune` | Thu hồi 10,06 GB build cache. Giữ image `1b62122` và `9e3934a`. Không đụng tới volume |

## 5. Cấu trúc mục tiêu và lộ trình

```
D:\VSC\Đồ án 2026\
├── ScholarLens-Dev\          ← đã có (worktree deploy/gcp-dev-v1.2)
├── ScholarLens-Research\     ← sau này: thư mục repo chính (hiện là scholarship-adaptive-rag), khi workstream dataset sẵn sàng
└── ScholarLens-Submission\   ← đã sinh tự động (25/11, commit ed3f4fb) bằng scripts/release/make-submission.ps1
(dataset: datn-corpus-qa, SCHOLARLENS_CODEX_HANDOFF_20261123 — quản lý riêng, không nhân bản)
```

**Chưa đổi tên `scholarship-adaptive-rag` sang `ScholarLens-Research`**, vì:
1. Thư mục này chứa `.git` của mọi worktree.
2. Nó đang có công việc dataset chưa commit của một workstream khác.

Đổi tên khi workstream đó đang ghi vào thư mục có thể làm hỏng phiên làm việc của nó. Khi được phép: đóng các phiên trong thư mục đó, đổi tên folder, rồi chạy `git -C ScholarLens-Research worktree repair ..\ScholarLens-Dev` (và cho mọi worktree còn lại).

## 6. Kết quả sau khi owner duyệt (25/11/2026)

Owner duyệt D1–D5 có điều kiện. Trước khi làm, tôi kiểm lại từng folder so với backup:
- mọi file ngoài Git đều đã có trong backup, ngoại trừ cache tái tạo được (`.mypy_cache`, `.ruff_cache`, `next-env.d.ts`, `tsconfig.tsbuildinfo`);
- không có file nào sửa sau thời điểm backup;
- không tiến trình nào đang dùng các folder này.

| # | Trạng thái | Dung lượng giải phóng |
|---|---|---|
| D1 (r3) | **Chưa làm**: chờ owner xử lý `web/.env.local` (Claude không đọc hay sao chép secret) | — |
| D2 `scholarship-adaptive-rag-nextup` | Đã gỡ (`git worktree remove --force`) | 2,7 MB (cache đã dọn trước đó) |
| D3 `scholarship-adaptive-rag-release` | Đã gỡ (`git worktree remove`, worktree sạch) | 17,8 MB |
| D4 `%TEMP%\sl-p7`, `sl-p7-syn`, `sl-6b-ui`, `sl-p8-syn` | Đã xóa | 1.871,4 MB |
| D5 `scholarlens-stitch` (238 file), `v32_review_exports` (7 file) | Đã chuyển sang `D:\VSC\ScholarLens-Archive\` (số file giữ nguyên) | (chỉ di chuyển) |

**Tổng dung lượng thực tế đã giải phóng trong Phase 9B.1:** khoảng 13,7 GB, gồm:
- cache của các worktree cũ: 1.716 MB;
- D2–D4: 1.892 MB;
- Docker build cache: 10,06 GB.

Không tính phần `.venv` của Dev được tạo lại.

**Hậu kiểm:**
- `git worktree list` còn 3 mục: repo gốc, `ScholarLens-Dev`, r3;
- `git fsck` sạch;
- 11/11 branch giống hệt backup;
- `b5107bf` còn nguyên;
- các thay đổi chưa commit cần giữ không đổi: repo gốc 85 mục, Dev 54 mục cộng báo cáo này.

Workspace hiện tại: `ScholarLens-Dev`, `scholarship-adaptive-rag` (repo gốc, workstream dataset), `scholarship-adaptive-rag-r3` (chờ D1), `SCHOLARLENS_CODEX_HANDOFF_20261123` và `datn-corpus-qa` (dataset), cấu hình công cụ, các file ở gốc.

## 7. Danh sách đã gửi owner duyệt

| # | Mục | Lý do an toàn |
|---|---|---|
| D1 | `git worktree remove --force scholarship-adaptive-rag-r3` | Code đã có trong Git. 772 file duy nhất (báo cáo và evidence) đã sao lưu, có checksum. Branch `feat/staging-app` vẫn giữ |
| D2 | `git worktree remove --force scholarship-adaptive-rag-nextup` | 35 file duy nhất đã sao lưu. Branch `hotfix/nextjs-16.4.6` vẫn giữ trong repo và bundle |
| D3 | `git worktree remove scholarship-adaptive-rag-release` | Worktree sạch. Branch có trên origin và trong bundle |
| D4 | Xóa `%TEMP%\sl-p7`, `sl-p7-syn`, `sl-6b-ui`, `sl-p8-syn` | Bản sao working tree tạm do Claude tạo; nội dung đã có trong commit |
| D5 | Chuyển `scholarlens-stitch`, `v32_review_exports` vào `D:\VSC\ScholarLens-Archive\` | Chỉ di chuyển, không xóa |
| D6 | Secret ở gốc workspace và repo chính: owner tự chuyển vào nơi lưu trữ an toàn | Claude không đọc và không di chuyển file secret |

## 8. Backup bổ sung (26/11/2026)

Không tạo lại backup cũ; chỉ bổ sung phần mới vào `D:\VSC\ScholarLens-Backup-20261125\`.

| Thành phần | Nội dung |
|---|---|
| `git/phase9b-incremental-20261126.bundle` | Bundle tăng dần `b5107bf..deploy/gcp-dev-v1.2`: mọi commit Phase 9B tới commit báo cáo vòng 2. Cần bundle đầy đủ ở trên làm nền (`b5107bf` có trong đó). Đã thử: clone bundle đầy đủ, fetch bundle tăng dần, `git fsck` sạch, HEAD khớp |
| `SHA256SUMS-20261126.txt` | Checksum của phần bổ sung |
| Evidence UI vòng 2 | Ảnh và JSON khảo sát (`r1-baseline`, `r2-pass1..3`, `r2-final`) trong `D:\VSC\ScholarLens-Archive\phase9b-ui-survey-r2\`; bộ gọn trong Git (`docs/review/phase9b_ui_evidence/round2/`) |

**Không sao lưu:** `scripts/gcp/config.local.ps1`. File này không chứa secret (tài khoản, project, số project, OAuth client ID công khai) và tạo lại được từ `config.example.ps1`.

**D1 vẫn chờ owner:** worktree `scholarship-adaptive-rag-r3` (`59cc2af`, `feat/staging-app`) còn nguyên. Không đọc, sao chép hay xóa `web/.env.local`.

## 9. Backup bổ sung khi đóng Phase 9B (28/11/2026)

| Thành phần | Nội dung |
|---|---|
| `git/phase9b-closure-20261128.bundle` | Bundle tăng dần `0ba3d59..deploy/gcp-dev-v1.2`: các commit đóng finding, commit candidate `b33e422` và tài liệu bàn giao. Nền là bundle đầy đủ cộng `phase9b-incremental-20261126.bundle`. Đã thử khôi phục cả chuỗi và `git fsck` sạch |
| `SHA256SUMS-20261128.txt` | Checksum của phần bổ sung |
| Evidence | `D:\VSC\ScholarLens-Archive\phase9b-review-0ba3d59\` (self-review) và `D:\VSC\ScholarLens-Archive\phase9b-closure-b33e422\` (probe, log, kết quả khảo sát, báo cáo gitleaks đã che giá trị, file kiểm của gói thử) |

D1 vẫn chờ owner: worktree `scholarship-adaptive-rag-r3` còn nguyên; `web/.env.local` không bị đọc hay sao chép. Worktree dataset không bị đụng tới.
