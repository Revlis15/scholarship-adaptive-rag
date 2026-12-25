# Phát triển ScholarLens trên máy cá nhân

## Quy trình hằng ngày

Dùng PowerShell 7 tại gốc worktree. Theo [README](../README.md) để cài dependencies và khởi động hai tiến trình. Máy kiểm tra dùng Python 3.12.13, uv 0.11.21, Node 22.14.0 và npm 11.18.0. Không cần cấu hình cloud, tài khoản Google hay khóa model để kiểm tra giao diện khung và API local.

1. Xem `git status -sb` và `git worktree list`. Xác nhận branch và đường dẫn. Mỗi worktree dùng riêng `.venv`, `web/node_modules`, `web/.next`, cổng, file môi trường và DB thử. Không sao chép `.env.local` từ máy hoặc branch khác.
2. Lần đầu dùng hai lệnh cài trong README. Về sau kiểm tra môi trường bằng `uv sync --locked --extra gcp --check`. Nếu sai, đồng bộ lại theo lock. `npm ci` thay thế node_modules, chỉ chạy tại web của mình khi không có server đang dùng.
3. Để thực hành với tài liệu hư cấu, chạy `.venv/Scripts/sarag ingest t06_table_ok --chunk`. Xem nhận diện nguồn, kết quả QA và ID. Đối chiếu `fixtures/synthetic/MANIFEST.json`. Không cần nạp corpus hoặc khởi tạo index thật.
4. Muốn xem HTTP với dữ liệu mẫu, chạy test API và E2E bên dưới. `TestClient` gọi ứng dụng trong tiến trình. E2E dựng server trên loopback và dùng test double theo kịch bản. Không nhầm với hai server probe trong README hoặc một triển khai đầy đủ có OAuth.
5. Đặt breakpoint theo [luồng thực thi](SYSTEM_FLOWS.md), sửa một hành vi, thêm trường hợp thành công và lỗi ở gần test hiện có. Chạy nhóm nhỏ trước rồi mới chạy regression.

## Lệnh kiểm tra từ gốc

```powershell
.venv/Scripts/sarag --help
.venv/Scripts/sarag-job --help
.venv/Scripts/sarag verify-fixtures
.venv/Scripts/ruff check src tests scripts
.venv/Scripts/ruff format --check src tests scripts
.venv/Scripts/python -m mypy
.venv/Scripts/python -m pytest -q
.venv/Scripts/python scripts/check_repo_hygiene.py
npm --prefix web run typecheck
npm --prefix web test
npm --prefix web run build
npm --prefix web run test:e2e
git diff --check
git status -sb
```

- `pytest` mặc định lấy bộ test ứng dụng theo `pyproject.toml`. Khi sửa API, chạy riêng `tests/test_http_api.py`. Khi sửa lịch sử, chạy `node web/tests/history-lifecycle.test.mjs`.
- `test:fixture` là tập web không cần snapshot HUST. `npm test` dùng lại danh sách này và thêm ba file kiểm metadata cùng publication. E2E chạy tuần tự trên production build, không dùng chung `.next` với dev server. Nếu một cổng trong nhóm 3211–3237 đang bận, chờ tiến trình kia hoàn tất.
- PostgreSQL thật chỉ dùng với instance thử nghiệm riêng, PostgreSQL 17 và pgvector cho RAG. `SARAG_TEST_RAG_ADMIN_URL` dành cho test Python, `SARAG_TEST_PG_ADMIN_URL` cho test web. Test có thể tạo database, role và áp dụng migration. Không trỏ tới DB ứng dụng hoặc nghiên cứu. Thiếu điều kiện thì đọc lý do skip. PGlite không chứng minh timeout của PostgreSQL.
- Build web kiểm metadata cả trước và sau Next. Build thành công khi publication đang chờ vẫn không cấp quyền deploy.

## Cấu hình nên tìm ở đâu?

