# ScholarLens: runbook vận hành GCP dev (tài liệu tham chiếu chính)

Cập nhật 24/11/2026. Project `scholarlens-dev`, region `asia-southeast1`.

Mọi lệnh `gcloud` phải ghi rõ `--account=nguyenxnghia151@gmail.com --project=scholarlens-dev`. Script trong `scripts/gcp/` lấy hai giá trị này (cùng số project và OAuth client ID) từ `scripts/gcp/config.local.ps1` (git-ignored; mẫu `config.example.ps1`). Trên Windows, dùng PowerShell cho các lệnh có đối số `/app/...`, vì Git Bash tự đổi các đường dẫn này thành đường dẫn Windows.

## 1. Tài nguyên

| Loại | Tên | Ghi chú |
|---|---|---|
| Cloud Run service | `scholarlens-web` | Private (invoker: `sl-web-run`). Baseline `scholarlens-web-b66e1d0` (HUST, manifest PENDING, nên chỉ có trang rỗng) |
| Cloud Run service | `scholarlens-api` | Private (invoker: `sl-web-run`). Baseline `scholarlens-api-00001-wdn` |
| Cloud SQL | `sl-dev-pg` (PG17, db-f1-micro, 10 GB) | DB `scholarlens` (chính) và `scholarlens_synth` (synthetic) |
| GCS | `…-artifacts` (raw/, parsed/, curated/), `…-raw` (corpus, **không đụng tới**) | RAW là write-once |
| Artifact Registry | `asia-southeast1-docker.pkg.dev/scholarlens-dev/scholarlens/{web,api}` | Deploy bằng digest |
| Jobs | `scholarlens-{web-migrate,rag-migrate,db-roles,elt,db-check,s2s-check}`, `scholarlens-synth-{web-migrate,rag-migrate,db-roles,elt,functional}` | Job `db-check` nhận script read-only qua args lúc thực thi. `s2s-check` là job duy nhất được phép chạy live LLM smoke (`gcp-llm-smoke.mjs`), nên phải giữ. `rag-check` đã xóa ngày 25/11; cấu hình lưu tại `pf_deleted_job_rag_check.yaml` |
| Cleanup policy (Artifact Registry) | `scripts/gcp/artifact-cleanup-policy.json`, **dry-run** | Giữ: `1b62122`, `b66e1d0`, `2b376b08b272`, `9e3934a*`, `02bf7b6-synthetic`, api `c5214be`, 3 bản mới nhất. Xóa phần còn lại khi quá 30 ngày. Chỉ tắt dry-run khi owner đồng ý |
| Service account | `sl-web-run`, `sl-api-run`, `sl-migrator`, `sl-elt-job` | Xem mục 5 |
| Secret | `google-client-secret` (v3 đang dùng; v1, v2 đã disable), `sql-*`, `*-database-url`, `api-assertion-key`, `nextauth-secret`, `gemini-api-key`, `openai-api-key`, 9 secret `synth-*` | Chỉ tham chiếu theo tên |
| Logging | Exclusion `web-oauth-callback-request-query` trên sink `_Default` | Không lưu request log của `/api/auth/callback/` |

## 2. Trạng thái triển khai (cập nhật 25/11/2026, 07:06Z)

| Service | Revision nhận 100 % traffic | Image | Rollback đã xác minh |
|---|---|---|---|
| web | `scholarlens-web-pf-1b62122` (HUST-pending, standalone, 512 MiB, probe 1 s) | `web@sha256:b8ac9c9f80b8cd111566a049e75d1dbf787ef51b8a43ff162ccb569f9bac17dd` (tag `1b62122`) | `scholarlens-web-b66e1d0` |
| API | `scholarlens-api-pf-1b62122` (chỉ có health) | `api@sha256:f6d746c60280006ad44c4fe9d8c393a1abb87b65b366ccb458384364c5689828` (tag `1b62122`) | `scholarlens-api-00001-wdn` |

