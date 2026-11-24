# ScholarLens: runbook vận hành GCP dev (tài liệu tham chiếu chính)

Cập nhật 24/11/2026. Project `scholarlens-dev`, region `asia-southeast1`.

Mọi lệnh `gcloud` phải ghi rõ `--account=nguyenxnghia151@gmail.com --project=scholarlens-dev`. Trên Windows, dùng PowerShell cho các lệnh có đối số `/app/...`, vì Git Bash tự đổi các đường dẫn này thành đường dẫn Windows.

## 1. Tài nguyên

| Loại | Tên | Ghi chú |
|---|---|---|
| Cloud Run service | `scholarlens-web` | Private (invoker: `sl-web-run`). Baseline `scholarlens-web-b66e1d0` (HUST, manifest PENDING, nên chỉ có trang rỗng) |
| Cloud Run service | `scholarlens-api` | Private (invoker: `sl-web-run`). Baseline `scholarlens-api-00001-wdn` |
| Cloud SQL | `sl-dev-pg` (PG17, db-f1-micro, 10 GB) | DB `scholarlens` (chính) và `scholarlens_synth` (synthetic) |
| GCS | `…-artifacts` (raw/, parsed/, curated/), `…-raw` (corpus, **không đụng tới**) | RAW là write-once |
| Artifact Registry | `asia-southeast1-docker.pkg.dev/scholarlens-dev/scholarlens/{web,api}` | Deploy bằng digest |
| Jobs | `scholarlens-{web-migrate,rag-migrate,db-roles,elt,db-check,rag-check,s2s-check}`, `scholarlens-synth-{web-migrate,rag-migrate,db-roles,elt,functional}` | Job `db-check` nhận script read-only qua args lúc thực thi |
| Service account | `sl-web-run`, `sl-api-run`, `sl-migrator`, `sl-elt-job` | Xem mục 5 |
| Secret | `google-client-secret` (v3 đang dùng; v1, v2 đã disable), `sql-*`, `*-database-url`, `api-assertion-key`, `nextauth-secret`, `gemini-api-key`, `openai-api-key`, 9 secret `synth-*` | Chỉ tham chiếu theo tên |
| Logging | Exclusion `web-oauth-callback-request-query` trên sink `_Default` | Không lưu request log của `/api/auth/callback/` |

## 2. Trạng thái chuẩn (baseline)

- **Traffic:** web `scholarlens-web-b66e1d0` 100 %, API `scholarlens-api-00001-wdn` 100 %. Traffic được ghim theo tên revision.
- **Truy cập:** cả hai private. Truy cập ẩn danh nhận 403.
- **Kiểm nhanh:**
  ```
  gcloud run services describe <svc> --region=asia-southeast1 --format="value(status.traffic[].revisionName,status.traffic[].percent)"
  gcloud run services get-iam-policy <svc> --region=asia-southeast1
  curl -s -o /dev/null -w "%{http_code}" https://scholarlens-web-799956999127.asia-southeast1.run.app/api/health   # 403
  ```

## 3. Môi trường synthetic: triển khai, kiểm thử, rollback

Script tham chiếu: `scripts/gcp/scholarlens-synthetic.ps1`.

```powershell
. .\scripts\gcp\scholarlens-synthetic.ps1
$AR = 'asia-southeast1-docker.pkg.dev/scholarlens-dev/scholarlens'
$W = "$AR/web@sha256:<digest web synthetic>"; $A = "$AR/api@sha256:<digest api>"
Set-SynthJobs -WebImage $W -ApiImage $A
Deploy-SynthApi -ApiImage $A -Suffix <suffix-mới>
Deploy-SynthWeb -WebImage $W -Suffix <suffix-mới> -ChatProvider rag     # hoặc synthetic-double
Invoke-SynthFunctional -Rag            # harness qua IAM, 31 kiểm tra
Invoke-SynthFunctional -Rag -Budget    # chạy cuối cùng: khóa chat tới hết ngày UTC
Restore-Baseline                       # web, API về baseline; gỡ allUsers nếu có
```

- **Build image:**
  1. Build từ một commit đã có, bung bằng `git archive <sha>` vào thư mục tạm.
  2. Web: `docker build -f web/Dockerfile --build-arg SARAG_CONTENT_PROFILE=dev-synthetic --label org.opencontainers.image.revision=<sha> .`
  3. API: `docker build --label org.opencontainers.image.revision=<sha> .`
  4. Push, ghi lại digest.

  Image HUST production phải có `--build-arg SARAG_DEPLOY_CONTEXT=production`, và build sẽ dừng nếu manifest chưa OWNER_APPROVED.
- **Database mới:** `Invoke-SynthDbSetup` (migration và role), sau đó `Publish-SynthRaw` và `Invoke-SynthElt`.
- **Suffix:** mỗi lần deploy cần suffix mới, vì Cloud Run không cho dùng lại tên revision.
- **Traffic:** `Deploy-*` tự chuyển traffic sang revision mới (`Set-Traffic`), vì traffic đang bị ghim.
- **Kiểm thử trên trình duyệt:**
  1. Mở tạm: `gcloud run services add-iam-policy-binding scholarlens-web --member=allUsers --role=roles/run.invoker`.
  2. Sau khi thử xong, chạy `Restore-Baseline`.
  3. Đợi 1–2 phút để IAM lan truyền, rồi kiểm lại xem có trả 403 không.