| Nhóm | Nơi quyết định | Lưu ý khi debug |
|---|---|---|
| CLI và artifact | `src/sarag/app/settings.py:Settings.from_env` | Xem `SARAG_FIXTURES_DIR` và backend artifact. CLI có đối số riêng cho từng subcommand. |
| API | `src/sarag/app/http.py:ApiSettings.from_env` và `create_app` | `SARAG_DEMO_ENABLED` mặc định tắt. Backend mặc định fixtures. Các override tùy chọn rỗng giữ mặc định. `main` dùng `PORT` còn lệnh uvicorn trong README dùng `--port` để bind loopback. |
| Web | `web/lib/auth.ts`, `web/lib/server/db.ts`, `web/lib/chat/provider.mjs` | Kiểm origin theo `NEXTAUTH_URL`. `SARAG_DATABASE_URL` ưu tiên trước kết nối Netlify. `CHAT_PROVIDER` trống thì Chat trả 503. Khởi động lại server của mình sau khi đổi env. |
| Nội dung | `web/lib/r3/content.ts`, `web/lib/r3/publication.mjs` và `web/scripts/check-r3-metadata.mjs` | Profile build và quyền công bố là hai bước riêng. `select-content-profile.mjs` thay đổi file trong cây build. Chỉ dùng trong bản đóng gói dùng một lần. |
| Nghiên cứu | `src/sarag/pipeline/profiles/`, `research/stage_a_harness/exp_config.py` và `env/` | Lock model, revision, tham số và binding riêng. Đừng đồng bộ chúng theo tiện ích local. |
| Triển khai | `deploy/`, Dockerfile ở gốc và web, `scripts/gcp/` | Sản phẩm: [runbook triển khai](product_final/PRODUCT_DEPLOYMENT_RUNBOOK.md) và `deploy/product/`. [Runbook GCP dev](SCHOLARLENS_GCP_OPERATIONS_RUNBOOK.md) và [Netlify, Render](DEPLOYMENT.md) là tài liệu lịch sử. Các script vận hành không phải bước setup. |

Xem [.env.example](../.env.example), [web/.env.example](../web/.env.example) và [kiến trúc mục 4](ARCHITECTURE.md). File mẫu mô tả tên biến. Python đọc môi trường tiến trình. Đừng đưa giá trị thật vào source, ảnh màn hình hay ticket.

## Cách khoanh vùng lỗi

| Dấu hiệu | Kiểm tra đầu tiên |
|---|---|
| Import nhầm package | Xem interpreter của IDE có trỏ vào `.venv/Scripts/python.exe` của đúng worktree. Kiểm lại sync và chạy CLI help. |
| API trả 404 cho ask | Xem `/readyz` và route đăng ký trong `create_app`. Dùng TestClient nếu chỉ muốn thử request. |
| Màn hình trống hoặc đăng nhập không khả dụng | Xem `pendingSnapshot`, `loginAvailable` và `getDb`. Không tắt publication hoặc ép viewer. |
| Chat không lưu | Xem `saved`, phiên, kết quả `saveTurn` và lỗi DB. Không tự gửi lại câu hỏi đã tiêu quota. |
| Đã đổi thread nhưng nội dung sai | Theo thứ tự response trong Network, `signal.aborted` và `restoreTurns`. Kiểm cả trường hợp nguồn đã bị thu hồi. |
| Build và dev khác nhau | Kiểm profile build, trạng thái metadata, lockfile và việc có đang dùng cùng thư mục output hay không. |

## Cách thay đổi có kiểm soát

Viết Python theo snake_case và type hints, TypeScript theo camelCase, component PascalCase. Giữ tên route, kiểu payload và định danh persisted ổn định. Ví dụ muốn đổi cách hiển thị thẻ, bắt đầu ở `Card`, đối chiếu màn đã lưu và chi tiết, kiểm desktop, mobile, phím Tab và focus. Chỉ thay `model.ts` nếu cách diễn giải dữ liệu thực sự thay đổi. Style chung ở `web/app/globals.css`.

Khi thêm dependency, xác định runtime hay test trước. Cập nhật manifest và lock cùng nhau, kiểm tra diff các dependency gián tiếp. Không sửa SQL đã áp dụng. Test migration trên DB riêng. Các script `generate_fixtures.py`, `compare_manifests.py`, `verify_gold_adapter.py` phục vụ bảo trì có mục đích. Không sinh lại fixture để che lỗi.

