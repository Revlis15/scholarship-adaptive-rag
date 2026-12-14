# Đơn giản hóa ScholarLens ngày 14/12/2026

**CODEBASE_SIMPLIFICATION_COMPLETE_WITH_LIMITATIONS** trên `refactor/software-engineering-optimization-20261213`. Điểm đầu `a2dc7443e871404b43a5f4613e22336ca0f0ca27`, worktree `ScholarLens-System-Optimization` sạch. Commit `8f7c52b` sửa ứng dụng và bổ sung test. `7732f29` hoàn tất kiểm tra provenance. Commit chứa báo cáo này chỉ sửa tài liệu. Dùng `git diff --name-status a2dc744 HEAD` để đối chiếu danh sách.

## Owner nên bắt đầu ở đâu?

Mở [README](../../README.md), rồi [CODEBASE_GUIDE](../CODEBASE_GUIDE.md). Thử lần theo `Card` → chọn kỳ → `Controller.ask`. Ghi lại URL mà client sẽ gọi trước khi đọc [SYSTEM_FLOWS](../SYSTEM_FLOWS.md). Sau đó xem [ARCHITECTURE](../ARCHITECTURE.md) và [DEVELOPMENT](../DEVELOPMENT.md). Cách tự kiểm tra hữu ích là giải thích được vì sao có thể thấy câu trả lời nhưng chưa có lịch sử lưu trong DB.

## Cấu trúc và thay đổi

| Trước | Sau | Lý do |
|---|---|---|
| `web/app`, `web/lib`, `web/tests` | Giữ vị trí. `app/r3/controller.ts` tách `restoreTurns` khỏi `openThread`. `lib/r3/model.ts` giải thích tên state cũ. | Đọc request, cancellation và điều hướng liền mạch. Kiểu `StoredMessage` và `Turn[]` cho phép bỏ ép kiểu kết quả. Vẫn dùng provider được lưu. |
| `src/sarag/app/http.py` | Sáu cặp biến tùy chọn và field trong một bảng tại `ApiSettings.from_env`. Chuyển rate sang int riêng. Ba điểm bắt lỗi dùng `ValueError`. | Giữ mặc định nếu rỗng. Pydantic ValidationError kế thừa ValueError trong lock hiện tại. Vẫn kiểm model và trả 422. |
| `tests/test_http_api.py` và `web/tests/history-lifecycle.test.mjs` | Bổ sung trường hợp biên cấu hình, ghép cặp thiếu, kỳ khác chương trình và provenance. | Kiểm hành vi có thể quan sát. |
| `web/tests/phase9c-remediation.test.mjs` | Giữ kiểm tra view và route. Chuyển hai kiểm tra phụ thuộc tên biến sang kiểm tra giá trị thực ở test lịch sử. | Lần đầu suite web báo một lỗi do regex đòi `a.provider`. Test mới kiểm provider chưa biết, nhãn rỗng và đủ hai nhãn Gemini. |
| `web/package.json` | `test` dùng `test:fixture` cộng ba file metadata, unit và publication. | Đối chiếu danh sách trước/sau cho cùng 22 file. Chỉ còn một danh sách chung 19 file. E2E riêng giữ nguyên. |
| `README.md` dài và `docs/SCHOLARLENS_SYSTEM_ARCHITECTURE.md` | README dẫn vào bốn tài liệu ở `docs/`. Chuyển phần kiến trúc sang `ARCHITECTURE.md`. Giữ liên kết chuyển tiếp ở tên cũ vì biên bản lịch sử có tham chiếu. Chuyển hướng dẫn harness và đóng gói sang `DEVELOPMENT.md`. Thêm `CODEBASE_GUIDE.md` và `SYSTEM_FLOWS.md`. | Tách đọc code, lần request, tra cấu hình và vận hành. Không sửa biên bản cũ. |

Không đổi tên, xóa hoặc di chuyển source, migration, fixture hoặc script. `src/sarag/{domain,adapters,storage,pipeline,jobs}`, `research/`, `env/`, `scripts/`, `fixtures/` và `reports/` vẫn giữ vai trò cũ. Không có thay đổi source ở các nhóm này. Giữ tách biệt mã nghiên cứu, hồ sơ `docs/review/` và output bỏ qua bởi Git.

## Đo trước và sau

Phạm vi đếm là file Git có đuôi py, ts, tsx, mts, mjs, js, sql, ps1, sh, yml, yaml, toml, json và Dockerfile, bỏ tên chứa lock và cây docs, fixtures, web/content, research. Có test, manifest công bố và cấu hình. So sánh với `a2dc744` bằng cách đếm dòng vật lý kể cả dòng trống, không phải LOC nghiệp vụ.