- **Ngân sách token (`CHAT_DAILY_TOKEN_BUDGET`):**
  - Mỗi ngày UTC dùng chung một sổ cho mỗi database.
  - Đường RAG giữ khoảng 4.800 token mỗi câu, và tính theo usage (khoảng 2.100 token với test double).
  - Một lượt harness RAG tốn khoảng 22.000 token. Khi ngân sách đã cạn trong ngày, các check chat sẽ nhận `BUDGET_EXHAUSTED`. Đó là hành vi đúng; chỉ cần chạy lại vào ngày UTC sau.

## 4. Kiểm tra sau mỗi lần triển khai

| Kiểm tra | Cách làm |
|---|---|
| Chức năng | Lấy log JSON của execution harness (`jsonPayload.event=phase7_check`); `phase7_summary.failed` phải rỗng |
| Không giữ tài nguyên | Check `nothing_held`, hoặc chạy script `docs/review/gcp_dev_deploy_evidence/p7_synth_state_check.mjs` qua job functional (args lúc thực thi) |
| Cô lập DB chính | `p7_db_isolation_check.py` qua job `scholarlens-db-check` (READ ONLY): không có row nào ghi sau mốc thời gian chọn |
| RAW | `gcloud storage ls -r gs://…-artifacts/raw/** --format="value(name,generation,md5_hash,size)"`, so với lần chụp trước |
| Log | Quét các pattern `ya29.`, `eyJhbGci`, `postgresql://u:p@`, `GOCSPX`, `session-token=`, `AIza…`, `sk-…`, `code=4/`; kết quả phải là 0 |
| Metrics | `p7_metrics.py <start> <end> <out.json> [revision-regex]` (Cloud Monitoring, chỉ đọc). Startup lấy từ log: từ "Starting new instance" tới "STARTUP HTTP probe succeeded" |

## 5. IAM (theo dependency thực tế)

| Principal | Quyền | Vì sao |
|---|---|---|
| `sl-web-run` | `run.invoker` trên `scholarlens-api` | BFF gọi API private |
| `sl-web-run` | `run.invoker` trên `scholarlens-web` (thêm ở Phase 7) | Chỉ job harness cần. Có thể gỡ khi không còn chạy harness; chờ owner quyết |
| `sl-web-run` | `roles/cloudsql.client` (project); secret accessor trên từng secret runtime, ví dụ `web-database-url`, `google-client-secret`, `gemini-api-key`, `synth-web-database-url` | Runtime web |
| `sl-api-run` | `roles/cloudsql.client` (project, thêm ở Phase 7); secret accessor `synth-api-database-url`, `synth-api-assertion-key` | API synthetic đọc index. Revision baseline `00001-wdn` không dùng Cloud SQL; chờ owner quyết |
| `sl-migrator` | `roles/cloudsql.client`; secret accessor cho DSN migrator và mật khẩu role | Migration và role |
| `sl-elt-job` | `roles/cloudsql.client`; `storage.objectViewer` và `storage.objectCreator` trên bucket artifacts (không có quyền xóa hay ghi đè) | ELT |
| Default compute SA | `roles/editor` (mặc định của project) | Đề xuất gỡ; chờ owner quyết |

## 6. Cấu hình Cloud Run (Phase 9)

| | Web | API |
|---|---|---|
| CPU / memory | 1 vCPU / **512 MiB** cho revision synthetic (baseline 1 GiB) | 1 vCPU / 512 MiB |
| Concurrency / max instance / min | 20 / 2 / 0 | 10 / 1 / 0 |
| Startup probe | `/api/health`, chu kỳ **1 s**, tối đa 60 lần | `/health`, chu kỳ **1 s**, tối đa 60 lần |
| CPU | Tính theo request, có startup CPU boost | như web |
| Pool DB | `pg.Pool` tối đa 3 kết nối mỗi instance, tức tối đa 6 | 1 kết nối chỉ đọc, các lời gọi được tuần tự hóa |

`min-instances` giữ 0 để không phát sinh chi phí khi rảnh. Cold start đo được: web khoảng 2,5 s, API khoảng 4,5 s.

## 7. Sự cố thường gặp

| Hiện tượng | Nguyên nhân hoặc cách xử lý |
|---|---|
| Deploy xong mà traffic vẫn ở revision cũ | Traffic đang ghim: chạy `update-traffic --to-revisions=<rev>=100` |
| `/api/chat` trả 503 `NOT_CONFIGURED` | `NEXTAUTH_URL` không phải https, hoặc thiếu secret |
| `/api/chat` (rag) trả 502 `PROVIDER_AUTH` | `SARAG_RAG_PRINCIPAL` không có trong `SARAG_TESTERS` của API, hoặc assertion key lệch |
| 429 `BUDGET_EXHAUSTED` | Sổ ngân sách ngày đã đầy; chờ sang ngày UTC mới, hoặc owner tăng `CHAT_DAILY_TOKEN_BUDGET` |
| API 503 `RETRIEVER_UNAVAILABLE` | Không kết nối được DB, hoặc index id sai. Chi tiết nằm trong incident log phía server |
| IAM vừa đổi mà vẫn 200 hoặc 403 | IAM cần khoảng 1–2 phút để lan truyền |
