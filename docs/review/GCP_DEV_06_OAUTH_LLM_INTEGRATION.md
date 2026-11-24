# ScholarLens GCP dev · Phase 6 OAuth và LLM

24/11/2026 · `scholarlens-dev` (`799956999127`) · Owner account `nguyenxnghia151@gmail.com`.

| Hạng mục | Trạng thái |
|---|---|
| Google OAuth | **PASS** (Phase 6B). Owner đăng nhập thật bằng tài khoản test trên `scholarlens-web-b66e1d0`, `google-client-secret:3`. Đăng xuất rồi đăng nhập lại dùng lại đúng bản ghi. Không có quyền admin. |
| Gemini Free Tier | **BLOCKED** cho kết nối thật. Đã đối chiếu: project `gen-lang-client-0094852840` (thuộc tài khoản Google khác của owner), Free tier, chưa bật billing; key gọi được metadata `gemini-3.1-flash-lite` (version `3.1-flash-lite-05-2026`). Còn thiếu RPM/TPM/RPD. |
| OpenAI | **BLOCKED** cho kết nối thật. Key gọi được metadata `gpt-6-luna`; credit khoảng USD 2 và quyền chạy tối đa 2 prompt (≤ USD 0,05) theo owner. Còn thiếu Project ID và spend limit. |

## Phase 6B (24/11/2026)

Evidence: [preflight](gcp_dev_deploy_evidence/p6b_01_preflight.md) · [nguyên nhân và bản sửa](gcp_dev_deploy_evidence/p6b_02_oauth_ui_fix.md) · [nghiệm thu](gcp_dev_deploy_evidence/p6b_03_oauth_acceptance.md).

1. **Bảo vệ callback trong log.** Thêm exclusion `web-oauth-callback-request-query` vào sink `_Default`. Exclusion chỉ khớp request log Cloud Run của `scholarlens-web` có `/api/auth/callback/` trong URL. Kiểm bằng marker vô hại:
   - callback không được lưu;
   - request đối chứng `/api/health` vẫn được lưu.
   
   Sau các lần đăng nhập thật, có 0 entry callback được lưu và 0 entry khớp mẫu code, token hoặc secret. Request logging và audit logging không bị tắt.
2. **Nguyên nhân đăng nhập thất bại.**
   - `google-client-secret:2` chứa Client ID, còn `:1` chứa cả file JSON của client. Google trả `invalid_client` ở bước đổi code, nên log ứng dụng chỉ ghi `OAUTH_CALLBACK_ERROR`.
   - Version `:3` chỉ chứa trường `client_secret`, lấy từ `:1` qua pipe, không in ra.
   - CSP, CSRF, cookie, `NEXTAUTH_URL` và redirect URI đều đúng.
   - Icon Google hỏng là do trang provider mặc định của NextAuth lấy logo từ `authjs.dev` mà CSP không cho phép.
3. **Giao diện (commit `b66e1d0`).**
   - Khi publication chưa duyệt, ứng dụng vẫn hiện giao diện chính, dựng từ snapshot rỗng chỉ gồm hằng số.
   - Khám phá có empty state; Chat báo chưa khả dụng.
   - Mọi nút đăng nhập gọi thẳng `signIn("google")`. Có thông báo tiếng Việt khi người dùng hủy hoặc Google báo lỗi.
   - Kiểm local: unit 183/183, e2e 57/57; Puppeteer đạt trên desktop và mobile, 0 ID HUST trên trang.
4. **Dọn dẹp.**
   - Disable `google-client-secret` v1 và v2.
   - Xóa revision `scholarlens-web-oauth-6b`: đây là revision duy nhất trỏ tới v2, và OAuth của nó hỏng.
   - Web về private lúc 07:37:28Z; trước đó mở cho `allUsers` từ 07:05:27Z.
5. **Chưa kiểm trên cloud:**
   - **Saved/history có dữ liệu:** chưa kiểm, vì publication đang chặn.
   - **Xóa tài khoản qua `/api/account`:** chưa kiểm. Bản ghi tài khoản test vẫn được giữ.
   - **Cancel OAuth:** chỉ kiểm logic hiển thị bằng code; không có lượt hủy thật trong log.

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