| Chỉ dấu | Trước | Sau |
|---|---:|---:|
| File trong phạm vi và số thư mục cha sâu nhất tính từ root | 293 / 5 | 293 / 5 |
| Dòng vật lý | 51.902 | 51.988 |
| Khối 10 dòng trùng nguyên văn, tính lượt dư kể cả cửa sổ chồng nhau trong py, ts, tsx, mjs | 33 | 33 |
| Nút If và For trong AST của ApiSettings.from_env | 8 | 3 |
| Dòng openThread đến trước deleteThread, bỏ dòng trống ngoài cùng | 32 | 19 |
| Lượt ghi đường dẫn tests/ trong npm scripts | 46 | 27 |
| Cài dependency app / tiến trình để chạy web và API | 2 / 2 | 2 / 2 |

Số dòng tăng chủ yếu do thêm test và trình bày từng trường của turn. Một phần trách nhiệm chuyển hàm, độ phức tạp toàn chương trình chưa được đo. Không giảm số biến cấu hình hay số bước hệ thống cần. README nay đưa ra một cặp lệnh khởi động có kết quả mong đợi và phân biệt ba đường chạy probe, test cục bộ và runtime có quyền.

Không thấy file trùng nguyên văn dài hơn 10 dòng trong tập đếm. Các đoạn tương tự ở fixture test, chữ ký `consume` trong replay và đối chiếu Gold không đủ cơ sở để gộp trách nhiệm. Git chỉ theo dõi một `fixtures/synthetic/gold_adapter_cases.jsonl`. Không gỡ dependency. `starlette.testclient.httpx.__name__` trả `httpx2` và `react-dom` là peer của Next trong lock. Không phát hiện import bỏ quên bằng Ruff và kiểm TypeScript bổ sung. Phép quét không chứng minh mọi export hoặc script đều có người dùng bên ngoài. Không đo hay suy diễn tăng tốc.

## Bằng chứng regression local

Windows, Python 3.12.13, Node 22.14.0, npm 11.18.0. Xuất snapshot từ Git vào thư mục tạm riêng trong worktree. Không mang .env hoặc node_modules vào bản xuất. Dùng venv riêng đã có, chỉ định src của bản xuất cho pytest. Web cài riêng từ cache npm offline theo lock. Không lấy số pass của đợt trước cộng vào.

| Kiểm tra | Kết quả |
|---|---|
| Trước và sau tách hàm | 24 test HTTP API và 2 test lifecycle đạt ở cả hai lần. Sau cập nhật C7 chạy lại 2 lifecycle và 12 remediation đều đạt. |
| Python trên bản xuất `8f7c52b` | 655 đạt, 77 bỏ qua vì thiếu DB thử riêng. Sau đó chỉ thay hai test web và tài liệu. |
| Ruff check, format --check, mypy strict | Đạt. Format 138 file, mypy 85 file. `uv lock --check --offline` đạt, sync --check xác nhận 56 package đã khớp. Không cài lại Python từ đầu. |
| Import, CLI | Nạp được ba entry point. Help của sarag và sarag-job, verify-fixtures, ingest t06_table_ok --chunk thành công. |
| Web trên bản xuất `7732f29` | npm ci offline cài 64 package. Typecheck, kiểm noUnusedLocals và noUnusedParameters, Next production build đạt. Gate kiểm 281 file build, publication vẫn pending. |
| npm test | 239 đạt, 3 bỏ qua cần PostgreSQL thật. |
| npm run test:fixture | 195 đạt, 3 bỏ qua. Đây là tập con. Lần chạy trên bản xuất cũ còn lỗi regex C7 được loại khỏi kết luận. |
| HTTP E2E | 62 đạt, 1 bỏ qua vì PGlite không kiểm được statement_timeout của server. |
| Khởi động local | Uvicorn loopback 18371 trả ready=true, demo_enabled=false. Next dev loopback 18372 trả HTTP 200. Đã đóng hai tiến trình do đợt này mở. |
| Repository | Kiểm tra hygiene, git diff --check và đích liên kết Markdown tương đối của bộ tài liệu. |

## Giới hạn

Không thay storage, không chạy PostgreSQL thật. Chưa xác minh trình duyệt desktop/mobile bằng hình ảnh, OAuth thật, deploy, tích hợp provider thật hoặc tái cài Python từ máy trắng. Build dùng metadata đã version hóa của web và kiểm gate, không chạy trên corpus nghiên cứu. Smoke local không phải phiên chat thật. Không chạy harness, không tính metric nghiên cứu và không kiểm chứng lại kết quả thực nghiệm. Không thay cloud, branch khác, approval, dataset hoặc artifact. Chưa merge hoặc push.
