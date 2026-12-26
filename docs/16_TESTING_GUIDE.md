# 16. Hướng dẫn kiểm thử

## Chạy nhanh

```powershell
pwsh scripts/verify-local.ps1          # kiểm chính, song song
pwsh scripts/verify-local.ps1 -Full    # thêm build và E2E
```

## Từng nhóm

| Nhóm | Lệnh (từ gốc repository) | Cần thêm |
|---|---|---|
| Lint, format | `uv run --no-sync ruff check .` và `uv run --no-sync ruff format --check .` | – |
| Kiểu Python | `uv run --no-sync python -m mypy` | – |
| Python | `uv run --no-sync python -m pytest -q` | PostgreSQL thử cho 92 test |
| Hygiene | `uv run --no-sync python scripts/check_repo_hygiene.py` | – |
| Nghiên cứu | `uv run --no-sync --with numpy==2.4.2 --with psutil==7.2.2 --with torch==2.15.0 python scripts/research_checks.py` | Tải PyTorch lần đầu. `test_stagec_scoring.py` có một kiểm tra bị bỏ qua vì `jsonschema` và file schema không có ở đây |
| Kiểu web | `npm --prefix web run typecheck` | – |
| Web | `npm --prefix web test` | PostgreSQL thử cho 3 test |
| Build | `npm --prefix web run build` | – |
| E2E | `npm --prefix web run test:e2e` | Build xong; cổng 3211–3239 trống |
| Trình duyệt | `python web/tests/v3_browser.py http://127.0.0.1:4402` | `start-local.ps1` đang chạy; Python Playwright |

Kết quả ghi trong quyển đồ án (Bảng 4.7): Python 867, web 309, E2E 70, trình duyệt 138, khả năng tiếp cận 105. Test khả năng tiếp cận dùng axe và nằm trong hồ sơ nghiệm thu, không nằm trong repository.

## Test cần PostgreSQL

92 test Python và 3 test web báo **skip** khi không có database. Skip không phải là đạt. Dùng một server **thử nghiệm riêng**, vì test tạo và xóa database, vai trò:

```powershell
docker run --rm -d --name sl-test-pg -e POSTGRES_PASSWORD=localtest -p 127.0.0.1:55432:5432 pgvector/pgvector:pg17
$env:SARAG_TEST_RAG_ADMIN_URL = "postgresql://postgres:localtest@127.0.0.1:55432/postgres"
uv run --no-sync python -m pytest -q
```

Test web dùng PostgreSQL nhúng. Đặt `SARAG_TEST_PG_ADMIN_URL` để chạy với PostgreSQL thật, cần thiết khi kiểm đồng thời.

## Test nghiên cứu không chạy được từ repository

Chúng cần corpus, câu hỏi, đáp án hoặc gói chấm không công bố:

| Test | Thiếu |
|---|---|
| `research/stage_d/scripts/test_stage_d.py`, `research/stage_e/scripts/test_stage_e.py` | Prompt và context của câu hỏi Dev |
| `research/stage_f/exec/test_exec.py`, `research/stage_f/scripts/test_eval_f.py` | Dữ liệu Dev đã khóa |
| `research/stage_g/exec/test_g.py`, `research/stage_g/exec_t/test_g.py`, `research/stage_g/scripts/test_joint.py` | Dữ liệu giữ kín |
| `research/experiment_scripts/preprocessing/` và các test cầu nối của Stage C | Corpus, gói sinh |

`scripts/research_checks.py` chạy phần còn lại: 23 nhóm self-test.

## Test nào bảo vệ phần nào?

| Muốn sửa | Chạy |
|---|---|
| Truy hồi, context | `tests/test_gcp_pipeline.py` |
| `PgRag`, thu hồi nguồn | `tests/test_phase9c_focused.py`, `tests/test_product_scope.py` |
| Prompt, model, chi phí | `tests/test_phase8_unified_answer.py`, `tests/test_openai_provider.py` |
| Dựng index, migration | `tests/test_gcp_storage_elt.py` |
| Hạn mức | `web/tests/v12-dispatch.test.mjs`, `web/tests/v12-slots.test.mjs` |
| Hiển thị câu trả lời | `web/tests/ask-client.test.mjs`, `web/tests/d2-evidence.test.mjs` |

## CI

`.github/workflows/ci.yml` chạy khi push vào `main` hoặc mở PR: Python trên Ubuntu và Windows, web, image Docker, quét secret toàn lịch sử. CI không có PostgreSQL và gói tùy chọn `gcp`, nên ở đó 93 test Python bị skip.
