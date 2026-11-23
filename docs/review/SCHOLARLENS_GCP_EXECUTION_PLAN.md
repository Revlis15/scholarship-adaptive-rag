# ScholarLens — Kế hoạch thực thi trên GCP

Ngày: 23/11/2026. **Đây là bản kế hoạch: không lệnh nào dưới đây đã được chạy.**

Mỗi bước cần owner phê duyệt trước khi thực hiện. Lệnh nào cũng ghi tường minh `--account=nguyenxnghia151@gmail.com --project=scholarlens-dev`; trong tài liệu, phần này được viết gọn là `$G`.

Region đề xuất: `asia-southeast1`. Lý do: bucket raw đã ở đó, gần người dùng HUST và tránh phí egress giữa bucket và job. Giá ở region này khác `us-central1`; cần kiểm lại bằng [Pricing Calculator](https://cloud.google.com/products/calculator).

## 0. Điều kiện trước

- [ ] Owner duyệt kiến trúc, region và ngân sách tháng (mục 11). Đặt budget alert 50/80/100%.
- [ ] Chọn commit nguồn. Candidate v1.2 + GCP readiness hiện chưa commit; cần commit đã duyệt rồi mới build image (không build từ worktree bẩn).
- [ ] Publication: dev chạy với manifest PENDING (guest thấy trang chờ). Production cần `OWNER_APPROVED` do owner tự ký.

## 1. Chuẩn bị project

```bash
$G services enable run.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com \
   sqladmin.googleapis.com iamcredentials.googleapis.com cloudbuild.googleapis.com   # cloudbuild chỉ khi build trên GCP
$G artifacts repositories create scholarlens --repository-format=docker --location=asia-southeast1
$G iam service-accounts create sl-web-run    # runtime web
$G iam service-accounts create sl-api-run    # runtime API
$G iam service-accounts create sl-elt-job    # runtime ELT job
$G iam service-accounts create sl-migrator   # chỉ cho migration jobs
```

Không cấp Editor/Owner cho service account nào. Không tạo key JSON.

## 2. Cloud SQL và migrations

```bash
$G sql instances create sl-dev-pg --database-version=POSTGRES_17 --region=asia-southeast1 \
   --edition=ENTERPRISE --tier=db-f1-micro --storage-type=SSD --storage-size=10 \
   --backup-start-time=18:00 --retained-backups-count=7
# Kết nối: Cloud SQL connector của Cloud Run (IP công khai, không authorized networks, TLS + IAM) cho dev.
# Private IP cần VPC + Direct VPC egress: quyết định riêng nếu muốn bỏ IP công khai.
$G sql databases create scholarlens --instance=sl-dev-pg
# users: sl_app (DML), sl_rag (DML schema rag), sl_migrator (DDL, cloudsqlsuperuser để CREATE EXTENSION vector)
```

- Kết nối từ Cloud Run: `--add-cloudsql-instances=scholarlens-dev:asia-southeast1:sl-dev-pg`. URL dạng `postgresql://USER:PASS@/scholarlens?host=/cloudsql/scholarlens-dev:asia-southeast1:sl-dev-pg`, lưu trong Secret Manager.
- Thứ tự: job `scholarlens-web-migrate` (`node scripts/migrate.mjs`), rồi job `scholarlens-rag-migrate` (`sarag-job migrate`), rồi mới deploy service.
- Kiểm sau migrate: `SELECT extversion FROM pg_extension WHERE extname='vector'`; ledger `web_schema_migrations` có 4 dòng, `rag_schema_migrations` có 1 dòng.

## 3. Secret Manager và IAM

```bash
for s in nextauth-secret google-client-secret gemini-api-key web-database-url rag-database-url api-assertion-key; do
  $G secrets create $s --replication-policy=user-managed --locations=asia-southeast1; done
# owner tự nạp giá trị: printf '%s' "$VALUE" | $G secrets versions add <name> --data-file=-
$G secrets add-iam-policy-binding nextauth-secret --member=serviceAccount:sl-web-run@... --role=roles/secretmanager.secretAccessor
# ... từng secret, đúng service account cần nó
$G projects add-iam-policy-binding scholarlens-dev --member=serviceAccount:sl-web-run@... --role=roles/cloudsql.client
# tương tự cho sl-elt-job, sl-migrator
```

`NEXTAUTH_SECRET` cho dev là secret mới, không dùng lại của Netlify.

## 4. GCS

```bash
$G storage buckets create gs://scholarlens-dev-799956999127-artifacts --location=asia-southeast1 \
   --uniform-bucket-level-access --public-access-prevention
$G storage buckets add-iam-policy-binding gs://scholarlens-dev-799956999127-raw \
   --member=serviceAccount:sl-elt-job@... --role=roles/storage.objectViewer        # RAW: chỉ đọc
$G storage buckets add-iam-policy-binding gs://scholarlens-dev-799956999127-artifacts \
   --member=serviceAccount:sl-elt-job@... --role=roles/storage.objectCreator       # tạo mới, không ghi đè
# objectCreator không có quyền get: job cần đọc lại parsed/ → thêm roles/storage.objectViewer trên bucket artifacts
```

Không sửa bucket raw ngoài việc cấp quyền đọc. Không upload hay xử lý lại corpus của luồng khác.

## 5. Deploy FastAPI (private)

```bash
docker build -t asia-southeast1-docker.pkg.dev/scholarlens-dev/scholarlens/api:<sha> .
docker push ...
$G run deploy scholarlens-api --image=...api:<sha> --region=asia-southeast1 --service-account=sl-api-run@... \
   --no-allow-unauthenticated --ingress=all --min-instances=0 --max-instances=1 --cpu=1 --memory=512Mi \
   --set-env-vars=SARAG_ENV=gcp-dev,SARAG_DEMO_ENABLED=false --startup-probe=httpGet.path=/health
$G run services add-iam-policy-binding scholarlens-api --member=serviceAccount:sl-web-run@... --role=roles/run.invoker
```

## 6. Deploy Next.js

```bash
docker build -f web/Dockerfile -t ...web:<sha> .        # dev: manifest PENDING vẫn build được, runtime chặn public data
$G run deploy scholarlens-web --image=...web:<sha> --region=asia-southeast1 --service-account=sl-web-run@... \
   --allow-unauthenticated   # chỉ sau khi owner duyệt mở URL dev; trước đó --no-allow-unauthenticated
   --min-instances=0 --max-instances=2 --concurrency=20 --cpu=1 --memory=1Gi --timeout=60 \
   --add-cloudsql-instances=scholarlens-dev:asia-southeast1:sl-dev-pg \
   --set-secrets=NEXTAUTH_SECRET=nextauth-secret:1,GOOGLE_CLIENT_SECRET=google-client-secret:1,GEMINI_API_KEY=gemini-api-key:1,SARAG_DATABASE_URL=web-database-url:1 \
   --set-env-vars=NEXTAUTH_URL=https://<url thật>,GOOGLE_CLIENT_ID=<id>,CHAT_PROVIDER=gemini,GEMINI_MODEL=<model>,SARAG_CLIENT_IP_MODE=auto \
   --startup-probe=httpGet.path=/api/health
```

`NEXTAUTH_URL` chỉ có sau lần deploy đầu. Deploy lần một ở chế độ private, đọc URL, rồi cập nhật env.

## 7. OAuth và Gemini

- Owner thêm redirect URI `https://<web url>/api/auth/callback/google` vào client **ScholarLens Web**. Không dùng wildcard, không xóa URI Netlify.
- Gemini: xác minh key thuộc project nào, bật giới hạn API cho key, kiểm quota. Live smoke tối đa 2 prompt tổng hợp, cần chỉ thị riêng.

## 8. ELT / embedding job

```bash
$G run jobs create scholarlens-elt --image=...api:<sha> --region=asia-southeast1 --service-account=sl-elt-job@... \
   --add-cloudsql-instances=... --set-secrets=SARAG_RAG_DATABASE_URL=rag-database-url:1 \
   --set-env-vars=SARAG_RAW_STORE=gs://scholarlens-dev-799956999127-raw,SARAG_ARTIFACT_STORE=gs://scholarlens-dev-799956999127-artifacts \
   --command=/app/.venv/bin/sarag-job --args=elt,--manifest,raw/manifests/<manifest>.json,--pipeline,smoke-hashing,--index-id,dev-smoke \
   --max-retries=0 --task-timeout=30m
```

- Lần đầu chạy profile `smoke-hashing` trên một manifest nhỏ do luồng corpus cung cấp. Manifest liệt kê `document_id`, `raw_key`, `sha256`, `mime`, `admission`.
- Embedding Gemini (`gemini-001-768-recursive`) chỉ chạy khi có phê duyệt quota riêng.
- `--max-retries=0`: job đã idempotent; owner chạy lại có chủ đích thay vì retry tự động.

## 9. Smoke tests trên cloud

1. `GET /api/health` (web), `GET /health` qua ID token (API). `/healthz` không dùng trên Cloud Run.
2. Guest: trang "đang chờ phê duyệt" khi manifest PENDING; `/api/chat` trả `PUBLICATION_UNAVAILABLE`.
3. OAuth: đăng nhập Gmail mới, cookie `__Secure-` / `__Host-`, state + PKCE; user thường không phải admin.
4. SEC-02: kiểm `X-Forwarded-For` thực tế trước khi chọn `SARAG_CLIENT_IP_MODE`; test 429 và capacity.
5. ELT job: exit code, `rag.document_steps`, artifacts write-once, RAW không đổi.
6. Không log PII, prompt, key hay connection string (đọc Cloud Logging).

## 10. Tinh chỉnh hiệu năng và chi phí

Sau smoke:
- đo cold start;
- giảm image web (Next `output: "standalone"` là thay đổi riêng);
- đặt `max-instances` theo pool DB;
- dừng Cloud SQL ngoài giờ thử (storage vẫn tính phí);
- đặt log retention;
- dọn image cũ trong Artifact Registry.

## 11. Ước tính chi phí (USD/tháng, dev, lưu lượng thấp)

Số đã xác minh trong tài liệu Google:
- Cloud SQL Enterprise: $0.0413/vCPU-giờ, $0.007/GB-giờ RAM, SSD $0.17/GB-tháng (giá khởi điểm, phụ thuộc region);
- db-f1-micro: $0.0105/giờ ở us-central1 (Codex xác minh 08/11);
- Cloud Run free tier hàng tháng: 180k vCPU-giây, 360k GiB-giây, 2 triệu request;
- giá Gemini theo báo cáo readiness 08/11.

| Hạng mục | Cấu hình | Ước tính |
|---|---|---|
| Cloud SQL | db-f1-micro chạy liên tục | ≈ 7,7 (us-central1; asia-southeast1 cần kiểm) |
| Cloud SQL (lựa chọn mạnh hơn) | 1 vCPU / 3,75 GB (`db-custom-1-3840`) | ≈ 0,0413 + 3,75 × 0,007 = 0,0676/giờ ≈ 49 |
| Storage SSD | 10 GB | ≈ 1,7 |
| Backup | 7 bản hằng ngày | Vài USD; phụ thuộc kích thước |
| Cloud Run (2 service, min 0) | Vài nghìn request/ngày | ~0 trong free tier; build, network và log tính riêng |
| Cloud Run Jobs | Vài lần chạy × vài phút | ~0–1 |
| GCS | Raw ~0,12 GB + artifacts < 1 GB | < 0,1 |
| Artifact Registry | 2 image ~1 GB | Khoảng 0,1/GB-tháng (cần kiểm bảng giá) |
| Secret Manager | 6 secret, ít truy cập | < 0,5 |
| Gemini chat | Theo token; trần ứng dụng 400k token/ngày | 0 khi chưa bật; xem báo cáo 08/11 |
| **Tổng dev (db-f1-micro)** | | **≈ 10–20 USD/tháng trước thuế, chưa tính Gemini** |

Rủi ro chi phí:
- Cloud SQL tính phí khi bật, kể cả khi không có traffic;
- budget alert không tự chặn chi tiêu;
- embedding toàn corpus bằng Gemini cần ước lượng token trước khi chạy;
- logging nhiều có thể vượt free tier.
