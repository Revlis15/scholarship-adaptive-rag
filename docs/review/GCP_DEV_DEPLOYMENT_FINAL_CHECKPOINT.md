# ScholarLens v1.2 · GCP dev Phase 6 checkpoint

24/11/2026 · `GCP_DEV_PRIVATE_REVISION_VERIFIED_LIVE_OAUTH_LLM_BLOCKED`

Account `nguyenxnghia151@gmail.com`, project `scholarlens-dev` (`799956999127`), region `asia-southeast1`. Đối chiếu tám báo cáo và 43 file evidence từ checkpoint trước. Baseline `65af066` và `2b376b0` nằm trong ancestry. Branch `deploy/gcp-dev-v1.2`.

## Artifact và traffic

| Workload | Commit và image | Trạng thái cuối |
|---|---|---|
| Cloud Run Web | `f14c9615d99ed08d44161749faa51ca11be26ba4` · `sha256:ec60906b84c57cb9d1bc7aca2899180c5b2ff3132e97dcb80d6e8312aa6bdedf` | `scholarlens-web-phase6-f14c961` ready, 100%, private. `GET /api/health` anonymous 403. |
| Cloud Run API | `2b376b08b2726776ee1101fd18b91c73d8e8b29b` · `sha256:38695009afc17262eaa5f11abb96c43803b978b543f5022108e5d0213998cef5` | `scholarlens-api-00001-wdn` ready, 100%, private. `GET /health` anonymous 403. |
| Rollback Web | `2b376b0` · `sha256:35bed02ea415c4f4c1f4ddf626a555d34f0edbd5285a0d7557751541c72be224` | `scholarlens-web-00001-8wd` giữ lại, có thể đưa traffic về revision này. |
| S2S job | Execution `scholarlens-s2s-check-cwf6b` dùng image Web Phase 6 | Completed. Job đã trở về image, command, args, env, volumes và identity baseline. |

Build cả Web và API từ `git archive` của commit `f14c961`. Web được kiểm local, push Artifact Registry dev và promote từ tag 0%. Tag tạm đã gỡ. Image API mới chỉ build/startup local vì composition generation production chưa nối vào FastAPI. Git checkpoint local. Cloud Rollout dùng digest, không dùng tag. Không cập nhật migration files, không chạy lại migrations cloud.

## Kết quả xác minh

| Hạng mục | Kết quả |
|---|---|
| Kiểm thử local | Web 83/83, Python 23/23, Ruff và diff check đạt. Hai container build và startup đạt. Mock local chạy với PostgreSQL 17 + pgvector. |
| Preflight Cloud | Secrets OAuth versions 1/2, Gemini version 1 và OpenAI version 1 ENABLED. Không đọc payload. API cloud health/readiness hoạt động, website yêu cầu IAM. |
| OAuth readiness | Cloud route callback canonical, no-referrer và CSRF cookie attributes đạt. Callback thiếu code trả luồng lỗi auth. Guest data routes trả 401. **OAuth BLOCKED** cho real login/logout vì test list rỗng, cần xác nhận secret version và bảo vệ callback logging. |
| Publication | Guest landing cho thấy approval pending trên revision tag và URL chính. Image local với provider preconfigured trả `PUBLICATION_UNAVAILABLE` cho Chat trong container không có egress. Revision live trả `PROVIDER_NOT_CONFIGURED` trước bước publication ở Chat. Browser gửi provider override nhận 422. |
| Provider connectivity | **Gemini Free Tier BLOCKED**, ứng viên `gemini-3.1-flash-lite`. **OpenAI BLOCKED**, ứng viên `gpt-6-luna`. 0 API calls và 0 input/output tokens cho mỗi provider. USD 0 chi phí smoke, chưa có live usage để đối soát. |
| Web → API IAM | Từ job `sl-web-run`, request API có IAM identity trả 200. Request không có token trả 403. |
| SEC-02 cloud DB-backed | **PASS trong mock harness** với Cloud SQL thật. Dùng `sl_app`, 64 slots trong schema live, test rate limit, reservation, dispatch, capacity khi mock đang chạy, settlement success và timeout, release slot và rollback bảng tạm. 2 mock dispatch, 0 external calls. Một session DB cho smoke cloud. Cạnh tranh đa session được kiểm local. |
| Chat API end-to-end | **BLOCKED** cho generation và lưu history sau login. Guest Chat đang gated. |
| RAG end-to-end | Chưa chạy. API cloud tiếp tục health-only. Chỉ thêm cấu hình Python cho generation tương lai. |
| IAM | OpenAI Secret Accessor cấp riêng cho `sl-web-run`. Default Compute Editor đang giữ vì dependency ngoài Cloud Run chưa xác minh đủ. |