- **Cấu hình:** env, secret, service account và Cloud SQL giống hệt baseline. Khác biệt duy nhất là `SARAG_GIT_COMMIT`. Script tái lập: `scripts/gcp/scholarlens-default.ps1` (`Deploy-DefaultApi`, `Deploy-DefaultWeb`).
- **Truy cập:** cả hai private. Truy cập ẩn danh nhận 403.
- **Rollback về baseline cũ:** `Restore-Baseline` (trong `scholarlens-synthetic.ps1`) chuyển traffic về `b66e1d0` / `00001-wdn`.
- **Revision synthetic còn giữ** (0 % traffic): `*-p9-rag`, `*-p9-probe`, web `p9-double`, `p9-ab-old`, `*-phase7-synth`.
- Traffic được ghim theo tên revision.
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
| `sl-web-run` | `run.invoker` trên `scholarlens-web` (thêm ở Phase 7) | **Giữ**: job `scholarlens-synth-functional` chạy bằng `sl-web-run` và gọi web private qua IAM. Gỡ thì harness không chạy được |
| `sl-web-run` | `roles/cloudsql.client` (project); secret accessor trên từng secret runtime, ví dụ `web-database-url`, `google-client-secret`, `gemini-api-key`, `synth-web-database-url` | Runtime web |
| `sl-api-run` | `roles/cloudsql.client` (project, thêm ở Phase 7); secret accessor `synth-api-database-url`, `synth-api-assertion-key` | **Giữ**: FastAPI cần Cloud SQL ở cấu hình synthetic và RAG (cũng như khi tích hợp corpus). Revision mặc định `pf-1b62122` (chỉ có health) không gắn Cloud SQL |
| `sl-migrator` | `roles/cloudsql.client`; secret accessor cho DSN migrator và mật khẩu role | Migration và role |
| `sl-elt-job` | `roles/cloudsql.client`; `storage.objectViewer` và `storage.objectCreator` trên bucket artifacts (không có quyền xóa hay ghi đè) | ELT |
| Default compute SA | `roles/editor` (mặc định của project) | **Giữ nguyên** (chưa đủ bằng chứng để gỡ). Không service hay job nào dùng SA này; mọi service và job đều chạy bằng SA riêng (đã kiểm 25/11). Trước khi gỡ cần kiểm thêm các dịch vụ GCP có thể dùng ngầm SA này (Cloud Build, các API sau này) |

## 6. Cấu hình Cloud Run (Phase 9)

| | Web | API |
|---|---|---|
| CPU / memory | 1 vCPU / **512 MiB** (revision mặc định `pf-1b62122` và synthetic; baseline cũ `b66e1d0` dùng 1 GiB) | 1 vCPU / 512 MiB |
| Concurrency / max instance / min | 20 / 2 / 0 | 10 / 1 / 0 |
| Startup probe | `/api/health`, chu kỳ **1 s**, tối đa 60 lần | `/health`, chu kỳ **1 s**, tối đa 60 lần |
| CPU | Tính theo request, có startup CPU boost | như web |
| Pool DB | `pg.Pool` tối đa 3 kết nối mỗi instance, tức tối đa 6 | 1 kết nối chỉ đọc, các lời gọi được tuần tự hóa |

`min-instances` giữ 0 để không phát sinh chi phí khi rảnh. Cold start đo được: web khoảng 2,4–2,5 s, API khoảng 4,2–4,5 s (revision `pf-1b62122`: web 2,35 s, API 4,21 s).

**Nghiệm thu giao diện RAG trên trình duyệt (khi owner cần).**
1. Chuyển traffic sang revision synthetic: `Set-Traffic scholarlens-api scholarlens-api-p9-probe; Set-Traffic scholarlens-web scholarlens-web-p9-probe`.
2. Mở `allUsers` trên web.
3. Thử trên trình duyệt.
4. Đưa về revision mặc định: chuyển traffic về `scholarlens-{web,api}-pf-1b62122` rồi gỡ `allUsers`.

Đường RAG dùng ngân sách ngày của database synth.

## 7. Sự cố thường gặp

| Hiện tượng | Nguyên nhân hoặc cách xử lý |
|---|---|
| Deploy xong mà traffic vẫn ở revision cũ | Traffic đang ghim: chạy `update-traffic --to-revisions=<rev>=100` |
| `/api/chat` trả 503 `NOT_CONFIGURED` | `NEXTAUTH_URL` không phải https, hoặc thiếu secret |
| `/api/chat` (rag) trả 502 `PROVIDER_AUTH` | `SARAG_RAG_PRINCIPAL` không có trong `SARAG_TESTERS` của API, hoặc assertion key lệch |
| 429 `BUDGET_EXHAUSTED` | Sổ ngân sách ngày đã đầy; chờ sang ngày UTC mới, hoặc owner tăng `CHAT_DAILY_TOKEN_BUDGET` |
| API 503 `RETRIEVER_UNAVAILABLE` | Không kết nối được DB, hoặc index id sai. Chi tiết nằm trong incident log phía server |
| IAM vừa đổi mà vẫn 200 hoặc 403 | IAM cần khoảng 1–2 phút để lan truyền |
