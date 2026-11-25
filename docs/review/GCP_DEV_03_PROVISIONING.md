# GCP dev — Mốc 3: Provisioning

Ngày: 23/11/2026. Owner đã duyệt cost gate (phạm vi "Toàn bộ"). Kết luận: **`PROVISIONED`**.

Mọi lệnh đều có `--account=nguyenxnghia151@gmail.com --project=scholarlens-dev` tường minh. Log nằm trong [`gcp_dev_deploy_evidence/p3_*`](gcp_dev_deploy_evidence/).

## 1. API đã bật

| API | Trạng thái |
|---|---|
| `run`, `artifactregistry`, `sqladmin`, `secretmanager`, `iam` | Bắt buộc, đã bật |
| `billingbudgets` | Đã bật, để tạo budget |
| `cloudbuild`, `generativelanguage`, `iamcredentials`, `servicenetworking` | **Không bật** |

Số API đang bật tăng từ 23 lên 34. Phần tăng thêm gồm 6 API đã chọn và các API phụ thuộc do Google tự bật (container registry, pubsub, compute…).

## 2. Tài nguyên đã tạo

| Tài nguyên | Cấu hình |
|---|---|
| Budget `scholarlens-dev monthly ~30 USD` | 800.000 VND/tháng (tương đương khoảng 30 USD; tỷ giá giả định ~26.700 VND/USD, owner điều chỉnh nếu cần). Cảnh báo 50/80/100 % chi tiêu thực và 100 % dự báo. **Chỉ là cảnh báo, không chặn chi tiêu** |
| Artifact Registry `scholarlens` | Docker, asia-southeast1 |
| Service account | `sl-web-run`, `sl-api-run`, `sl-elt-job`, `sl-migrator`. Không có key JSON |
| Bucket `scholarlens-dev-799956999127-artifacts` | asia-southeast1, STANDARD, uniform access, public access prevention |
| Secret Manager (10 secret, user-managed replication tại asia-southeast1) | `sql-migrator-password`, `sql-app-password`, `sql-rag-password`, `web-database-url`, `web-migrate-database-url`, `rag-database-url`, `rag-migrate-database-url`, `nextauth-secret`: giá trị sinh ngẫu nhiên trong process, truyền qua stdin, không in ra. `google-client-secret`, `gemini-api-key`: **chỉ có container rỗng, owner tự nạp** |
| Cloud SQL `sl-dev-pg` | PostgreSQL 17.11, **Enterprise**, `db-f1-micro`, ZONAL (asia-southeast1-c), SSD 10 GB (tự tăng tối đa 20 GB), 7 bản backup hằng ngày lúc 19:00 UTC, không PITR, không HA, IP công khai **không có authorized network**, `sslMode=ENCRYPTED_ONLY`, deletion protection bật. Tạo mất khoảng 12 phút |
| Database / user | `scholarlens` (UTF8). `sl_migrator` (built-in, cloudsqlsuperuser, chỉ dùng cho migration). `sl_app`, `sl_rag` do job phân quyền tạo (mốc 4) |

## 3. IAM tối thiểu

| Principal | Quyền |
|---|---|
| `sl-web-run` | Secret accessor trên `web-database-url`, `nextauth-secret`, `google-client-secret`, `gemini-api-key`; `roles/cloudsql.client`; `roles/run.invoker` **chỉ trên service `scholarlens-api`** |
| `sl-api-run` | Không có quyền nào thêm (API không dùng DB hay secret trong dev) |
| `sl-elt-job` | Secret accessor `rag-database-url`; `cloudsql.client`; `storage.objectViewer` + `objectCreator` trên bucket artifacts. **Không có quyền** trên bucket raw của luồng corpus |
| `sl-migrator` | Secret accessor `web-migrate-database-url`, `rag-migrate-database-url`, `sql-app-password`, `sql-rag-password`; `cloudsql.client` |

**Phát hiện cần owner quyết định:** khi bật Cloud Run, Google tự tạo service account mặc định `799956999127-compute@developer.gserviceaccount.com` kèm **`roles/editor`** trên project.
- ScholarLens không dùng account này: mọi service và job đều chỉ định service account riêng.
- Khuyến nghị gỡ `roles/editor` khỏi account mặc định. Tôi chưa gỡ vì đây là thay đổi IAM ngoài phạm vi đã duyệt.

## 4. Image

Image được build local từ `git archive 2b376b0`, rồi push lên Artifact Registry (không dùng Cloud Build):

| Image | Digest |
|---|---|
| `…/scholarlens/api:2b376b08b272` | `sha256:38695009afc17262eaa5f11abb96c43803b978b543f5022108e5d0213998cef5` |
| `…/scholarlens/web:2b376b08b272` | `sha256:35bed02ea415c4f4c1f4ddf626a555d34f0edbd5285a0d7557751541c72be224` |

Mọi service và job đều tham chiếu image **theo digest**, không theo tag.

## 5. Không đụng tới

- Bucket `scholarlens-dev-799956999127-raw`: không đọc, không ghi, không đổi IAM.
- OAuth client.
- Netlify, Render.
- Publication manifest.
