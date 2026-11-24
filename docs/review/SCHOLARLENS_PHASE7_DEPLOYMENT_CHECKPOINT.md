# ScholarLens · Phase 7D: checkpoint triển khai synthetic trên GCP dev

24/11/2026 · Branch `deploy/gcp-dev-v1.2` (local, chưa push).

**Trạng thái:** `GCP_DEV_FULL_FUNCTIONAL_STACK_VERIFIED_SYNTHETIC`

Phạm vi trạng thái: toàn bộ stack chức năng (UI, OAuth, session/account, Saved, Chat qua SEC-02, lịch sử, RAG `/api/ask` → FastAPI private → pgvector) đã được kiểm trên GCP dev với dữ liệu synthetic và test double. **Không** là production-ready. **Không** có live LLM PASS: Gemini và OpenAI vẫn BLOCKED theo điều kiện đã thống nhất. Manifest HUST vẫn `PENDING_OWNER_PUBLICATION_APPROVAL`.

## Commit

| Commit | Nội dung |
|---|---|
| `c5214be` | Content profile, synthetic dataset, `synthetic-double`, backend Postgres RAG, harness |
| `e37598e` | Image synthetic loại công cụ chỉ dành cho HUST; ID trung tính trong harness |
| `02bf7b6` | Owner duyệt `DEV-SYNTHETIC-PUBLICATION-1` (field chép nguyên văn từ phê duyệt của owner) |
| (commit này) | Báo cáo Phase 7 và evidence |

## Image

| Image | Digest | Ghi chú |
|---|---|---|
| web synthetic (đã duyệt) | `sha256:1eb74c3daa83c1fcb5c2b0f9fd7b618f13195c4f095ac4b0cc3b9b7b53e0d23e` | tag `02bf7b6-synthetic`, label `content-profile=dev-synthetic`, không có `content/`, không có marker HUST |
| web synthetic (pending, cũ) | `sha256:c1e6a428…23fa` | chỉ dùng cho migrate trước khi duyệt; không deploy |
| api | `sha256:1d67036b9e2d3fc4eb9d6e2ad3fe791ae91b4c2901f0291d6441e8607192004e` | `c5214be`; `src/` không đổi tới `02bf7b6` |

## Dòng thời gian (UTC)

| Giờ | Sự kiện |
|---|---|
| 08:47:15 / 08:47:33 | Tạo `scholarlens-api-phase7-synth` (100 %) / `scholarlens-web-phase7-synth`; chuyển traffic web vì traffic đang ghim |
| 08:48:50 | Harness `…-jjwjn` kết thúc: 30/30 |
| 08:51:39 | Web mở `allUsers` để owner nghiệm thu |
| — | Owner xác nhận nghiệm thu |
| 08:57:52–08:58:12 | Harness có budget `…-6mtj7`: 31/31 |
| 09:02:23 | `Restore-Phase7`: web → `scholarlens-web-b66e1d0`, API → `scholarlens-api-00001-wdn`, gỡ `allUsers` |
| 09:03:36 | Web ẩn danh 403 (`/api/health`), API ẩn danh 403 |

## Kiểm tra cô lập và tài nguyên

- **Database `scholarlens`:**
  - Kiểm bằng job `scholarlens-db-check`, execution `…-5rtnj`, transaction READ ONLY.
  - Không có row nào trong `public` hay `rag` có cột timestamp sau 07:40Z.
  - Index RAG chỉ có `dev-synthetic-smoke` của Phase 6.
  - Evidence: `p7_db_isolation_scholarlens.json`.
- **Database `scholarlens_synth`:**
  - 37 reservation, tất cả SETTLED.
  - Reservation mở, slot đang giữ, lease còn hạn: đều 0.
  - Không còn tài khoản test.
  - Evidence: `p7_synth_state.json`.
- **RAW trong bucket artifacts:**
  - 6 object `raw/` của Phase 6 giữ nguyên generation và MD5, so với `p6_raw_after.txt`.
  - Thêm 8 object Phase 7 dưới `raw/dev-synthetic-phase7/` và `raw/manifests/dev-synthetic-phase7.json`.
  - `p7_raw_before.txt` bị rỗng (lần chụp trước Phase 7 không ghi được), nên mốc so sánh là `p6_raw_after.txt`.
  - Evidence: `p7_raw_after.txt`.
- **Bucket corpus RAW `scholarlens-dev-799956999127-raw`:**
  - Không lệnh Phase 7 nào nhắm vào bucket này.
  - 0 audit entry từ 07:40Z.
  - Data-access audit log có thể chưa bật, nên đây là bằng chứng giới hạn.
- **Cloud SQL (`db-f1-micro`), 08:40–09:01Z:**
  - CPU tối đa 7,1 %.
  - Memory utilization 100 % (644 MB), giống mốc Phase 6 (`p7_metrics.json`, 23/11). Đây là đặc điểm của tier micro, không phải hồi quy.
  - Số backend: `scholarlens_synth` tối đa 5, `scholarlens` 0.
- **Cloud Run (`p7_metrics_7d.json`):**
  - Startup: API 6,5 s, web 3,3 s.
  - Instance tối đa 1 mỗi service.
  - Memory p99: API 19 %, web 14 %.
  - CPU p99 dưới 8 %.
  - p95 web 2xx tối đa 8,1 s, do các request `[[hold:8000]]` cố ý của kiểm thử capacity.
- **Log:**
  - 126 entry từ 08:30Z.
  - 0 match với pattern token, DSN, OAuth code, cookie phiên, API key.
  - ERROR/WARNING đều là các mã harness cố ý tạo ra.

## Trạng thái sau rollback

| Service | Traffic | Invoker |
|---|---|---|
| `scholarlens-web` | `scholarlens-web-b66e1d0` 100 % | `sl-web-run` |
| `scholarlens-api` | `scholarlens-api-00001-wdn` 100 % | `sl-web-run` |

- **Giữ lại:**
  - database `scholarlens_synth`;
  - 9 secret `synth-*`;
  - 5 job `scholarlens-synth-*`;
  - revision `*-phase7-synth` (không nhận traffic).
- **Tái lập:** dùng `gcp_dev_deploy_evidence/phase7_gcp.ps1` (`Deploy-Phase7Api`, `Deploy-Phase7Web`, `Invoke-Phase7Functional`, `Restore-Phase7`). Lưu ý: sau `Deploy-Phase7Web` cần `update-traffic`, vì traffic web đang ghim revision.

## Quyền IAM thêm trong Phase 7 (chờ quyết định owner)

- `sl-api-run`: `roles/cloudsql.client` (project). API synthetic cần quyền này. Revision `00001-wdn` hiện tại không dùng Cloud SQL.
- `sl-web-run`: `run.invoker` trên `scholarlens-web`. Chỉ job harness cần quyền này.

## Chưa kiểm hoặc ngoài phạm vi

- **LLM thật:** Gemini và OpenAI chưa được kiểm.
- **Tải:** chưa kiểm tải.
- **Chất lượng RAG:** chưa đánh giá.
- **Admin overlay trên GCP:** chưa kiểm.
- **Checklist nghiệm thu:** owner chỉ xác nhận tổng quát, chưa có kết quả riêng cho từng mục trong checklist.
