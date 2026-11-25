# ScholarLens · Checkpoint trước tích hợp corpus (nghiệm thu cuối, đóng băng nền tảng)

25/11/2026 · Branch `deploy/gcp-dev-v1.2` (local, chưa push).
- **Code:** `1b62122` (code giống `9e3934a`).
- **Kế thừa:** `0c73565` (Phase 7), `9e3934a` + `1b62122` (Phase 8–9).

**Trạng thái:** `GCP_DEV_STACK_OPTIMIZED_READY_FOR_CORPUS_INTEGRATION`. Nền tảng đã được **đóng băng** và bàn giao cho owner.

Phạm vi: nền tảng đã được nghiệm thu với dữ liệu synthetic và test double. Checkpoint này **không** có nghĩa là production-ready và **không** có live LLM PASS. Chất lượng RAG chưa được đánh giá. Manifest HUST vẫn PENDING. Corpus, RAW, Golden Dataset, QREL và các snapshot lịch sử không thay đổi. Không đụng tới Netlify/Render và không tạo thêm hạ tầng.

## 1. Nghiệm thu revision tối ưu (25/11, ngày UTC mới)

- **Sổ ngân sách trước khi chạy:** ngày 2026-11-25 chưa có dòng nào. Sổ ngày 24/11 giữ nguyên 56.730. Không có reservation, slot hay lease nào mở. Sổ không bị reset hay chỉnh sửa (`pf_budget_before.json`).
- **Kết quả kiểm thử:**

| Kiểm thử | Revision / execution | Kết quả |
|---|---|---|
| Harness RAG thống nhất (Chat UI → BFF → FastAPI → RAG → citation, `/api/ask`, publication, tài khoản, nothing_held) | web và API `p9-probe` (image `9e3934a`), `…-s5cjt` | **31/31** |
| Harness synthetic-double (capacity/BUSY, timeout có quyết toán, provider error, rate limit, `/api/ask`) | web `p9-double` (cùng image), `…-brqbj` | **30/30** |
| Reservation, dispatch, settlement không tính hai lần | sổ ngày 25/11 | `used_tokens` 28.340 = 1240 + 1246 + 25854, đúng bằng tổng phần đã tính của 21 reservation SETTLED. Không còn reservation, slot hay lease nào bị giữ (`pf_synth_state_after.json`) |
| Cô lập publication và dữ liệu | harness và job `db-check` | Không có record chưa công bố hay record HUST nào trong bản synthetic. Database `scholarlens` không có row nào ghi sau 06:50Z; index chỉ có `dev-synthetic-smoke` (`pf_db_isolation_scholarlens.json`) |
| Log | 346 dòng từ 06:50Z | 0 match với pattern token, DSN, OAuth code, cookie, API key; 0 request log callback |

Phần budget cạn **không** chạy lại hôm nay: nó đã đạt ngày 24/11 (`…-6mtj7`, `…-98zcq`), và chạy lại sẽ khóa chat synthetic tới hết ngày.

## 2. Bản triển khai chốt (HUST-pending, code tối ưu)

| Service | Revision 100 % | Image | Rollback |
|---|---|---|---|
| web | `scholarlens-web-pf-1b62122` | `web@sha256:b8ac9c9f80b8cd111566a049e75d1dbf787ef51b8a43ff162ccb569f9bac17dd` (profile `hust`, standalone) | `scholarlens-web-b66e1d0` |
| API | `scholarlens-api-pf-1b62122` | `api@sha256:f6d746c60280006ad44c4fe9d8c393a1abb87b65b366ccb458384364c5689828` | `scholarlens-api-00001-wdn` |

