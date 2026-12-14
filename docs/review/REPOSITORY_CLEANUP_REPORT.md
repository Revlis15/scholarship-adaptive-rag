# ScholarLens · Dọn workspace ngày 14/12/2026

`ScholarLens-System-Optimization` · `refactor/software-engineering-optimization-20261213` · HEAD `9d741cf11813c286ff9e4b5d31a48ba5161f6e39`

Đã bỏ **9.299 file, 392.621.641 byte (374,43 MiB)** và gỡ hai junction của test. Đây là tổng độ dài file đã xóa, không phải chênh lệch dung lượng trống của ổ đĩa. Không xóa source, dependency, dữ liệu nghiên cứu hay file Git theo dõi. Hai thay đổi để owner review là `.gitignore` và báo cáo này. Không stage hoặc commit.

## Root trước và sau

Cây sau dọn cũng là cấu trúc đề xuất. Dấu [−] chỉ hai mục có trước, đã bỏ. Các mục khác có mặt ở cả hai thời điểm.

```text
ScholarLens-System-Optimization/
├── .git                         Con trỏ worktree, giữ nguyên
├── .github/workflows/           CI
├── .ruff_cache/             [−] Cache lint
├── .venv/                       Python cục bộ
├── docs/                        Hướng dẫn, decisions/, review/
├── env/                         Pin môi trường chuyên biệt
├── fixtures/                    Dữ liệu synthetic
├── reports/                 [−] Đầu ra test và scratch
├── research/                    stage_a_harness/ độc lập
├── scripts/                     Công cụ local, gcp/, release/
├── src/                         sarag/ gồm API, domain, jobs, pipeline, storage
├── tests/                       Regression Python
├── web/                         app/, lib/, scripts/, tests/, nội dung và SQL
├── .dockerignore
├── .env.example
├── .gitattributes
├── .gitignore
├── .gitleaksignore
├── Dockerfile
├── README.md
├── pyproject.toml
├── render.yaml
└── uv.lock
```

Root từ 23 xuống 21 mục kể cả file ẩn. Git, Docker, Render, uv và các công cụ kiểm tra dùng đường dẫn cấu hình tại root. Giữ các file này tại chỗ. Không cần thư mục bao ngoài mới. Khi đọc source, bắt đầu với `README.md`, `docs/CODEBASE_GUIDE.md` và `docs/SYSTEM_FLOWS.md`. Trong IDE có thể thu gọn `docs/review`, `.venv` và `web/node_modules`.

## Kiểm kê theo nhóm

Đếm file thường theo metadata, không đi xuyên reparse point. Cột sau đo khi đã cập nhật ignore và trước khi ghi chính báo cáo này. Hai junction không tính vào tổng file. Không phát hiện hardlink nhiều tên.

| Nhóm | Trước, file | Trước, byte | Sau, file | Sau, byte |
|---|---:|---:|---:|---:|
| CORE_SOURCE | 153 | 1.015.953 | 153 | 1.015.953 |
| SUPPORTING | 18.770 | 544.331.786 | 18.770 | 544.332.024 |
| RESEARCH | 36 | 605.455 | 36 | 605.455 |
| HISTORICAL | 230 | 4.049.548 | 230 | 4.049.548 |
| GENERATED | 10 | 151.235 | 0 | 0 |
| TEMPORARY | 9.289 | 392.470.406 | 0 | 0 |
| UNUSED_VERIFIED | 0 | 0 | 0 | 0 |
| UNKNOWN | 0 | 0 | 0 | 0 |
| **Tổng** | **28.488** | **942.624.383** | **19.189** | **550.002.980** |

- CORE_SOURCE gồm Python tại src/sarag cùng web/app và web/lib, tách SQL và JSON sang nhóm hỗ trợ. RESEARCH gộp research và env theo thư mục. HISTORICAL gồm 230 file review trước báo cáo closeout. Nhóm này vẫn có consumer. UNKNOWN bằng 0 chỉ nói về khả năng phân loại, không chứng minh mọi script đều đang chạy.
- SUPPORTING gồm mọi phần còn lại cần giữ, kể cả con trỏ Git 102 byte, cấu hình, SQL, test, fixture, tài liệu đang dùng, báo cáo closeout và dependency cài tại chỗ. Riêng `.venv` có 5.152 file (150.043.720 byte), `web/node_modules` có 13.404 file (392.150.638 byte). Mức tăng 238 byte do ignore.
- Trước dọn có 632 tracked (7.808.282 byte), 0 untracked ngoài ignore và 27.855 ignored. Sau dọn còn 632 tracked và 18.556 ignored ở hai thư mục dependency. Báo cáo này bổ sung một file untracked trong review. Không có source nào bị ẩn để làm sạch status.

