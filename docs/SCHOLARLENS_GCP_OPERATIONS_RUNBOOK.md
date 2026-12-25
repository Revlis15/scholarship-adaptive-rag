# ScholarLens: runbook vận hành GCP dev (tài liệu tham chiếu chính)

> **Tài liệu lịch sử của môi trường dev, ngày 07/12/2026.** Bản đang chạy và cách vận hành sản phẩm: [PRODUCT_DEPLOYMENT_RUNBOOK.md](product_final/PRODUCT_DEPLOYMENT_RUNBOOK.md).

Cập nhật 07/12/2026 (OPS-01: cặp synthetic `e50dce2` đang phục vụ; B1: web synthetic chạy bằng `sl-synth-web-run`; xem mục 2, 3a, 5). **GCP dev đóng băng: `GCP_DEV_FROZEN_ACCEPTED_WITH_LIMITATIONS`** (Codex nghiệm thu tập trung trên `09ba982`). Baseline, backup/rollback và danh sách D8 nằm ở `docs/review/SCHOLARLENS_GCP_DEV_FREEZE.md`. Không đổi cấu hình, IAM, traffic hay secret nếu owner chưa duyệt. Project `scholarlens-dev`, region `asia-southeast1`.

Mọi lệnh `gcloud` phải ghi rõ `--account=nguyenxnghia151@gmail.com --project=scholarlens-dev`. Script trong `scripts/gcp/` lấy hai giá trị này (cùng số project và OAuth client ID) từ `scripts/gcp/config.local.ps1` (git-ignored; mẫu `config.example.ps1`). Trên Windows, dùng PowerShell cho các lệnh có đối số `/app/...`, vì Git Bash tự đổi các đường dẫn này thành đường dẫn Windows.

## 1. Tài nguyên

| Loại | Tên | Ghi chú |
|---|---|---|
| Cloud Run service | `scholarlens-web` | Private (invoker: `sl-web-run`). Baseline `scholarlens-web-b66e1d0` (HUST, manifest PENDING, nên chỉ có trang rỗng) |
| Cloud Run service | `scholarlens-api` | Private (invoker: `sl-web-run`). Baseline `scholarlens-api-00001-wdn` |
| Cloud SQL | `sl-dev-pg` (PG17, db-f1-micro, 10 GB) | DB `scholarlens` (chính) và `scholarlens_synth` (synthetic) |
| GCS | `…-artifacts` (raw/, parsed/, curated/), `…-raw` (corpus, **không đụng tới**) | RAW là write-once |
| Artifact Registry | `asia-southeast1-docker.pkg.dev/scholarlens-dev/scholarlens/{web,api}` | Deploy bằng digest |
| Jobs | `scholarlens-{web-migrate,rag-migrate,db-roles,elt,db-check,s2s-check}`, `scholarlens-synth-{web-migrate,rag-migrate,db-roles,approve-seal,elt,functional}` | Job synth dùng image `e50dce2` từ 07/12. Từ B1 (07/12, 17:49Z), `synth-elt` chạy bằng `sl-synth-elt-job` và `synth-functional` chạy bằng `sl-synth-web-run`. `synth-approve-seal` (07/12) là approval authority: chạy bằng `sl-migrator`, chỉ nhận DSN của role `sl_synth_approver`. Job `db-check` nhận script read-only qua args lúc thực thi. `s2s-check` là job duy nhất được phép chạy live LLM smoke (`gcp-llm-smoke.mjs`), nên phải giữ. `rag-check` đã xóa ngày 25/11; cấu hình lưu tại `pf_deleted_job_rag_check.yaml` |
| Cleanup policy (Artifact Registry) | `scripts/gcp/artifact-cleanup-policy.json`, **dry-run** | Giữ: `1b62122`, `b66e1d0`, `2b376b08b272`, `9e3934a*`, `02bf7b6-synthetic`, api `c5214be`, 3 bản mới nhất. Xóa phần còn lại khi quá 30 ngày. Chỉ tắt dry-run khi owner đồng ý |
| Service account | `sl-web-run`, `sl-api-run`, `sl-migrator`, `sl-elt-job` (legacy: web rollback `pf-1b62122` và các job của DB chính); `sl-synth-web-run`, `sl-synth-elt-job` (B1: chỉ workload synthetic) | Xem mục 5 |
| Secret | `google-client-secret` (v3 đang dùng; v1, v2 đã disable), `sql-*`, `*-database-url`, `api-assertion-key`, `nextauth-secret`, `gemini-api-key`, `openai-api-key` (v1 của cả hai **disabled** từ 07/12, gate F4; không destroy), 13 secret `synth-*` (07/12 thêm `synth-{replay,approver}-password`, `synth-api-replay-database-url`, `synth-approver-database-url`; `synth-reader-password` và `synth-api-database-url` có v2, revision mới dùng `:2`) | Chỉ tham chiếu theo tên, ghim version |
| Backup / export | Backup on-demand `1796655219727` (07/12, trước OPS-01); export `gs://…-artifacts/backups/sql/scholarlens_synth-pre-ops01-20261207.sql` | Giữ tới khi nghiệm thu độc lập xong |
| Logging | Exclusion `web-oauth-callback-request-query` trên sink `_Default` | Không lưu request log của `/api/auth/callback/` |

