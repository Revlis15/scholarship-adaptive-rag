# GCP dev — Mốc 5: Cloud Run deployment

Ngày: 23/11/2026. Kết luận: **`DEPLOYED_PRIVATE — BOOT_SMOKE_PASS`**. Cả hai service đều private (`--no-allow-unauthenticated`).

| Service | URL | Revision | Cấu hình |
|---|---|---|---|
| `scholarlens-api` | `https://scholarlens-api-799956999127.asia-southeast1.run.app` (alias `…-ymldt56cyq-as.a.run.app`) | `scholarlens-api-00001-wdn` | Image digest `38695009…`, SA `sl-api-run`, 1 vCPU / 512 MiB, min 0 / max 1, concurrency 10, timeout 60 giây, startup CPU boost, startup probe `/health`, `SARAG_ENV=gcp-dev`, `SARAG_DEMO_ENABLED=false` |
| `scholarlens-web` | `https://scholarlens-web-799956999127.asia-southeast1.run.app` (alias `…-ymldt56cyq-as.a.run.app`) | `scholarlens-web-00001-8wd` | Image digest `35bed02e…`, SA `sl-web-run`, 1 vCPU / 1 GiB, min 0 / max 2, concurrency 20, timeout 60 giây, Cloud SQL `sl-dev-pg`, startup probe `/api/health`. Secret: `NEXTAUTH_SECRET`, `SARAG_DATABASE_URL` (pin version 1) |

Biến môi trường web:
- `NEXTAUTH_URL` = URL web ở trên;
- `CHAT_PROVIDER=gemini` (chưa có key);
- `SARAG_CLIENT_IP_MODE=auto`;
- `SARAG_API_URL` = `SARAG_API_IAM_AUDIENCE` = URL API;
- giới hạn chặt cho dev: guest 2 lượt/phút, 10 lượt/ngày; user 4/phút, 20/ngày; global guest 20/ngày; 20.000 token/ngày; `CHAT_GLOBAL_INFLIGHT=2`.

Chưa đặt `GOOGLE_CLIENT_ID`/`SECRET`, `GEMINI_API_KEY`, `SARAG_API_ASSERTION_KEY`; các mục này thuộc mốc 6.

## Smoke trên cloud

Gọi bằng identity token của owner, đặt trong `X-Serverless-Authorization`. Kết quả **18/18 PASS** ([log](gcp_dev_deploy_evidence/p4_06_cloud_smoke.log), [script](gcp_dev_deploy_evidence/cloud_smoke.sh)).

| Kiểm tra | Kết quả |
|---|---|
| Không có token | web 403, API 403 (private ingress hoạt động) |
| `GET /api/health` (web) | 200, lần đầu ~513 ms, lần sau ~180 ms |
| Guest `GET /` | 200, trang "Bản công khai đang chờ phê duyệt" (**publication gate còn hiệu lực trên Cloud Run**); CSP, `X-Frame-Options: DENY`, `nosniff`; không có `X-Powered-By` |
| `/api/chat` | Guest 503 `PROVIDER_NOT_CONFIGURED` (chưa có key); cross-origin 403 `CSRF_REJECTED`; field lạ 422 |
| Ẩn danh | `/api/threads`, `/api/saved` 401; `/api/ask` 401; `/api/account` GET 405 |
| API | `/health` và `/ready` 200; `/api/v1/ask` 404 (demo tắt) |
| `/healthz` trên API | **404 do front end của Google trả về** (trang lỗi HTML của Google): xác nhận path kết thúc bằng `z` bị chặn trên Cloud Run |

## Service-to-service

Job `scholarlens-s2s-check` chạy bằng image web, service account `sl-web-run` ([kết quả](gcp_dev_deploy_evidence/p4_07_s2s_check.txt)). Cơ chế giống `lib/server/gcp-id-token.mjs`.
- Metadata server trả ID token: `aud` = URL API, `email` = `sl-web-run@…`, TTL 3600 giây.
- Gọi API kèm `X-Serverless-Authorization` (và một `Authorization` của ứng dụng): **200**.
- Không có token: **403**. Token bị sửa: **401**.

## SEC-02 trên cloud: chưa kiểm được đầu-cuối

Thứ tự xử lý của `/api/chat` là provider → DB → publication → reserve. Khi chưa có Gemini key và manifest còn PENDING, request không bao giờ tới bước reserve/dispatch.

Phần có thể xác nhận trên cloud: bảng `chat_global_slots` (64 slot) và các migration SEC-02 đã áp. Bằng chứng hành vi SEC-02 vẫn là bộ test PostgreSQL thật ở local: unit 59/59, E2E 58/58, fault HTTP 9/9.

Muốn kiểm reserve, 429 và capacity trên cloud thì cần Gemini key và một cơ chế dữ liệu dev tổng hợp (xem mốc 6).

**Không thực hiện:** mở URL công khai, đổi publication, gọi Gemini.
