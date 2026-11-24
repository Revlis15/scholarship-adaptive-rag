# ScholarLens · Phase 7B: kiểm thử chức năng toàn hệ thống (synthetic)

24/11/2026 · Branch `deploy/gcp-dev-v1.2` · code `c5214be` + `e37598e`, manifest duyệt `02bf7b6`.

**Kết quả:** harness 31/31 local, 30/30 + 31/31 trên GCP dev; owner nghiệm thu giao diện trên trình duyệt.

## Môi trường

| | Local | GCP dev |
|---|---|---|
| Web | build `dev-synthetic`, `NEXTAUTH_URL=https://scholarlens.example` | revision `scholarlens-web-phase7-synth`, image `web@sha256:1eb74c3d…0d23e` |
| API | FastAPI, `SARAG_RAG_BACKEND=postgres` | revision `scholarlens-api-phase7-synth`, image `api@sha256:1d67036b…004e`, private |
| DB | PostgreSQL 17 + pgvector cục bộ | `scholarlens_synth` trên `sl-dev-pg` (role `sl_synth_app` / `sl_synth_rag` / `sl_synth_reader`) |
| Chat | `synthetic-double` | `synthetic-double`, `CHAT_GLOBAL_INFLIGHT=2`, user 4/phút, budget 20000 token/ngày |

Harness `web/scripts/phase7-functional.mjs` chạy trên Cloud Run Job `scholarlens-synth-functional` (identity `sl-web-run`, ID token gọi web private). Nó từ chối chạy nếu tên DB không chứa `synth`/`test`. Tài khoản test có `google_sub` bắt đầu `phase7-synthetic-`, email `@example.invalid`, cookie phiên được ký trong bộ nhớ và không in ra. Cuối mỗi lần chạy, harness xoá các tài khoản test.

## Kết quả theo nhóm (GCP, execution `…-jjwjn` và `…-6mtj7`)

| Nhóm | Kiểm tra | Kết quả |
|---|---|---|
| Guest | `guest_home` (200), `guest_no_unpublished`, `guest_no_hust_records`, `link_policy` | PASS |
| Auth | `auth_google_provider`, `relogin_no_duplicate`, `session_viewer`, `tampered_session_is_guest` | PASS |
| Saved | `saved_guest_401`, `saved_add_list_remove`, `saved_unknown_422` | PASS |
| Chat | `chat_guest`, `chat_user_saved`, `chat_csrf_and_schema` (CSRF 403, sai schema 422) | PASS |
| Lịch sử | `history_list_open` (4 tin), `history_isolated`, `history_delete` | PASS |
| SEC-02 | `rate_limit_user` (200×4 → 429), `capacity_and_busy` (2 giữ ~8,1 s; thứ ba CAPACITY; cùng chủ thể BUSY), `provider_timeout_settled` (SETTLED, charged 1246 = mức giữ chỗ, bảo thủ), `provider_error` | PASS |
| RAG `/api/ask` | 6 câu + `ask_invite_only` (chi tiết trong báo cáo RAG) | PASS |
| Tài khoản | `account_delete` (xác nhận sai 422, đúng 200, không còn saved/threads) | PASS |
| Budget | `budget_exhausted`: 14 yêu cầu, 429 `BUDGET_EXHAUSTED` có `Retry-After` | PASS (chạy sau nghiệm thu owner) |
| Dọn dẹp | `nothing_held`: leases 0, reservations 0, slots 0 | PASS |

Log: `gcp_dev_deploy_evidence/p7_functional_cloud_1.log`, `p7_functional_cloud_2_budget.log`.

## Trạng thái `scholarlens_synth` sau các lần chạy

`p7_synth_state.json` (đọc trong transaction READ ONLY):

| Trạng thái | Outcome | Số lượng | Giữ chỗ | Tính phí |
|---|---|---|---|---|
| SETTLED | SUCCESS | 33 | 42934 | 13961 |
| SETTLED | PROVIDER_TIMEOUT | 2 | 2492 | 2492 |
| SETTLED | PROVIDER_ERROR | 2 | 2480 | 2480 |

- Reservation RESERVED/DISPATCHED: 0. Slot đang giữ: 0. Lease còn hạn: 0.
- Tài khoản: còn 2, đều là tài khoản thật owner dùng khi nghiệm thu; không còn tài khoản test nào. Database synth được giữ lại, nên 2 tài khoản này cũng được giữ.
- Mọi lần dispatch đều được settle; lỗi hoặc timeout tính phí bằng đúng mức đã giữ chỗ.

## Nghiệm thu owner trên trình duyệt

Web mở `allUsers` lúc 08:51:39Z. Owner xác nhận các chức năng đã thử đều ổn định, không có lỗi cần sửa. Đó là đăng nhập Google thật bằng OAuth secret v3 trên revision synthetic, duyệt chương trình, Saved, Chat (synthetic-double) và lịch sử.

## Chưa kiểm thử thực tế (không suy diễn PASS)

- **Provider thật:** Gemini và OpenAI vẫn BLOCKED theo điều kiện đã thống nhất. Phase 7 chỉ chạy qua test double, chưa có kết quả nào cho LLM thật.
- **Checklist chi tiết:** owner xác nhận tổng quát. Từng mục trong checklist (mobile/desktop, xoá tài khoản bằng UI, thông báo 429 trên UI) không được báo kết quả riêng.
- **Admin overlay:** không kiểm trên GCP vì `SARAG_ADMIN_PREVIEW_EMAILS` không được đặt. Phần này đã được kiểm ở e2e local.
- **Tải:** chỉ kiểm ở mức nhỏ (tối đa 3 yêu cầu đồng thời), chưa kiểm tải.
