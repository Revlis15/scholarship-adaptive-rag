# GCP dev — Mốc 1: Preflight và cost gate

Ngày: 23/11/2026. Người thực hiện: Claude Code. Chỉ dùng lệnh đọc; **chưa bật API và chưa tạo tài nguyên nào**.

Kết luận: **`PREFLIGHT_PASS — COST_GATE_AWAITING_OWNER`**.

## 1. Danh tính và quyền

| Mục | Kết quả |
|---|---|
| Account / project | `nguyenxnghia151@gmail.com` / `scholarlens-dev` (number `799956999127`, ACTIVE). Mọi lệnh đều có `--account` / `--project` tường minh |
| Tổ chức | `parent: null`: project không thuộc organization, nên không có org policy chặn |
| IAM của owner | `roles/owner` trên project, đủ để bật API, tạo service account, Cloud SQL và Cloud Run |
| Billing | Bật; tài khoản `billingAccounts/01AED5-…` ("My Billing Account"), `open: true`, **tiền tệ VND**. Bảng dưới tính bằng USD theo Catalog; hóa đơn thực sẽ quy ra VND |
| Credits / chi phí hiện tại của project | **Không đọc được bằng CLI** (chỉ có trên Console Billing → Reports/Credits). Owner cần xem trên Console trước khi xác nhận |
| Budget hiện có | Không liệt kê được: `billingbudgets.googleapis.com` chưa bật. Hiện coi như **chưa có budget alert** |

## 2. API và tài nguyên hiện có

- **23 API đang bật.** Gồm `storage`, `logging`, `monitoring`, `sql-component`, BigQuery và các API mặc định.
- **Tài nguyên có sẵn:** chỉ có bucket `scholarlens-dev-799956999127-raw` (asia-southeast1) của luồng corpus. Không sửa, không tải lại.
- **Chưa có:** Cloud Run, Cloud SQL, Artifact Registry, Secret Manager, service account runtime. Các API tương ứng chưa bật.

API cần cho phạm vi đã chọn:

| API | Bắt buộc? | Lý do |
|---|---|---|
| `run.googleapis.com` | Bắt buộc | Services và jobs |
| `artifactregistry.googleapis.com` | Bắt buộc | Lưu image (build local bằng Docker rồi push) |
| `sqladmin.googleapis.com` | Bắt buộc | Tạo và quản lý Cloud SQL, connector của Cloud Run |
| `secretmanager.googleapis.com` | Bắt buộc | Secret runtime |
| `iam.googleapis.com` | Bắt buộc | Tạo service account |
| `billingbudgets.googleapis.com` | Tùy chọn, khuyến nghị | Budget alert 30 USD. Budget chỉ là cảnh báo, **không phải hard cap** |
| `cloudbuild.googleapis.com` | **Không bật** | Image đã build local từ commit |
| `iamcredentials.googleapis.com` | Không cần ngay | ID token cho web → API lấy từ metadata server |
| `generativelanguage.googleapis.com` | **Không bật** | Key Gemini cần xác minh project và quota trước (mốc 6) |
| `servicenetworking` / VPC | Không | Dev dùng Cloud SQL connector, không dùng private IP |

## 3. Tính khả dụng cấu hình Cloud SQL

- PostgreSQL 17 có trong Enterprise edition, và Enterprise hỗ trợ machine series *General purpose shared core* (`db-f1-micro` 0,614 GB, `db-g1-small` 1,7 GB).
- **Lưu ý:** gcloud mặc định chọn **Enterprise Plus** cho PostgreSQL 16 trở lên. Lệnh tạo **phải** có `--edition=ENTERPRISE`, nếu không sẽ thành tài nguyên đắt hơn.
- **Không có SLA** cho shared-core.
- **pgvector:** Cloud SQL hỗ trợ 0.8.5 cho PostgreSQL 13 trở lên (đã test local 0.8.7).
- **Quota:** tối đa 1.000 instance/project; kết nối Cloud Run → Cloud SQL tối đa 100/instance.
- **Không đọc được** quota thực của project và `max_connections` của db-f1-micro, vì `sqladmin` chưa bật. Sẽ đo sau khi tạo. Tổng nhu cầu dự kiến khoảng 8 kết nối.

## 4. Bảng dự toán Singapore (asia-southeast1)

Giá lấy trực tiếp từ Cloud Billing Catalog API ngày 23/11/2026, USD, chưa thuế. Evidence: [`gcp_dev_deploy_evidence/pricing_*.json`](gcp_dev_deploy_evidence/).

