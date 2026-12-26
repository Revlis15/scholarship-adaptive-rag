# 12. Tham chiếu API

Sơ đồ: [`diagrams/api-interactions.mmd`](diagrams/api-interactions.mmd). Có hai lớp API: route của web cho trình duyệt, và API Python riêng tư chỉ web gọi được.

## Route của web

Mọi route thay đổi dữ liệu kiểm `Origin`. Lỗi có dạng `{"error": {"code", "message"}}`; lỗi giới hạn kèm `Retry-After`.

| Phương thức và đường dẫn | Đăng nhập | Vào | Ra |
|---|---|---|---|
| `POST /api/chat` | Không bắt buộc | `message` (≤ 1.000 ký tự), `programmeId`, `cycleId`, `threadId` hoặc `history` | Câu trả lời, trích dẫn, trạng thái lưu |
| `GET /api/threads` | Có | – | `threads` |
| `DELETE /api/threads` | Có | – | `deleted` |
| `GET /api/threads/[id]` | Có | – | `thread` với `messages` |
| `DELETE /api/threads/[id]` | Có | – | `deleted` |
| `GET /api/saved` | Có | – | `saved` |
| `POST /api/saved` | Có | `programmeId`, `cycleId` | `saved` |
| `DELETE /api/saved` | Có | `programmeId` | `saved` |
| `DELETE /api/account` | Có | `{"confirm": "DELETE"}` | `deleted` |
| `GET /api/health` | Không | – | `{"status": "ok"}` |
| `/api/auth/*` | – | NextAuth | – |

Mã lỗi của `POST /api/chat`: 403 sai Origin; 422 dữ liệu sai; 401 khách gửi `threadId`; 404 hội thoại không tồn tại hoặc của người khác; 429 `RATE_LIMITED`, `DAILY_LIMIT`, `BUSY`, `BUDGET_EXHAUSTED`; 503 `CAPACITY`; 502, 503, 504 từ provider. Xem `PROVIDER_STATUS` trong `web/app/api/chat/route.ts`.

## API Python

| Phương thức và đường dẫn | Xác thực | Ghi chú |
|---|---|---|
| `GET /healthz`, `GET /health` | Không | Tiến trình còn sống |
| `GET /readyz`, `GET /ready` | Không | 503 khi index hoặc model chưa nạp xong |
| `GET /api/v1/meta` | Assertion | Thông tin index, model, commit |
| `POST /api/v1/ask` | Assertion | Trả lời trích xuất, không gọi model ngôn ngữ |
| `POST /api/v1/provenance` | Assertion | Chỉ backend `postgres`: nguồn nào còn được dùng |
| `POST /api/v1/answer` | Assertion có dispatch | Luồng chat của sản phẩm |

Khi `SARAG_DEMO_ENABLED` không bật, chỉ có health và ready. Trên Cloud Run còn thêm một lớp IAM trước API.

### Assertion

JWT HS256, `iss=sarag-bff`, `aud=sarag-api`, sống 60 giây (`web/lib/assertion.mjs`, `src/sarag/app/auth.py`). Claim riêng của dispatch: `rid` mã giữ chỗ, `tok` số token đã giữ, `gen` chế độ model, `bdy` SHA-256 của body.

### Lỗi của `/api/v1/answer`

| HTTP | Mã | Nghĩa |
|---|---|---|
| 401 | `UNAUTHENTICATED` | Assertion thiếu, sai, hết hạn hoặc đã dùng |
| 403 | `AUTH_DENIED` | Principal không có trong `SARAG_TESTERS` |
| 403 | `DISPATCH_REQUIRED` | Không có giữ chỗ |
| 409 | `GENERATION_MODE_MISMATCH` | Web và API cấu hình model khác nhau |
| 409 | `DISPATCH_PAYLOAD_MISMATCH` | Body khác với bản đã ký |
| 409 | `DISPATCH_REPLAYED` | Assertion đã dùng |
| 413, 415 | `PAYLOAD_TOO_LARGE`, `UNSUPPORTED_MEDIA_TYPE` | Body quá lớn; không phải JSON |
| 422 | `BUDGET_TOO_SMALL`, `INPUT_INVALID` | Phần giữ chỗ không đủ; dữ liệu sai |
| 429 | `RATE_LIMITED`, `UPSTREAM_QUOTA_EXHAUSTED` | API nhận quá nhiều request; nhà cung cấp hết hạn mức |
| 502 | `OUTPUT_SCHEMA_INVALID` | Model trả sai định dạng |
| 503 | `RETRIEVER_UNAVAILABLE`, `REPLAY_STORE_UNAVAILABLE`, `MODEL_PROVIDER_ERROR` | Phụ thuộc không sẵn sàng |
| 504 | `UPSTREAM_TIMEOUT`, `DEADLINE_TOO_SHORT` | Hết thời gian |

Trình duyệt không thấy trực tiếp các mã này. `mapAnswerFailure` trong `web/lib/chat/rag-provider.mjs` đổi chúng thành mã `PROVIDER_*`.

### Kết quả của `/api/v1/answer`

`labels`, `action` (`ANSWER` hoặc `ABSTAIN`), `answer`, `citations`, `reason_code`, `scope`, `usage`, `provenance`, `diagnostics`. Web chỉ chuyển tiếp phần cần hiển thị (`publicAnswer`).