- **Cấu hình:** env, secret (`google-client-secret:3`, `nextauth-secret:1`, `web-database-url:1`), service account và Cloud SQL giống hệt baseline. Khác biệt duy nhất là `SARAG_GIT_COMMIT`.
- **Tối ưu được giữ:** web 512 MiB, startup probe 1 s.
- **Script tái lập:** `scripts/gcp/scholarlens-default.ps1`.
- **Smoke test** (`pf_default_smoke.txt`, IAM bằng identity token của owner):
  - trang chủ 200, trạng thái pending ("Dữ liệu chương trình đang được cập nhật"), có nút đăng nhập, không có dữ liệu synthetic hay HUST;
  - `/api/health` 200, provider Google có mặt;
  - đăng nhập Google chuyển sang `accounts.google.com` với `redirect_uri` đúng, có PKCE và state;
  - chat 503 (provider chưa cấu hình, như trước);
  - API: health 200, `demo_enabled:false`, `/api/v1/answer` 404;
  - truy cập ẩn danh: web 403, API 403.
- **Cold start:** web 2,35 s, API 4,21 s.

## 3. IAM và tài nguyên

| Hạng mục | Quyết định |
|---|---|
| `roles/cloudsql.client` của `sl-api-run` | **Giữ**: FastAPI cần nó ở cấu hình synthetic và RAG |
| `run.invoker` của `sl-web-run` trên web | **Giữ**: job harness `scholarlens-synth-functional` phụ thuộc vào quyền này |
| `roles/editor` của default compute SA | **Giữ**: chưa đủ bằng chứng để gỡ. Không service hay job nào chạy bằng SA này |
| Job chẩn đoán | Đã xóa `scholarlens-rag-check` (không dùng từ 23/11; cấu hình lưu tại `pf_deleted_job_rag_check.yaml`). **Giữ** `scholarlens-s2s-check`, vì đây là job duy nhất được phép chạy live LLM smoke |
| Artifact Registry | Cleanup policy **dry-run** (`scripts/gcp/artifact-cleanup-policy.json`): bảo vệ image đang chạy, image rollback và checkpoint. Không xóa image, database, secret hay artifact nào đang được tham chiếu |

## 4. Chiến lược embedding

Đã thiết kế, chưa triển khai: kiến trúc §9. Nội dung gồm:
- ba loại embedder (hashing chỉ cho test, local, cloud), nhiều cấu hình theo profile và index;
- embedding truy vấn chỉ chạy trong reservation (claim `etok`);
- quota riêng theo `config_hash`;
- cache theo model và cấu hình;
- ingestion bằng embedder cloud có trần token và cần owner duyệt.

Hiện `PgRag` vẫn chặn mọi embedder cloud cho tới khi phần này được triển khai. Không chạy benchmark và không lập chỉ mục HUST.

## 5. Tổng hợp PASS / BLOCKED / chưa kiểm thử

| PASS (có bằng chứng) | BLOCKED (chờ owner) | Chưa kiểm thử |
|---|---|---|
| Đường RAG thống nhất, SEC-02, quyết toán không tính hai lần (31/31 trên GCP) | Live LLM Gemini (chờ RPM/TPM/RPD) và OpenAI (chờ Project ID, spend limit) | Đăng nhập Google thật trên `pf-1b62122`. Cấu hình OAuth giống hệt revision đã được owner nghiệm thu; chỉ mới kiểm luồng chuyển hướng |
| Synthetic-double với image tối ưu (30/30) | Manifest HUST (PENDING) và tích hợp corpus thật | Giao diện RAG trên trình duyệt (cách mở trong runbook §6) |
| `/api/ask` `{query}`, publication gate, tài khoản, lịch sử | Embedding cloud cho truy vấn (cần triển khai §9 và owner chọn model) | LLM thật qua `/api/v1/answer`; chất lượng truy hồi; tải lớn |
| Revision mặc định HUST-pending tối ưu, private, có rollback | Gỡ `roles/editor`; tắt dry-run của cleanup policy | Gộp hai stack retrieval (hoãn) |
| Tối ưu: image web −44,6 %, cold start −1 s (web) và −2 s (API), request API đầu tiên từ 1149 ms còn 30–46 ms | | |

## 6. Bàn giao

Nền tảng được đóng băng tại `1b62122` cùng commit tài liệu này. Không tiếp tục refactor hay tối ưu khi chưa có vấn đề thực tế. Bước tiếp theo thuộc về owner:
- hoàn thiện dataset;
- phê duyệt manifest HUST;
- chọn embedding model;
- cung cấp thông số Gemini/OpenAI.
