# ScholarLens GCP Dev v1.2 · Báo cáo Milestone 6

23/11/2026 · `scholarlens-dev` · **BLOCKED** cho OAuth, Gemini và SEC-02 cloud end-to-end.

Đã đối chiếu tám báo cáo GCP dev và evidence. Archive có 43 file, trùng nội dung từng file với bản đã bung. Truy vấn live dùng account `nguyenxnghia151@gmail.com` và project `scholarlens-dev`, number `799956999127`, trạng thái `ACTIVE`.

| Hạng mục | Kết quả hiện tại |
|---|---|
| OAuth | **BLOCKED**. Negative smoke qua IAM đạt. Chờ callback Cloud Run được đăng ký, thiết lập test user, xác nhận secret version và bảo vệ log trước browser login thật. |
| Gemini | **BLOCKED**. 0 prompt, 0 token thực tế và USD 0 chi phí từ lượt smoke này. Latency và provider HTTP status chưa có. Project sở hữu key, quota, billing tier/spend cap và quyền chạy đang chờ xác minh. |
| Cloud Run web | **PRIVATE** qua IAM, `scholarlens-web-00001-8wd` ready, 100% traffic. |
| Cloud Run API | **PRIVATE** qua IAM, `scholarlens-api-00001-wdn` ready, 100% traffic. |
| SEC-02 cloud | **BLOCKED** ở provider config và publication. Fixture design đã có. Evidence cũ xác nhận migrations và 64 global slots. Chưa xác nhận reservation/dispatch đầu-cuối trên Cloud SQL. |
| IAM | Hai service, bảy job chạy bằng các service account riêng. Default Compute SA còn `roles/editor`. Policy Simulator chưa sẵn sàng. |
| Cloud SQL | `sl-dev-pg` RUNNABLE, PostgreSQL 17, `db-f1-micro`, TLS `ENCRYPTED_ONLY`. Không thấy restart trong cửa sổ đo. |
| Billing actual | Cloud Billing Reports nhóm theo Project, kỳ 01–23/11/2026, chưa có hàng `scholarlens-dev`. Ngân sách đã tạo 800.000 VND/tháng theo evidence. Dự toán lịch sử 13,3–14,5 USD/tháng. |

## OAuth và kiểm tra bảo mật