| Hạng mục | SKU (Singapore) | Đơn giá | Cấu hình | USD/tháng (730 giờ) |
|---|---|---|---|---|
| Cloud SQL compute | PostgreSQL Zonal – Micro instance | $0.0147/giờ | db-f1-micro, single-zone, chạy liên tục | **10,73** |
| Cloud SQL storage | PostgreSQL Zonal – Standard storage (SSD) | $0.238/GiB-tháng | 10 GB SSD | **2,38** |
| Cloud SQL backup | Backups in Singapore | $0.112/GiB-tháng | 7 bản hằng ngày; DB dev dưới 1 GiB | ≤ 0,11 |
| Cloud SQL IP | Zonal – IP address reservation | $0.014/giờ, **chỉ tính khi instance dừng** | IP công khai + connector | 0 khi chạy liên tục |
| Cloud Run services | Tier 2, request-based: CPU $0.0000336/vCPU-giây, RAM $0.0000035/GiB-giây | — | web 1 vCPU/1 GiB, min 0/max 2; API 1 vCPU/512 MiB, min 0/max 1 | ≈ 0–1 (smoke dev, phần lớn nằm trong free tier) |
| Cloud Run jobs | CPU $0.0000216/vCPU-giây, RAM $0.0000024/GiB-giây | — | Vài lần × vài phút | < 0,1 |
| Artifact Registry | Storage (global): 0,5 GiB miễn phí, sau đó $0.10/GiB-tháng | — | 2 image, giữ bản mới nhất | ≤ 0,1 |
| Secret Manager | 6 version miễn phí, sau đó $0.06/version | — | 6 secret × 1 version | 0 |
| GCS artifacts | Standard Storage Singapore $0.02/GiB-tháng | — | < 1 GiB | ≤ 0,02 |
| Cloud Logging | Free tier theo project | — | Log dev ít | 0 (theo dõi) |
| Gemini | — | — | Chưa bật (mốc 6, tối đa 2 prompt) | 0 |
| **Tổng dự kiến** | | | | **≈ 13,3–14,5 USD/tháng**, dưới mục tiêu 30 USD |

Ghi chú quan trọng:
- **Dừng Cloud SQL ngoài giờ gần như không tiết kiệm.** Khi dừng, compute được miễn ($0.0147/giờ) nhưng IP bị tính $0.014/giờ, nên chỉ tiết kiệm khoảng $0.0007/giờ. Cách tiết kiệm thực sự là **xóa instance khi không dùng** (mất dữ liệu dev) hoặc chấp nhận khoảng 13 USD/tháng.
- Asia-southeast1 thuộc **Cloud Run Tier 2**, giá cao hơn Tier 1. Free tier của Cloud Run vẫn áp dụng ở cấp billing account.
- Hóa đơn tính bằng VND. Nếu có credit (Console), chi phí được trừ vào credit trước.
- Rủi ro vượt dự toán: log tăng đột biến, Gemini (khi bật), embedding toàn corpus (không làm trong lượt này), quên xóa image và backup cũ.

## 5. Phạm vi provisioning đề xuất (chờ owner xác nhận)

1. Bật 5 API bắt buộc và `billingbudgets`; tạo budget 30 USD (tương đương VND) với cảnh báo 50/80/100%.
2. Artifact Registry `scholarlens` (docker, asia-southeast1).
3. 4 service account: `sl-web-run`, `sl-api-run`, `sl-elt-job`, `sl-migrator`, với quyền tối thiểu theo execution plan.
4. Bucket `scholarlens-dev-799956999127-artifacts` (private, uniform access, public access prevention).
5. Các secret (giá trị do Claude sinh ngẫu nhiên cho secret nội bộ, không in ra). Mục owner tự nạp: `GOOGLE_CLIENT_SECRET`; `GEMINI_API_KEY` (mốc 6).
6. **Cloud SQL `sl-dev-pg`:** PostgreSQL 17, `--edition=ENTERPRISE`, `db-f1-micro`, 10 GB SSD, single-zone, 7 bản backup, không HA. Database `scholarlens`, user `sl_app` (DML), `sl_rag` (schema rag), `sl_migrator` (DDL).
7. Migration jobs, rồi deploy API private và web private (`--no-allow-unauthenticated`).

Không làm trong phạm vi này: Cloud Build, Generative Language API, private IP/VPC, Load Balancer, mở URL công khai.
