# ScholarLens GCP dev · Phase 6 OAuth và LLM

24/11/2026 · `scholarlens-dev` (`799956999127`) · Owner account `nguyenxnghia151@gmail.com`.

| Hạng mục | Trạng thái |
|---|---|
| Google OAuth | **BLOCKED** cho browser login/session/logout thật. Owner cung cấp Client ID. Console đã có redirect Cloud Run và callback Netlify, Publishing Status Testing, danh sách test users trống. |
| Gemini Free Tier | **BLOCKED** cho kết nối thật. Owner xác nhận Free Tier và secret `gemini-api-key:1`. Project sở hữu credential, model availability và quota hiệu lực chưa được đối chiếu. |
| OpenAI | **BLOCKED** cho kết nối thật. Secret `openai-api-key:1` ENABLED, USD 2 credit theo owner. OpenAI project, quyền dùng model và spend limit chưa được xác minh. |

## OAuth

Client `ScholarLens Web` dùng ID công khai `799956999127-r53sbvpa4e3g3nin5qjq264eqno4q616.apps.googleusercontent.com`. Cả Console redirect và `NEXTAUTH_URL` dùng host chuẩn `scholarlens-web-799956999127.asia-southeast1.run.app`. Secret version 1 và 2 đều ENABLED. Owner cần xác nhận version tương ứng với client. Chỉ đọc Secret Manager metadata và IAM.

Auth.js trong revision code dùng Google với PKCE và state mặc định, session JWT, cookie HTTPS Secure/HttpOnly/SameSite=Lax và không cấp admin nếu server allowlist rỗng. App logger chỉ ghi mã lỗi. Auth routes có `Referrer-Policy: no-referrer`. Trang publication pending GCP có thể hiển thị đăng nhập hoặc đăng xuất khi OAuth được cấu hình. Publication tiếp tục khóa nội dung và approval artifact.

Google trả OAuth code trong query trên redirect. Evidence trước đó có innocuous marker xuất hiện trong Cloud Run request log mặc định. Trước real login, xác minh việc xử lý callback query trước khi ghi vào log lưu trữ bằng filter scope hẹp hoặc callback transport đã kiểm chứng, rồi kiểm lại bằng marker vô hại. Sink exclusion ngăn lưu/routing tới đích được chọn sau khi log được Cloud Logging nhận. Sau khi owner xác nhận test user/secret, kiểm callback, cookie và admin trước khi mở Web tạm thời nếu cần. Trả Web về private sau smoke. [Google OAuth redirect](https://developers.google.com/identity/protocols/oauth2/web-server) · [Cloud Run logs](https://docs.cloud.google.com/run/docs/logging) · [Logging routing](https://docs.cloud.google.com/logging/docs/routing/overview)

## Live model calls

| Provider | Model ứng viên | Model đã gọi | API calls | Input/output | Latency | Cost |
|---|---|---|---:|---|---|---|
| Gemini | `gemini-3.1-flash-lite` | Chưa có | 0 | 0/0 | Chưa có | USD 0 từ smoke |
| OpenAI | `gpt-6-luna` | Chưa có | 0 | 0/0 | Chưa có | USD 0 từ smoke. Chưa đối soát usage/billing project. |

Tại preflight, `generativelanguage.googleapis.com` chưa bật trong `scholarlens-dev`, còn API Keys list của project trong checkpoint trước trả rỗng. Việc nạp key vào Secret Manager dev xác nhận nơi lưu trữ. Project sở hữu credential cần được đối chiếu ở AI Studio. Owner yêu cầu giữ mock-only cho đến khi xác minh project, quota và chi phí của cả hai provider. Model fallback tự động không có. OpenAI key chưa gắn vào Web hoặc API. Secret policy OpenAI vừa xác minh chỉ cấp `roles/secretmanager.secretAccessor` cho `sl-web-run`.

Adapter và quota được kiểm bằng mocks. Cloud connectivity provider, DB-backed SEC-02, Chat API end-to-end và RAG end-to-end có tiêu chí riêng trong báo cáo checkpoint. Guest Chat vẫn bị chặn theo manifest pending.