## Phạm vi xóa đã xác minh

| Đích | File | Byte | Căn cứ |
|---|---:|---:|---|
| `reports/simplify` và `reports/closeout314` | 9.289 | 392.470.406 | Hai vùng làm việc tạm từ regression trước, gồm cache npm, uv, mypy, Node, output pytest, bản dựng fixture tạm, log, ảnh và driver smoke Playwright. Kết luận kiểm thử đã được ghi ở báo cáo closeout. |
| `.ruff_cache` | 7 | 8.850 | Ruff tạo lại khi lint |
| `reports/contract_results.json` và `reports/contract_results.md` | 2 | 21.778 | tests/conftest.py sinh khi chạy test, CI có bước đọc riêng |
| `web/tsconfig.tsbuildinfo` | 1 | 120.607 | TypeScript tạo lại khi typecheck |

Đã xác nhận branch, SHA, đường dẫn tuyệt đối, Git ignore, không có tracked file trong sáu đích, không có tiến trình khớp đường dẫn và không thấy biến môi trường hiện tại trỏ vào hai vùng tạm. Mọi file đều mở được ở chế độ đọc độc quyền ngay trước khi dọn. Kiểm tra này phản ánh thời điểm thao tác. Hai junction `sanitized-strict` trỏ đến `outside` trong cùng test của `tests/test_gold_adapter.py:270`. Đã gỡ liên kết riêng rồi quét lại trước khi xóa thư mục. Hai marker `uv/sdists-v9/.git` là file rỗng của cache. Chỉ bỏ `reports` sau khi rỗng. Không phát hiện ZIP trung gian, backup hoặc output build độc lập khác cần dọn. Không quét xóa bytecode bên trong môi trường đã cài.

## Evidence và các consumer còn lại

Trong **231 file ban đầu** của `docs/review` có 62 file ngay cấp đầu, 140 file ở `gcp_dev_deploy_evidence`, 27 ở `phase9b_ui_evidence` và 2 ở `ui_v1_1_precommit`. Giữ nguyên tất cả. Báo cáo mới là file thứ 232.

- `CODEBASE_SIMPLIFICATION_REPORT.md` là mốc đọc hiện tại. Ở nhóm lịch sử, tìm theo tên file trong docs, scripts và test ngoài review cho thấy 11 tên ở cấp đầu còn được nhắc, gồm `R3_INTEGRATION_HANDOFF.md`, `V3_2_AMENDED_CONTRACT.md` và `SCHOLARLENS_GCP_DEV_FREEZE.md`. Đây là dấu hiệu tham chiếu, không khẳng định runtime sử dụng mọi tài liệu. Runbook GCP dòng 104 còn chỉ tới `gcp_dev_deploy_evidence/p7_synth_state_check.mjs`. Không chuyển cả thư mục ra ngoài.
- Nếu owner muốn archive sau này, xét riêng hai nhóm ảnh UI trước, sau đó từng biên bản và từng công cụ GCP. Chốt SHA nguồn, lập danh sách path, kích thước, SHA-256 và consumer, giữ quyền truy cập, kiểm khôi phục và liên kết trước khi quyết định. Chưa tạo archive.
- `scripts/release/make-submission.ps1` dùng git archive từ commit vào đích trống, loại docs/review và file ngoài Git, mặc định chọn dev-synthetic. Giữ snapshot cần gate đã duyệt. Script còn xử lý thông tin local, kiểm `check_package.py` và sinh manifest, checksum cùng ghi chú biến đổi. Phù hợp khi cần giao gói đọc riêng. Nội dung có biến đổi và vẫn chứa test, script, research. Đọc trực tiếp worktree là đủ lúc này. Không chạy script, không tạo bản sao.
- `web/netlify.toml`, `render.yaml`, probe và script host còn liên quan đến `docs/DEPLOYMENT.md`, `web/lib/server/db.ts` và đường triển khai dự phòng. Chỉ cân nhắc bỏ cấu hình sau khi owner ngừng host, kiểm tra consumer và rollback. Giữ migration dưới web/netlify vì `web/scripts/migrate.mjs` còn dùng.
- `web/scripts/phase7-functional.mjs` còn được `scripts/gcp/scholarlens-synthetic.ps1:101` gọi. Test phase7, phase8, phase9c, phase11 được npm hoặc pytest thu thập. Script ops01 cần kiểm lại runbook và công cụ bên ngoài khi ngừng hỗ trợ môi trường. Tên phase không chứng minh hết hạn. Giữ `SCHOLARLENS_SYSTEM_ARCHITECTURE.md` làm liên kết chuyển tiếp.
- Đối chiếu SHA-256 của 33 file trong fixtures không thấy cặp trùng hoàn toàn. Chỉ có một `gold_adapter_cases.jsonl`. Không gỡ file có consumer chưa xác định.