## Số đo vận hành

Web tag trả health 135 ms lần đầu của bộ probe và 112 ms lần tiếp theo. Sau promote, canonical health 98 ms và landing 128 ms đo từ client. Cloud Monitoring ghi trung bình request server 49,21 ms trên 18 mẫu của revision. Metric startup có một mẫu 0 ms nên chưa có số cold start tin cậy. Cloud SQL smoke đo truy vấn kiểm tra schema/connection 14 ms, thấy 1 active, 0 idle trong phạm vi role `sl_app` báo. Memory Usage 6,0%, Cache 5,4%, Free 88,5% tại 06:32 UTC. Không có OOM/restart quan sát sau startup provisioning.

Billing Reports 01–23/11 ghi 4.095 VND usage project, -4.095 VND savings, subtotal 0 VND. Console xác nhận budget 800.000 VND/tháng. Dữ liệu này phản ánh các charge đã xuất hiện tại thời điểm xem. [Cloud Billing Reports](https://docs.cloud.google.com/billing/docs/how-to/reports)

## Điều kiện còn mở

1. OAuth. Owner thêm test users và xác nhận secret version đúng client. Xác minh bảo vệ query callback trong log, sau đó thử login/session/logout bằng tài khoản thường. Saved/history chỉ kiểm với dữ liệu thử đã được phép. Nếu mở Web tạm cho browser smoke, đưa Web về private sau smoke.
2. Gemini. Đối chiếu credential project, model và quota Free Tier trong AI Studio. OpenAI. Đối chiếu credential project, quyền model và spend limit. Sau các xác minh, thực hiện tối đa hai prompt tổng hợp mỗi provider qua private harness.
3. Publication. Kiểm Chat qua fixture riêng khi manifest dev được duyệt. Production readiness cần publication approval HUST và security acceptance. `HUST-R3-META-2.1.4`, publication pending, corpus, Golden, QREL và RAW nằm ngoài thay đổi của checkpoint.
4. IAM. Gỡ Editor sau khi có inventory hoặc simulation đủ phạm vi. Giữ API private và giữ rollback revision.

## Cập nhật Phase 6B (24/11/2026)

Trạng thái: `GCP_DEV_OAUTH_VERIFIED_LIVE_LLM_BLOCKED`. Chưa đạt `GCP_DEV_LIVE_INTEGRATION_VERIFIED`, vì cả hai LLM provider còn BLOCKED.

| Hạng mục | Kết quả |
|---|---|
| Web | Commit `b66e1d0` · image `sha256:998fde20c75e32e9352f1d6344ca879465ca2d86794d7021c2bfff47ebca0f19` · revision `scholarlens-web-b66e1d0`, 100 %, private. Rollback: `scholarlens-web-phase6-f14c961`, `scholarlens-web-00001-8wd`. |
| API | Không đổi: `scholarlens-api-00001-wdn`, private. |
| Google OAuth | **PASS**. Đăng nhập thật, đăng xuất, đăng nhập lại: 1 tài khoản, không trùng, không admin. Callback không được lưu trong log. Secret `google-client-secret:3`; v1 và v2 đã disable. |
| Gemini | **BLOCKED**. Project, Free tier và model đã đối chiếu; còn thiếu RPM/TPM/RPD. 0 API call. |
| OpenAI | **BLOCKED**. Model đã đối chiếu; còn thiếu Project ID và spend limit. 0 API call. |
| SEC-02 với provider thật | Chưa kiểm vì chưa có lượt gọi live. Bằng chứng hiện có vẫn là mock harness trên Cloud SQL thật và bộ test local. |
| Chat API end-to-end / RAG end-to-end | Chưa chạy. Guest Chat bị publication gate chặn và hiện thông báo chưa khả dụng. |
| Publication | Manifest HUST giữ `PENDING_OWNER_PUBLICATION_APPROVAL`. HTML không chứa ID chương trình, tài liệu hay chu kỳ nào. |
| Hạ tầng | Không tạo thêm tài nguyên. Chỉ thêm exclusion log, secret version 3 và revision web mới. |

[OAuth và LLM](GCP_DEV_06_OAUTH_LLM_INTEGRATION.md) · [Thiết kế provider](SCHOLARLENS_MULTI_LLM_PROVIDER_DESIGN.md) · [Báo cáo vận hành](GCP_DEV_SYSTEM_OPTIMIZATION_REPORT.md)
