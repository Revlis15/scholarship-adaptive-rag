# ScholarLens

Đồ án tốt nghiệp về tra cứu học bổng và trao đổi sinh viên tại HUST. **Khám phá** lọc chương trình, xem kỳ tuyển và lưu mục quan tâm. **Chat AI** nhận câu hỏi theo ngữ cảnh, hiển thị nguồn nếu có và hỗ trợ lịch sử theo tài khoản.

Next.js, React và TypeScript phục vụ giao diện, đăng nhập Google và API phía web. FastAPI với Python 3.12 xử lý hỏi đáp. PostgreSQL và pgvector lưu dữ liệu nghiệp vụ và chỉ mục ở các schema riêng. Adaptive RAG là hướng nghiên cứu của đồ án. Chạy ứng dụng local không khởi động thí nghiệm.

## Chạy lần đầu

Dùng PowerShell, uv, Python 3.12 và Node 22 với npm. Mở terminal ở gốc repo trong môi trường không có credentials. Cài một lần theo hai lockfile.

```powershell
uv sync --locked --extra gcp
npm --prefix web ci
```

Ở terminal thứ nhất, xác minh fixture rồi mở API trên loopback.

```powershell
.venv/Scripts/sarag verify-fixtures
.venv/Scripts/python -m uvicorn sarag.app.http:create_app --factory --host 127.0.0.1 --port 18371
```

Ở terminal thứ hai, chạy web và mở [trang local](http://127.0.0.1:18372).

```powershell
Set-Location web
node node_modules/next/dist/bin/next dev --hostname 127.0.0.1 --port 18372
```

[Kiểm tra API](http://127.0.0.1:18371/readyz) phải trả `ready=true`. Mặc định `demo_enabled=false`, chỉ có probe. Web có thể hiện khung trống khi publication đang chờ duyệt. Hai server trên chưa cấu hình OAuth, cơ sở dữ liệu hoặc chat thật. Dùng test synthetic để theo dõi hành vi mà không cần cấp quyền hay gọi model. Dừng từng server bằng Ctrl+C trước khi build. Chạy hai test dưới đây từ gốc repo.

```powershell
.venv/Scripts/python -m pytest -q tests/test_http_api.py
npm --prefix web run test:fixture
```

## Tìm đường trong repo

| Muốn làm gì | Bắt đầu ở đâu |
|---|---|
| Sửa màn hình hoặc request | [web/app](web/app/) và [web/lib](web/lib/) |
| Theo dõi API, xử lý tài liệu và đọc index | [src/sarag](src/sarag/) và [tests](tests/) |
| Chạy thử không cần dữ liệu thật | [fixtures](fixtures/) và [web/tests](web/tests/) |
| Hiểu cách đóng gói và cấu hình | [scripts](scripts/), [env](env/), [Dockerfile](Dockerfile), [web/Dockerfile](web/Dockerfile) |
| Phân biệt nghiên cứu với ứng dụng | [research](research/) có runner độc lập. `docs/review/` lưu biên bản nội bộ. `reports/` chứa đầu ra local. |

Đọc theo thứ tự sau.

1. [Lộ trình đọc source](docs/CODEBASE_GUIDE.md) để chọn file theo việc cần sửa.
2. [Luồng hệ thống](docs/SYSTEM_FLOWS.md) để đặt breakpoint từ nút bấm đến kết quả.
3. [Kiến trúc](docs/ARCHITECTURE.md) để hiểu quyền hạn, cấu hình, schema và ingestion.
4. [Phát triển local](docs/DEVELOPMENT.md) để chạy regression, build và xử lý lỗi.

Chỉ dùng dữ liệu synthetic để tập sửa. Không commit thông tin cá nhân, secret, RAW, Golden hoặc QREL. Kết quả local không xác nhận quyền công bố, trạng thái triển khai hay chất lượng mô hình.