## Thư mục ngang cấp, chỉ đọc

Phân loại theo tên, branch, HEAD và ancestry. “Hoạt động” mô tả vai trò, không khẳng định tiến trình đang chạy. Không mở dữ liệu thí nghiệm. Có 15 worktree khác và 10 thư mục khác ngoài worktree này.

| Worktree | HEAD | Vai trò |
|---|---|---|
| scholarship-adaptive-rag | 3161ac9 | Đang hoạt động, repo chính, feat/hust-v21-ingestion |
| ScholarLens-Dev | ef38405 | Đang hoạt động, deploy/gcp-dev-v1.2 |
| scholarship-adaptive-rag-r3 | 59cc2af | Staging, chưa xác định còn vận hành |
| ScholarLens-Phase10B-Local | ac25aae | Lịch sử tích hợp, là ancestor |
| ScholarLens-Phase11-Gold-Structure | 1ec2a89 | Chờ đối chiếu tích hợp, không là ancestor, chưa suy ra thiếu chức năng |
| ScholarLens-Phase11-Local | 4581658 | Nghiên cứu, research-init |
| ScholarLens-StageA-Remediation | 258f65f | Nghiên cứu, bảo vệ nguyên trạng |
| ScholarLens-Codex-Phase9C-Review | c64193f | Lịch sử, detached |
| ScholarLens-Codex-Phase9C-Focused | 75c63e3 | Lịch sử, detached |
| ScholarLens-Codex-Phase9C-Round2 | 2681071 | Lịch sử, detached |
| ScholarLens-Codex-Phase9C-Round3 | 2dd8b0b | Lịch sử, detached |
| ScholarLens-Codex-Phase9C-Round4 | 349acb9 | Lịch sử, detached |
| ScholarLens-Codex-Phase9C-Round5 | 5506d65 | Lịch sử, detached |
| ScholarLens-Codex-Phase9C-Round6 | e50dce2 | Lịch sử, detached |
| ScholarLens-Codex-Phase9C-Final | ce1984b | Lịch sử, detached |

Các thư mục ngoài danh sách worktree được giữ nguyên.

- Có thể phục vụ nghiên cứu, cần bảo vệ — `datn-corpus-qa`.
- Lịch sử — `SCHOLARLENS_CODEX_HANDOFF_20261123`, `ScholarLens-Audit-20261212`, `ScholarLens-Software-Engineering-Optimization-Report-20261213`.
- Chưa xác định trạng thái sử dụng — `ScholarLens-Submission`, `SL-Eng-Local-1213`, `.agents`, `.claude`, `.firecrawl`, `.playwright-cli`. Không suy ra có thể xóa từ tên.

## Xác minh

- `git worktree list --porcelain` trước và sau khớp cho 16 worktree, kể cả branch và HEAD. Danh sách thư mục ngang cấp khớp. Tree ID research giữ `35f96c25836763968d02c118f7a2a28c02690af2`. Không ghi vào thư mục ngang cấp, không kiểm nội dung riêng hoặc xác nhận trạng thái chưa commit bên đó.
- `.gitignore` chỉ thêm quy tắc giới hạn theo đường dẫn cho coverage, log root/web và output Playwright. 19 đường dẫn cần bỏ qua và 11 đường dẫn cần hiện đều đúng với `git check-ignore --no-index`. Không áp dụng quy tắc log chung xuống docs/review.
- 632 đường dẫn tracked tồn tại. Hygiene đạt, không lỗi diff. 56 liên kết tương đối trong README và docs ngoài review có đích. Đã import ba entry point Python. Không thay mã, cấu hình runtime hoặc khởi động dịch vụ. Không cần chạy lại regression, không thao tác cloud, CI, deploy hoặc branch khác.