## 2. Trạng thái triển khai (cập nhật 07/12/2026, 19:29Z, sau B1)

| Service | Revision nhận 100 % traffic | Image | Rollback |
|---|---|---|---|
| web | `scholarlens-web-ops01iso-e50dce2` (synthetic, SA `sl-synth-web-run`, `CHAT_PROVIDER=rag`, label `test-double`, DB `scholarlens_synth`, ngân sách 60000; tag `t-ops01iso-e50dce2`) | `web@sha256:265e2893ab21507716fd7c37fd045f21d6da890803d106cb55691d27afe2a6a0` (tag `e50dce2-synthetic`) | `scholarlens-web-pf-1b62122` |
| API | `scholarlens-api-ops01-e50dce2` (SA `sl-api-run`, postgres, index `dev-synthetic-v2-e50dce2`, `test-double`) | `api@sha256:a32308642561f173ae4626ab8061ec86e919533f0e1f39c7fa5f5b1df59b1c43` (tag `e50dce2`) | `scholarlens-api-pf-1b62122` |

- **Code:** cả hai image build từ `git archive e50dce2` (accepted baseline), label `org.opencontainers.image.revision=e50dce2a727238264709f01ae4d14320ada18127`, `SARAG_GIT_COMMIT` bằng giá trị đó.
- **Truy cập:** cả hai private (invoker: `sl-web-run` cho web rollback `pf-1b62122`, `sl-synth-web-run` cho web synthetic và harness). Truy cập ẩn danh nhận 403.
- **Rollback (duy nhất được phép):** `Restore-Default` chuyển cả hai về cặp `pf-1b62122` (HUST-pending, API chỉ health, không dùng DB synth), không mất dữ liệu. Cấu hình cặp này: `scripts/gcp/scholarlens-default.ps1`.
- **Không** đưa traffic về `scholarlens-web-ops01-e50dce2` (chạy bằng `sl-web-run`, đọc được DSN chính; B1) hay `scholarlens-web-ops01isotest-e50dce2` (ngân sách kiểm thử 120000). Cả hai ở 0 %, không có tag. **Không** đưa traffic về các revision synthetic cũ (`*-p9-*`, `*-phase7-synth`, image `9e3934a`). Chúng đọc index cũ (nay `LEGACY`) và ghim `synth-api-database-url:1`, mật khẩu đã bị xoay nên chúng không còn đăng nhập DB được. Các revision này và `b66e1d0` / `00001-wdn` còn được giữ ở 0 % (D8: dọn sau nghiệm thu độc lập).
- **Ngân sách chat:** `CHAT_DAILY_TOKEN_BUDGET=60000` trên revision phục vụ. Ngoại lệ kiểm thử 07/12 (owner duyệt): revision riêng 120000 chỉ trong hai lượt harness B1, đã chuyển traffic về 60000 và gỡ tag. Muốn kiểm thử thêm trong ngày khi sổ đã đầy: chờ ngày UTC mới, hoặc owner duyệt lại ngoại lệ (`Deploy-SynthWeb -DailyTokenBudget <n>` với suffix mới, không sửa sổ).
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
Deploy-SynthApi -ApiImage $A -Suffix <suffix-mới> -Commit <sha>   # --no-traffic, tag t-<suffix>
Deploy-SynthWeb -WebImage $W -Suffix <suffix-mới> -Commit <sha>   # --no-traffic, tag t-<suffix>
Set-Traffic scholarlens-api scholarlens-api-<suffix-mới>          # API trước: web pf-1b62122 không gọi API
Invoke-SynthFunctional -Rag -Base <tag URL của web mới>           # 31 kiểm tra trên revision web 0 %
Set-Traffic scholarlens-web scholarlens-web-<suffix-mới>
Invoke-SynthFunctional -Rag            # lại 31 kiểm tra qua URL chính
Invoke-SynthFunctional -Rag -Budget    # chạy cuối cùng: khóa chat tới hết ngày UTC
Restore-Default                        # web, API về pf-1b62122; gỡ allUsers nếu có
```

### 3a. OPS-01 (contract `e50dce2`, đã chạy 07/12/2026)

Kế hoạch và quyết định của owner: `docs/review/SCHOLARLENS_GCP_DEV_OPS01_DEPLOYMENT_PLAN.md`. Bàn giao nghiệm thu: `docs/review/SCHOLARLENS_GCP_DEV_OPS01_CODEX_HANDOFF.md`.

1. `Backup-SynthDb -Label <nhãn>`: backup on-demand (chỉ dùng cho thảm họa, vì restore ghi đè mọi DB của instance), cộng export riêng `scholarlens_synth`. Export cần SA của instance có `roles/storage.objectCreator` **không điều kiện** trên bucket: grant giới hạn theo prefix bị Cloud SQL từ chối (HTTP 412). Hàm này cấp quyền ngay trước export và gỡ ngay sau đó.
2. `python scripts/gcp/make_ops01_secrets.py [--dry-run]`: tạo secret replay/approver và thêm v2 cho reader. Không in giá trị. `Grant-Ops01Iam` cấp quyền.
3. `Set-SynthJobs`, `Invoke-SynthDbSetup` (migration `0002`–`0008`, bootstrap 5 role, xoay mật khẩu reader), `Invoke-SynthDbCheck -MarkStale`.
4. Owner: `sarag-job keygen` (offline, key chỉ dùng cho synthetic, lưu ngoài repo), `scripts/gcp/synthetic_allowlist_payload.py`, `sarag-job sign-allowlist`, `Publish-SynthAllowlist -Signed <file>` (ghi một lần, có đối chiếu sha của manifest).
5. `Invoke-SynthApprove`, rồi `Invoke-SynthElt`, rồi `Invoke-SynthDbCheck`: `identity.ok` phải là `true`.
6. Deploy hai revision (khối lệnh ở trên), harness trên tag, chuyển traffic, harness qua URL chính.
7. Kiểm tra xoay credential: `scripts/gcp/ops01_reader_rotation_probe.py` qua job `scholarlens-db-check`. Kết quả đúng: v1 bị từ chối, v2 đăng nhập được, reader không ghi được, mọi session reader đều mở sau mốc rotation.
8. **B1, định danh riêng cho synthetic** (sau nghiệm thu độc lập; kế hoạch mục 9):
   1. `New-SynthIdentities; Grant-SynthIdentityIam` (idempotent). Đường dẫn bucket mà ELT synthetic được đọc/tạo nằm trong `$script:SynthEltPaths`, lấy từ `scholarlens_synth` bằng `scripts/gcp/ops01_storage_paths.py`. Một lần build lại sinh key mới (tài liệu khác, chunking khác) thì phải cập nhật danh sách này và chạy lại grant **trước** khi chạy ELT.
   2. `Set-SynthJobs` (job `synth-elt`, `synth-functional` nhận SA mới), `Deploy-SynthWeb` (revision web mới chạy bằng `sl-synth-web-run`).
   3. Kiểm quyền: `scripts/gcp/ops01_permission_check.ps1 -Out <file>` (Policy Troubleshooter cộng `ops01_storage_condition_check.py` cho object-level; `failed` phải là 0) và `scripts/gcp/ops01_runtime_permissions.ps1 -Out <file>` (`testIamPermissions` từ trong job, không đọc payload).
   4. Harness trên tag, `Set-Traffic`, harness qua URL chính, rồi `Remove-RevisionTag` cho mọi tag còn trỏ tới revision synthetic chạy bằng SA legacy.

- **Build image:**
  1. Build từ một commit đã có, bung bằng `git archive <sha>` vào thư mục tạm.
  2. Web: `docker build -f web/Dockerfile --build-arg SARAG_CONTENT_PROFILE=dev-synthetic --label org.opencontainers.image.revision=<sha> .`
  3. API: `docker build --label org.opencontainers.image.revision=<sha> .`
  4. Push, ghi lại digest.

  Image HUST production phải có `--build-arg SARAG_DEPLOY_CONTEXT=production`, và build sẽ dừng nếu manifest chưa OWNER_APPROVED.
- **Database mới:** `Invoke-SynthDbSetup` (migration và role), sau đó publish allowlist đã ký, `Invoke-SynthApprove` và `Invoke-SynthElt` (mục 3a).
- **Suffix:** mỗi lần deploy cần suffix mới, vì Cloud Run không cho dùng lại tên revision.
- **Traffic:** `Deploy-Synth*` deploy với `--no-traffic` và tag `t-<suffix>`. Chuyển traffic bằng `Set-Traffic` (traffic đang bị ghim).
- **Harness:** `Invoke-SynthFunctional` chạy qua `scripts/gcp/functional_shim.js`, vì image web `e50dce2` thiếu `egress.mjs` và `body.mjs` cho script operator. `-Base <tag URL>` kiểm thử revision chưa nhận traffic.
- **Kiểm thử trên trình duyệt:**
  1. Mở tạm: `gcloud run services add-iam-policy-binding scholarlens-web --member=allUsers --role=roles/run.invoker`.
  2. Sau khi thử xong, gỡ `allUsers` (`Restore-Default` cũng gỡ, nhưng đồng thời chuyển traffic về `pf-1b62122`).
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
| `sl-web-run` | `run.invoker` trên `scholarlens-web` (thêm ở Phase 7) | Từ B1, job `synth-functional` chạy bằng `sl-synth-web-run`, nên grant này không còn cần cho harness. Giữ nguyên trong lượt B1 (không sửa SA legacy); gỡ khi owner duyệt |
| `sl-web-run` | `roles/cloudsql.client` (project); secret accessor trên từng secret runtime, ví dụ `web-database-url`, `google-client-secret`, `gemini-api-key`, `synth-web-database-url` | Runtime web |
| `sl-api-run` | `roles/cloudsql.client` (project, thêm ở Phase 7); secret accessor `synth-api-database-url`, `synth-api-assertion-key` | **Giữ**: FastAPI cần Cloud SQL ở cấu hình synthetic và RAG (cũng như khi tích hợp corpus). Revision mặc định `pf-1b62122` (chỉ có health) không gắn Cloud SQL |
| `sl-migrator` | `roles/cloudsql.client`; secret accessor cho DSN migrator, mật khẩu role và `synth-approver-database-url`; `storage.objectViewer` trên bucket artifacts, có điều kiện prefix `raw/manifests/` (07/12) | Migration, role, approval authority (`synth-approve-seal`). `sl-elt-job` không đọc được secret approver |
| `sl-api-run` (bổ sung 07/12) | secret accessor `synth-api-replay-database-url` | Replay role (C2) của `/api/v1/answer` |
| SA của instance Cloud SQL | Không có quyền thường trực trên bucket. Chỉ được cấp `objectCreator` tạm thời trong `Backup-SynthDb` | Export SQL |
| `sl-elt-job` | `roles/cloudsql.client`; `storage.objectViewer` và `storage.objectCreator` trên bucket artifacts (không có quyền xóa hay ghi đè); secret accessor `rag-database-url` và `synth-rag-database-url` (quyền synth giữ nguyên trong lượt B1, theo phê duyệt) | ELT của DB chính. **Không** còn chạy job synthetic nào từ B1 |
| `sl-synth-web-run` (B1) | `roles/cloudsql.client`; secret accessor `synth-web-database-url`, `synth-nextauth-secret`, `synth-api-assertion-key`, `google-client-secret`; `run.invoker` trên `scholarlens-web` và `scholarlens-api` | Revision web synthetic và job `synth-functional`. Không đọc được DSN chính, secret approver/migrator, key LLM; không có quyền trên SA, job hay bucket nào |
| `sl-synth-elt-job` (B1) | `roles/cloudsql.client`; secret accessor `synth-rag-database-url`; trên bucket artifacts: `objectViewer` và `objectCreator` có điều kiện `resource.name` theo đúng đường dẫn synthetic (4 binding `b1-synth-elt-{read,create}-N`, mỗi điều kiện ≤ 10 vế) | Job `synth-elt`. Không list, không xóa/ghi đè, không đọc object của DB chính hay backup |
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
1. Cặp synthetic đang phục vụ: web `ops01iso-e50dce2` (từ B1), API `ops01-e50dce2`. Không dùng `*-p9-probe`: revision này đọc index `LEGACY` và không còn đăng nhập DB được sau khi mật khẩu reader bị xoay.
2. Mở `allUsers` trên web (cần owner duyệt; hiện đang private).
3. Thử trên trình duyệt.
4. Gỡ `allUsers`, rồi kiểm lại xem có trả 403 không.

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
| Harness: `ERR_MODULE_NOT_FOUND …/lib/server/egress.mjs` | Image web `e50dce2` thiếu module này cho script operator. Dùng `Invoke-SynthFunctional` (đã kèm shim). Cách sửa gốc là sửa `web/Dockerfile`, cần owner duyệt riêng |
| Harness vào tag URL: 401 ở mọi check | Cloud Run không nhận audience là tag URL. Dùng `-Base`, khi đó audience là URL chính của service |
| `gcloud sql export sql` trả 412 | SA của instance chưa có quyền tạo object trên bucket. Grant có điều kiện theo prefix không đủ (xem mục 3a) |
| API `RETRIEVER_UNAVAILABLE` sau khi API trỏ về index cũ | Index cũ là `LEGACY` từ `0002`: reader từ chối (`INDEX_PROVENANCE_MISSING`). Chỉ dùng `dev-synthetic-v2-e50dce2` |
| IAM trả 400 `ConditionComplexityCheck: Logical operators count must not be more than 12` | Một điều kiện có quá 12 toán tử. Tách thành nhiều binding cùng role, mỗi điều kiện ≤ 10 vế (`Grant-SynthIdentityIam` đã làm vậy) |
| Policy Troubleshooter báo lỗi `accessTuple.fullResourceName` với object GCS, hoặc báo `CANNOT_ACCESS` cho grant theo `resource.name` vẫn chạy được | Troubleshooter không đánh giá điều kiện object của storage. Dùng `ops01_storage_condition_check.py` (đánh giá policy live; đã có đối chứng với grant không điều kiện) |
| `objects/.../iam/testPermissions` trả 400 `Invalid argument` | `storage.objects.create` là quyền cấp bucket, không hỏi được ở cấp object. Chỉ hỏi `get`, `update`, `delete` |