Trước commit, xem `git diff` và `git diff --cached`, stage theo tên file. Không stage `reports/`, dữ liệu hoặc credential. Tách commit logic khỏi tài liệu khi có thể. Giữ branch tối ưu riêng cho review. Khi có thay đổi bên nghiên cứu, ghi nhận commit nguồn và kiểm tương thích trước khi tích hợp có phê duyệt. Không reset hoặc xóa worktree của người khác.

## Tham khảo chuyên biệt

Các quy trình harness và đóng gói kế thừa dưới đây nằm ngoài vòng lặp phát triển ứng dụng. Chúng chưa được thực thi trong đợt đơn giản hóa này.

### Regression harness synthetic trên Windows x64

Dùng checkout sạch với CPython 3.12, không nạp cấu hình operator hoặc thông tin truy cập cloud.
Chạy từ thư mục gốc sau khi đồng bộ môi trường app theo lock ở trên.
Các lệnh PowerShell sau dùng thư mục dependency riêng cho test, không thay pin của runtime mô hình.
Không đặt biến đường dẫn projection, checkpoint, tokenizer hoặc biến xuất evidence của thí nghiệm.

```powershell
$python = (Resolve-Path .venv/Scripts/python.exe).Path
$deps = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
uv pip install --python $python --target $deps --require-hashes --no-deps -r env/harness-test-windows.txt
if ($LASTEXITCODE) { throw "Harness dependency installation failed" }
$previous = $env:PYTHONPATH
$env:PYTHONPATH = "$deps;$PWD/src"
Push-Location research/stage_a_harness
try {
    & $python -B -m unittest discover -s tests
    if ($LASTEXITCODE) { throw "Harness regression failed" }
    & $python -B -O -m unittest discover -s tests -p test_runtime_integrity.py
    if ($LASTEXITCODE) { throw "Optimized-mode integrity checks failed" }
} finally {
    Pop-Location
    $env:PYTHONPATH = $previous
}
```

Chỉ khi cập nhật lock test có chủ đích, chạy
`uv pip compile --python .venv/Scripts/python.exe --generate-hashes --no-header --no-annotate env/harness-test-windows.in -o env/harness-test-windows.txt`.
Kiểm tra diff và chạy lại regression. Không dùng lock test để build image nghiên cứu.

Biến môi trường: `.env.example` (API, jobs) và `web/.env.example` (web). Không commit giá trị thật.

## Submission Candidate

`scripts/release/make-submission.ps1 -Commit <sha> -Out <thư mục>` sinh một bản mã nguồn sạch từ một
commit đã nghiệm thu, kèm `RELEASE.json` và `SHA256SUMS.txt`. Bản này không có lịch sử Git, không
có `docs/review` (báo cáo nội bộ và evidence), dependency, cache hay secret.

- **Snapshot HUST:** mặc định không đưa vào gói, vì manifest công bố vẫn PENDING. Gói chuyển sang hồ sơ
  fixture `dev-synthetic` bằng chính `web/scripts/select-content-profile.mjs`; hồ sơ này bị từ chối trong
  mọi bản build triển khai, nên publication gate không bị vượt qua. `-IncludeHustSnapshot` giữ snapshot
  (quyết định của owner). Trong gói, `npm run test:fixture` chạy các test không cần snapshot HUST.
- **Dữ liệu cá nhân và máy local:** địa chỉ Gmail, số project GCP và đường dẫn máy local được thay bằng
  placeholder; còn sót thì script dừng. `SUBMISSION_NOTES.md` ghi lại mọi biến đổi.
- **Script GCP** (`scripts/gcp/*.ps1`) đọc tài khoản, project, số project và OAuth client ID từ
  `scripts/gcp/config.local.ps1` (git-ignored, mẫu ở `config.example.ps1`) hoặc biến môi trường.

## Quy tắc dữ liệu

- Chỉ commit fixture synthetic do script sinh ra.
- Không commit API key, `.env`, dữ liệu cá nhân, Golden/QREL hay file corpus RAW.
- `scripts/check_repo_hygiene.py` (CI và deploy gate) và gitleaks thực thi các quy tắc này.
- Dữ liệu synthetic (`[SYNTHETIC]`, `SYN-*`) chỉ dùng để kiểm thử, không phải thông tin học bổng thật.