- Google Auth Platform xác nhận OAuth client Web application `ScholarLens Web`, ID `799956999127-r53sbvpa4e3g3nin5qjq264eqno4q616.apps.googleusercontent.com`, đối tượng External và trạng thái Testing. Danh sách test users rỗng tại thời điểm đọc. URI hiện có trỏ tới Netlify. Owner cần lưu thêm `https://scholarlens-web-799956999127.asia-southeast1.run.app/api/auth/callback/google`.
- Secret Manager hiển thị `google-client-secret` versions 1 và 2 và `gemini-api-key` version 1, đều `ENABLED`. Đã kiểm metadata version và grant của runtime, không truy xuất payload. Version mới nhất chỉ là ứng viên cho tới khi owner xác nhận nó khớp client hiện hành. `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GEMINI_API_KEY` và `GEMINI_MODEL` chưa gắn vào web revision.
- `NEXTAUTH_URL` đúng URL chuẩn dev. `/api/auth/providers` trả 200, URL signin và callback khớp URL chuẩn. `/api/auth/session` trả session rỗng. Callback thiếu code trả 302 tới luồng lỗi auth, tách biệt với publication gate. POST signin và signout thiếu CSRF quay về route auth nội bộ. Cookie CSRF và callback-url có Secure, HttpOnly, SameSite=Lax. Package Auth.js trong image revision cấu hình Google kiểm `pkce` và `state`, với cookie state/PKCE TTL 900 giây, Secure, HttpOnly và SameSite=Lax. Cookie phiên mặc định có cùng ba thuộc tính. Chưa phát cookie phiên qua đăng nhập thật, chưa kiểm logout có session.
- Owner IAM token vào được web/API health (200). Cả hai service trả 403 cho health khi thiếu Cloud Run identity. Web guest có IAM vẫn thấy trang publication pending. Route threads, saved, xóa account và ask trả 401 với guest. Chat trả 403 khi cross-origin, 422 cho field lạ, và 503 `PROVIDER_NOT_CONFIGURED` cho payload hợp lệ. Revision không cấu hình `SARAG_ADMIN_PREVIEW_EMAILS`. Cấp quyền user thường cần kiểm lại sau login thành công.
- Request query marker vô hại xuất hiện trong Cloud Run request log. Sink `_Default` chưa có exclusion. URL callback mặc định có thể mang code và state. Trước login thật, cần cơ chế đã được review để URL ghi log không mang thông tin xác thực, cùng logger Auth.js chỉ ghi mã lỗi, không ghi error metadata. Exclusion của sink chỉ lọc routing sau ingest. Xác minh bằng marker vô hại đi qua cùng callback transport và kiểm cả access logs lẫn app logs trước khi dùng credentials thật. [Cloud Run logging](https://docs.cloud.google.com/run/docs/logging) · [HttpRequest fields](https://docs.cloud.google.com/logging/docs/reference/v2/rest/v2/LogEntry#HttpRequest) · [Cloud Logging routing](https://docs.cloud.google.com/logging/docs/routing/overview)

Sau khi owner hoàn thành Console, gắn ID và Secret Manager version đã xác nhận trên web dev bằng revision mới giữ IAM. Kiểm 403 ẩn danh, publication pending, redirect chính xác, cookie attributes, CSRF, state và PKCE trước login. Web hiện có ingress `all` và yêu cầu Cloud Run IAM. Nếu browser smoke cần mở web dev, chỉ đề xuất sau negative smoke và xác minh cơ chế chống lưu code. Chỉ thay đổi khi owner đồng ý rõ ràng. Hoàn tất smoke với tài khoản thường bằng session, saved/history, logout và xác minh không có admin preview. API giữ private.

## Gemini và cost gate

`scholarlens-dev` chưa bật `generativelanguage.googleapis.com`. API Keys list trong project trả rỗng. Secret Manager project chứa version chưa chứng minh project sở hữu key. AI Studio cho account đang dùng chuyển đến onboarding và yêu cầu điều khoản, nên chưa đọc được quota live. Cần project ID/number và tên credential từ owner, rồi đối chiếu API restriction, RPM/TPM/RPD, tier và spend cap từ AI Studio của project đó. [Rate limits](https://aistudio.google.com/docs/rate-limits) · [Gemini billing](https://aistudio.google.com/docs/billing)

`gemini-3.1-flash-lite` là ứng viên stable. Mức standard trả phí là USD 0,25/M input token văn bản và USD 1,50/M output token gồm thinking. Một smoke được duyệt có thể đặt tối đa 512 input và 128 output token mỗi lượt, không tools/grounding, không retry, theo dõi tối đa hai lần gọi. Trần dự toán theo các giới hạn này là USD 0,00064 cho hai lượt nếu model, tier và token caps khớp. Khi có response, ghi latency, status, prompt/candidate/thought/total token và tính actual estimate từ usage. Giữ dữ liệu đầu vào tổng hợp. [Model](https://aistudio.google.com/docs/models/gemini-3.1-flash-lite) · [Pricing](https://aistudio.google.com/docs/pricing#gemini-3.1-flash-lite)

## IAM, phụ thuộc và rollback

| Service account | Workload hiện tại | Quyền đối chiếu |
|---|---|---|
| `sl-web-run` | `scholarlens-web`, `scholarlens-s2s-check` | Cloud SQL Client, accessor của web DB/NextAuth/OAuth/Gemini secrets, Run Invoker riêng trên API |
| `sl-api-run` | `scholarlens-api` | Không thấy project role trực tiếp, không có grant trong secret policies đã kiểm |
| `sl-elt-job` | `scholarlens-elt`, `scholarlens-rag-check` | Cloud SQL Client, accessor của RAG runtime DB URL, Object Viewer và Object Creator trên bucket artifacts theo IAM live |
| `sl-migrator` | `scholarlens-db-check`, `scholarlens-db-roles`, `scholarlens-rag-migrate`, `scholarlens-web-migrate` | Cloud SQL Client, accessor của hai migration URLs và hai runtime role password secrets |

Không thấy Cloud Run worker pools. Không có audit entries cho default Compute principal trong truy vấn 30 ngày, với project policy không có Data Access audit overrides. Kiểm kê dựa trên Cloud Run project-wide. Compute Engine, Cloud Asset và Policy Simulator APIs hiện tắt nên chưa có bằng chứng đủ rộng về phụ thuộc ngoài Cloud Run. Simulator trả `SERVICE_DISABLED` với policy giả lập bỏ đúng binding Editor, chưa áp dụng policy.

Khi owner duyệt bước đánh giá tiếp theo, chạy Policy Simulator hoặc hoàn tất inventory ở phạm vi project cùng audit coverage. Nếu đủ evidence và owner duyệt thay đổi, lưu policy với etag, ghi lại principal/binding trước thao tác, rồi gỡ đúng binding Editor của default Compute SA. Kiểm web/API health và danh tính workload ngay sau thay đổi. Rollback bằng cách khôi phục riêng binding Editor cho cùng service account trên policy hiện hành. Không xóa service account. [Policy Simulator](https://docs.cloud.google.com/policy-intelligence/docs/simulate-iam-policies)

## Cloud SQL và technical debt

Cloud Monitoring ghi aggregate memory utilization 100%. Tại 15:44 UTC, breakdown là Usage 10,5%, Cache 7,0%, Free 82,5%, với Usage cao nhất 12,9% trong mẫu. Backend `scholarlens` là 0 lúc 15:43 UTC, cao nhất 1 kể từ khi có mẫu. `cloudsqladmin` có 2. `max_connections=25` theo DB check trước đó. Tới 15:49 UTC, 72/72 mẫu `database/up` ở trạng thái up. SQL operations chỉ có create instance/database/user. Log scan ghi một startup ở 14:37 UTC lúc provisioning và không thấy OOM. Các mẫu cách 60 giây và smoke tải thấp. [Cloud SQL metrics](https://docs.cloud.google.com/sql/docs/postgres/admin-api/metrics)

`sarag-job bootstrap-roles` đưa grants đã xác minh vào repository. Chạy sau cả hai bộ migration từ job `sl-migrator`, với migration DSN ở `SARAG_RAG_DATABASE_URL` và password runtime từ Secret Manager ở `APP_PW`/`RAG_PW`. Bước bootstrap khóa cùng RAG migration, đổi grants trong một transaction, bảo vệ migration ledgers, và từ chối role đã có quyền vượt scope. Runtime ELT sở hữu `rag.chunk_embeddings` và có `CREATE` trong `rag` để tạo HNSW. Runtime web chỉ có quyền ứng dụng cần trên `public`.

Kiểm trên PostgreSQL 17 + pgvector cục bộ đã đạt cho hai lượt bootstrap đồng thời, runtime logins, ledger isolation, effective grants ngoài scope, default grants, HNSW do `sl_rag` tạo và rollback transaction khi quyền hiện hữu sai scope. Bộ test publication, security và dispatch hiện có đạt 38/38 với PostgreSQL cục bộ. Ruff lint, định dạng và `git diff --check` đều đạt. Bản bootstrap mới chưa chạy trên Cloud SQL dev. Migration files hiện hành giữ nguyên.

## Điều kiện hoàn tất

- Owner hoàn tất và xác nhận OAuth client, test user và version. Có evidence OAuth login/session/logout và user thường không có admin. Hoàn tất kiểm soát callback logging. Web chỉ mở public khi owner chấp thuận.
- Xác minh Gemini project, restriction, quota, model và cost cap. Có owner approval và evidence cho tối đa hai synthetic prompts.
- Owner duyệt manifest synthetic và SEC-01 trước khi triển khai. Chạy ma trận SEC-02 với Cloud SQL thật theo [thiết kế Synthetic Dev Profile](GCP_DEV_06_SYNTHETIC_PROFILE_DESIGN.md).
- Hoàn tất IAM impact assessment và owner approval cho mọi thay đổi IAM. Hoàn tất publication approval riêng cho HUST và security acceptance trước khi gọi production-ready.
