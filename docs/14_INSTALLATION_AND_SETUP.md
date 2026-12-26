# 14. Cài đặt và chạy

Đã kiểm trên Windows 11. macOS và Linux: CI chạy test Python và web trên Ubuntu; các script `.ps1` chưa kiểm ngoài Windows.

## Cần có

| Công cụ | Phiên bản đã kiểm |
|---|---|
| Python | 3.12.13 (uv tự tải nếu thiếu) |
| [uv](https://docs.astral.sh/uv/) | 0.11.21 |
| Node.js | 22.14.0 |
| PowerShell | 7 (chỉ cho script `.ps1`) |

## Cách nhanh trên Windows

```powershell
pwsh scripts/setup.ps1          # cài thư viện theo lockfile
pwsh scripts/start-local.ps1    # build lần đầu rồi mở http://127.0.0.1:4402
pwsh scripts/stop-local.ps1     # dừng, chạy ở cửa sổ khác; hoặc Ctrl+C
pwsh scripts/verify-local.ps1   # kiểm tra
```

`start-local.ps1` chạy **giao diện và BFF thật** với database PostgreSQL nhúng. API trả lời là **bản giả**: mọi câu hỏi nhận câu trả lời mẫu, ghi rõ không phải thông tin học bổng. Không cần API key, không gọi model, không tốn phí. Đổi người dùng thử bằng `/__local/guest`, `/__local/account`, `/__local/admin`.

## Cài thủ công

```sh
uv sync --locked --extra gcp
npm --prefix web ci
```

**Giao diện, chế độ phát triển.** Khám phá dùng được; chat và đăng nhập báo chưa cấu hình:

```sh
npm --prefix web run dev -- --hostname 127.0.0.1 --port 18372
```

**API.** `/readyz` trả `"ready":true`:

```sh
uv run --no-sync python -m uvicorn sarag.app.http:create_app --factory --host 127.0.0.1 --port 18371
```

**Pipeline hỏi đáp thật trên tài liệu tổng hợp**, với embedding và model giả:

```sh
uv run --no-sync sarag verify-fixtures
uv run --no-sync sarag ask-sandbox "Hồ sơ cần nộp gồm những gì?" --embedder test-hashing --llm test-extractive
```

## Biến môi trường

File mẫu: [`.env.example`](../.env.example) cho API và job, [`web/.env.example`](../web/.env.example) cho web. Giá trị web đặt trong `web/.env.local` (Git bỏ qua). API đọc biến từ shell, không nạp file `.env`.

| Muốn có | Cần | Biến chính |
|---|---|---|
| Đăng nhập Google | OAuth client của bạn | `NEXTAUTH_URL`, `NEXTAUTH_SECRET`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` |
| Hội thoại, hạn mức | PostgreSQL | `SARAG_DATABASE_URL` |
| Chat | API key của model. **OpenAI tính phí** | Web: `CHAT_PROVIDER=rag`, `SARAG_RAG_GENERATION_LABEL`. API: `SARAG_GENERATION_PROVIDER`, `OPENAI_ENABLED`, `OPENAI_MODEL`, `OPENAI_API_KEY`, `OPENAI_DAILY_USD_CAP`, `OPENAI_TOTAL_USD_CAP`, `GEMINI_API_KEY` |
| Câu trả lời có nguồn | PostgreSQL + pgvector, index tự dựng, trọng số BGE-M3 | `SARAG_RAG_BACKEND=postgres`, `SARAG_RAG_DATABASE_URL`, `SARAG_RAG_INDEX_ID`, `SARAG_RAG_PIPELINE`, `SARAG_RAG_PUBLICATION_APPROVED_INDEX` |
| Web gọi API | Khóa ngẫu nhiên chung | Web: `SARAG_API_URL`, `SARAG_API_ASSERTION_KEY`, `SARAG_RAG_PRINCIPAL`. API: `SARAG_DEMO_ENABLED=true`, cùng khóa, `SARAG_TESTERS` (chứa principal đó), `SARAG_REPLAY_DATABASE_URL` |

Bộ giá trị đầy đủ đang dùng nằm trong `deploy/product/deploy_private.ps1`. Phần chat thật **chưa được dựng lại và kiểm** trên máy cục bộ trong đợt phát hành này.

Không thể dựng lại đầy đủ sản phẩm chỉ từ repository này, vì tài liệu nguồn và index không được công bố.

## Gặp lỗi

| Dấu hiệu | Xử lý |
|---|---|
| `uv` hoặc `npm` không tìm thấy | Cài rồi mở lại cửa sổ lệnh |
| Lỗi đường dẫn quá dài khi clone | `git config --global core.longpaths true` |
| `sarag ask-sandbox` báo `INTERNAL_ERROR` khi ghi kết quả ra file trên Windows | Đặt `$env:PYTHONUTF8 = '1'` trước khi chạy |
| Cổng đang bận | `scripts/start-local.ps1 -Port 4410` |
| API trả 404 cho `/api/v1/ask` | `SARAG_DEMO_ENABLED` đang tắt (mặc định) |
| Chat trả 503 trong chế độ phát triển | `CHAT_PROVIDER` hoặc database chưa cấu hình; dùng `start-local.ps1` để xem luồng |
| PowerShell chặn script | Chạy `pwsh -File scripts/setup.ps1` hoặc dùng cách thủ công |
