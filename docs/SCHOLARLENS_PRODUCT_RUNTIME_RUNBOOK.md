# ScholarLens product: runbook runtime (D1 R2 → D2)

> Hồ sơ bàn giao cuối cùng (24/12/2026): [product_final](product_final/PRODUCT_FINAL_RELEASE_REPORT.md). Về thứ tự chuyển traffic, rollback và quyền truy cập công khai của web, theo hồ sơ đó.

Tài liệu tham chiếu cho cấu hình runtime đã được owner nghiệm thu:
- D1 R2 ngày 19/12/2026 (`D1_PRIVATE_DEPLOYMENT_VERIFIED_WITH_LIMITATIONS`);
- các thay đổi của D2 readiness.

Mọi giá trị dưới đây đều có trong `deploy/product/deploy_private.ps1`. Không cấu hình nào chỉ tồn tại trên Cloud Run Console.

- Project `scholarlens-dev`, region `asia-southeast1`.
- Cloud SQL `sl-dev-pg` (PostgreSQL 17, db-f1-micro).

## 1. Dữ liệu và model (không đổi khi deploy)

| Thành phần | Giá trị |
|---|---|
| Index | `sl-product-hust-rolling92-bgem3-v1`, 92 nguồn, 453 chunk, trong database `scholarlens_r2` |
| Identity của index | `6279fd4829f9471eb7ce05ef0e38a4053c3f41b4473edf023213b31fb6173eea` |
| Index lịch sử (chỉ xác minh câu trả lời cũ) | `sl-product-hust-strict79-bgem3-v1`, 79 nguồn, 378 chunk, trong database `scholarlens`; identity `5f81f7edccf68cf6896dc6ec9257a1b7756738d4967b506ab9e5a04803863378` |
| Manifest Khám phá | 30 chương trình, 33 kỳ, 68 nguồn (snapshot 2.2.1) |
| OpenAI | Model chính `gpt-6-luna` (tính phí): trần 0,05 USD/ngày, 1,50 USD tổng; secret `openai-api-key` version **2** |
| Gemini | Dự phòng `gemini-3.5-flash-lite`, dùng khi OpenAI lỗi hoặc chạm trần; có thể thay bằng `gemini-3.1-flash-lite` (chỉ đổi thủ công giá trị `GEMINI_MODEL`); secret `gemini-api-key` version **2**; Free Tier (`GEMINI_FREE_TIER_VERIFIED=1`); không dùng Paid Tier |
| Đầu ra model | Tối đa 1.024 token, timeout 25 s (OpenAI tối đa 17 s, chừa 8 s cho Gemini) |

### Hai database trên `sl-dev-pg`

| Database | Nội dung | Kết nối |
|---|---|---|
| `scholarlens` | Tài khoản, hội thoại, chương trình đã lưu, hạn mức, replay; index lịch sử | Web: `web-database-url`. API: `api-replay-database-url` (replay), `api-database-url` (`sl_reader`, chỉ đọc schema `rag`) |
| `scholarlens_r2` | Chỉ index sản phẩm (schema `rag`) | API: `r2-api-database-url` (`sl_reader`, chỉ đọc). Job dựng index: `r2-rag-database-url`, `r2-approver-database-url`, `r2-rag-migrate-database-url` |

`sl_app` (web) và `sl_replay` không có quyền kết nối tới `scholarlens_r2`.

### Index lịch sử và lần cập nhật corpus tiếp theo

- Mỗi câu trả lời đã lưu gắn với `index@identity` sinh ra nó. API xác nhận câu trả lời đó bằng đúng index ấy, khai báo trong `SARAG_RAG_HISTORY_INDEXES`. Chat mới chỉ tìm trong index đang phục vụ.
- Nguồn chỉ được xác nhận khi index lịch sử **và** chính sách trong database đang phục vụ đều cho phép. Không xác minh được thì câu trả lời bị ẩn như trước.
- Khi thu hồi một nguồn: thu hồi trong database của index đang phục vụ. Nếu nguồn không còn trong index đó, thu hồi trong database của index lịch sử chứa nó.
- Khi cập nhật corpus: thêm index đang phục vụ vào `$HistoryIndexes` của `deploy_private.ps1`, thêm secret của database chứa nó, rồi mới đổi `$Index`. Không cần sửa code. Không xóa index còn câu trả lời gắn vào.

## 2. Cloud Run

| | API `scholarlens-api` | Web `scholarlens-web` |
|---|---|---|
| Service account | `sl-api-run` | `sl-web-run` |
| CPU / RAM | 1 vCPU / 4 GiB | 1 vCPU / 512 MiB |
| Execution environment | gen2 | mặc định |
| CPU | Chỉ cấp khi có request (`--cpu-throttling`); có startup CPU boost | Như API |
| Instances | min 0, max 1 | min 0, max 2 |
| Concurrency | 10 | 20 |
| Request timeout | 60 s | 90 s |
| Startup probe | HTTP `/ready`: period 2 s, timeout 1 s, failure 90 (cửa sổ 180 s) | HTTP `/api/health`: period 1 s, failure 60 |
| IAM invoker | `sl-web-run`, `sl-synth-web-run` | `sl-web-run`, `sl-synth-web-run` (private) |
| Biến môi trường riêng | `OMP_NUM_THREADS=1` (trong image), `SARAG_RAG_PRELOAD=1`, `SARAG_PRELOAD_PREFETCH` (trong image) | `CHAT_RAG_CONTEXT_TOKENS=5600` |

Ghi chú:
- **`/ready` của API** chỉ trả 200 khi index đã mở và BGE-M3 đã nạp xong. Trước đó trả 503 (`loading`). Preload thử lại 4 lần, sau đó giữ trạng thái `failed`.
- **Bộ nhớ:** RSS đỉnh của API khoảng 2,1 GB, nên 2 GiB sẽ OOM.
- **`OMP_NUM_THREADS=1`** là bắt buộc. Với 12 thread torch trên 1 vCPU, embed một câu hỏi mất 3,3 s thay vì 0,13 s.
- **`CHAT_RAG_CONTEXT_TOKENS=5600`:** pipeline sản phẩm đưa tối đa 8 chunk × 1200 ký tự vào prompt. Để mặc định 4000 thì API trả 422 `PROVIDER_INPUT_LIMIT`.

## 3. Timeout giữa các tầng

Model 25 s < BFF 55 s (`PROVIDER_DEADLINE_MS`) < assertion 60 s = API request 60 s < web request 90 s.

- API chỉ cho model phần thời gian BFF còn chờ: thời điểm assertion hết hạn trừ 8 s, và không quá 25 s.
- Nếu còn dưới 3 s, API không gọi model và trả `DEADLINE_TOO_SHORT` (504).
- BFF hủy request khi tới deadline của mình.
- Cold start khoảng 40 s, cộng thời gian gọi model, vẫn nằm trong 55 s.

## 4. Giới hạn và ngân sách (BFF, PostgreSQL)

| Giới hạn | Giá trị |
|---|---|
| Khách | 4 câu/phút, 30 câu/ngày, dùng chung một bộ đếm trên Cloud Run (không tin IP client) |
| Tổng mọi khách | 50 câu/ngày |
| Người đăng nhập | 4 câu/phút, 20 câu/ngày |
| Đồng thời | 2 request toàn hệ thống; 1 request cho mỗi người (lease, trả 429 `BUSY`) |
| Ngân sách | 150.000 token/ngày |

Quyết toán reservation:
- Mỗi reservation được quyết toán đúng một lần.
- **0 token:** khi provider không được gọi, hoặc khi API báo đã từ chối trước khi gọi model (`BUDGET_TOO_SMALL`, `DEADLINE_TOO_SHORT`, kiểm tra mode/payload/replay).
- **Usage thực tế:** khi gọi thành công.
- **Tính trọn reservation:** khi không xác định được trạng thái provider (timeout, 5xx).

## 5. Deploy một revision private mới

```powershell
$AR = "asia-southeast1-docker.pkg.dev/scholarlens-dev/scholarlens"
$T = "d2-<commit>"
docker build -f deploy/product-api/Dockerfile --label org.opencontainers.image.revision=<commit> -t "$AR/api:$T" .
docker build -f web/Dockerfile --label org.opencontainers.image.revision=<commit> -t "$AR/web:$T" .   # gate metadata R3: phải là 0 problem
docker push "$AR/api:$T"; docker push "$AR/web:$T"                                                      # ghi lại digest
pwsh deploy/product/deploy_private.ps1 -Service api -Image "$AR/api@sha256:<digest>" -Commit <commit> -Suffix d2-<commit> -Tag t-d2
pwsh deploy/product/deploy_private.ps1 -Service web -Image "$AR/web@sha256:<digest>" -Commit <commit> -Suffix d2-<commit> -Tag t-d2
```

- Script không chuyển traffic và không đổi IAM.
- Kiểm tra trên URL của tag trước: `https://t-d2---scholarlens-{api,web}-ymldt56cyq-as.a.run.app`.

Sau đó chuyển traffic:

```powershell
gcloud run services update-traffic scholarlens-api --project=scholarlens-dev --region=asia-southeast1 --to-revisions=scholarlens-api-d2-<commit>=100
gcloud run services update-traffic scholarlens-web --project=scholarlens-dev --region=asia-southeast1 --to-revisions=scholarlens-web-d2-<commit>=100
```

## 6. Kiểm tra sau deploy

1. Log của API có `rag preload ready in … s` và `STARTUP HTTP probe succeeded`. Mỗi instance có đúng một dòng `Loading SentenceTransformer`.
2. Không có `Memory limit` hay `preload failed`. Metric `container/memory/utilizations` p99 nhỏ hơn 0,6.
3. Log `trace=… timings retrieval_ms=… generation_ms=…` cho mỗi câu trả lời.
4. Ẩn danh nhận 403 trên cả hai service. `/docs` của API trả 404.
5. `chat_budget_days`: `inflight=0` và `reserved=0` khi hệ thống rảnh. Không có reservation nào `RESERVED` hoặc `DISPATCHED` quá lease.

## 7. Rollback

Đang phục vụ từ 24/12/2026: API `scholarlens-api-r2-2145e46`, web `scholarlens-web-r2f-161537a`.

| Đích | Revision |
|---|---|
| Trước đợt cập nhật corpus 24/12/2026 (= Public Beta 19/12) | API `scholarlens-api-fuat-8854561`, web `scholarlens-web-beta-9b306dd` |
| D2 trang pháp lý (19/12) | API `scholarlens-api-fuat-8854561`, web `scholarlens-web-legal-da9b9f5` |
| D2 Final UAT (19/12) | API `scholarlens-api-fuat-8854561`, web `scholarlens-web-fuat-8854561` |
| D2 UAT 2 | API `scholarlens-api-d2u2-6ecdecd`, web `scholarlens-web-d2u2-6ecdecd` |
| D1 (nghiệm thu 19/12) | API `scholarlens-api-d1f-33bf3cc`, web `scholarlens-web-d1f2-9caa8a1` |
| OPS-01 (synthetic) | API `scholarlens-api-ops01-e50dce2`, web `scholarlens-web-ops01iso-e50dce2`. Web chạy bằng `sl-synth-web-run`: phải cấp lại `run.invoker` trên API cho tài khoản này trước (đã gỡ ngày 19/12/2026). |

```powershell
gcloud run services update-traffic scholarlens-api --project=scholarlens-dev --region=asia-southeast1 --to-revisions=scholarlens-api-fuat-8854561=100
gcloud run services update-traffic scholarlens-web --project=scholarlens-dev --region=asia-southeast1 --to-revisions=scholarlens-web-beta-9b306dd=100
```

- Rollback chỉ chuyển traffic, không đổi dữ liệu: dữ liệu người dùng nằm trong một database, mỗi revision API giữ index và secret của nó.
- Sau khi rollback về revision trước 24/12/2026, câu trả lời sinh từ index mới tạm bị ẩn (revision cũ không biết index đó); bản ghi vẫn còn và hiện lại khi chuyển tới revision mới.
- Backup Cloud SQL trước đợt 24/12/2026: `1798101999913`.
- Lệnh trên đưa về bản trước đợt 24/12/2026; chuyển web trước, API sau. Khi chuyển về D1 sẽ mất các thay đổi D2: hạn nộp, hoàn trả token, deadline theo request.
- Backup Cloud SQL R1: `1797605354667`.

## 8. IAP cho UAT và rollback về baseline

Trạng thái trong UAT (19/12/2026):
- IAP bật trực tiếp trên `scholarlens-web` (annotation `run.googleapis.com/iap-enabled=true`), không có load balancer. OAuth client do owner tạo bằng "Auto Generate Credentials".
- Policy IAP của service web: `roles/iap.httpsResourceAccessor` = 1 tài khoản thử nghiệm của owner.
- `run.invoker` của web có thêm IAP service agent `service-799956999127@gcp-sa-iap.iam.gserviceaccount.com`.
- API không đổi.

Rollback về baseline (sau khi owner nghiệm thu). **Tắt IAP thôi chưa phải là rollback.**

```powershell
$G = @("--project=scholarlens-dev", "--region=asia-southeast1")
gcloud run services update scholarlens-web @G --no-iap
gcloud run services remove-iam-policy-binding scholarlens-web @G --member=serviceAccount:service-799956999127@gcp-sa-iap.iam.gserviceaccount.com --role=roles/run.invoker
# Policy IAP: setIamPolicy với bindings rỗng (REST, vì gcloud iap cần API cloudresourcemanager đang tắt)
$tok = gcloud auth print-access-token
$u = "https://iap.googleapis.com/v1/projects/799956999127/iap_web/cloud_run-asia-southeast1/services/scholarlens-web"
Invoke-RestMethod -Method Post -Uri "$u`:setIamPolicy" -Headers @{Authorization="Bearer $tok"} -ContentType application/json -Body '{"policy":{}}'
```

Kiểm tra:
- Annotation IAP không còn.
- `run.invoker` của web chỉ còn `sl-web-run` và `sl-synth-web-run` (và `allUsers` sau khi phát hành). Của API chỉ còn `sl-web-run`: quyền của `sl-synth-web-run` trên API đã bị gỡ ngày 19/12/2026.
- `getIamPolicy` của IAP không còn binding nào.
- Owner tự xóa OAuth client sinh tự động cho IAP. Không xóa client `799956999127-r53s…` của Google Login trong ứng dụng.

## 9. Phát hành công khai (chỉ khi owner phê duyệt)

Điều kiện trước:
1. §8 đã xong.
2. Đã xóa tài khoản thử nghiệm theo xác nhận của owner.
3. Google Auth Platform → Audience: ứng dụng ở trạng thái **In production** (không còn "Testing"). Ở trạng thái Testing, chỉ test user đăng nhập được và token hết hạn sau 7 ngày. Ứng dụng chỉ dùng scope `openid email profile` (không nhạy cảm).
4. Budget `scholarlens-dev monthly ~30 USD` (800.000 VND; ngưỡng 50/80/100 %) còn hiệu lực.

Mở web (API **vẫn private**: chỉ `sl-web-run` gọi được):

```powershell
gcloud run services add-iam-policy-binding scholarlens-web --project=scholarlens-dev --region=asia-southeast1 --member=allUsers --role=roles/run.invoker
```

Kiểm thử từ bên ngoài ngay sau khi mở (máy không đăng nhập Google Cloud, không cookie):

```powershell
$W = "https://scholarlens-web-799956999127.asia-southeast1.run.app"
foreach ($u in "/", "/privacy", "/terms") { "$u " + (Invoke-WebRequest "$W$u" -MaximumRedirection 0 -SkipHttpErrorCheck).StatusCode }   # cần 200
(Invoke-WebRequest "https://scholarlens-api-799956999127.asia-southeast1.run.app/ready" -SkipHttpErrorCheck).StatusCode            # cần 403
```

Google Auth Platform → Branding:
- trang chủ `$W`;
- chính sách `$W/privacy`;
- điều khoản `$W/terms`.

`*.run.app` nằm trong Public Suffix List: authorized domain là cả host. Nếu Google không chấp nhận, để trống ba URL này; scope cơ bản không cần brand verification.

Rollback phát hành:
- Gỡ đúng binding trên: `remove-iam-policy-binding … --member=allUsers --role=roles/run.invoker`.
- Rollback mã: §7.

## 10. Theo dõi 48 giờ sau phát hành

Phát hành Public Beta: 19/12/2026 14:51Z.
- Web `scholarlens-web-beta-9b306dd`, API `scholarlens-api-fuat-8854561`.
- Backup trước phát hành `1797691640662`.
- Chỉ giữ tag `t-beta`. Gỡ các tag cũ vì `allUsers` áp cho mọi URL tag của service.

```powershell
pwsh deploy/product/monitor_release.ps1 -Since 2026-12-19T14:51:00Z   # chỉ đọc
```


- Log của API: `rag preload ready`, lỗi 5xx, `DEADLINE_TOO_SHORT`, OOM.
- `chat_budget_days`: `used` so với 150.000; `inflight=0` khi rảnh.
- Số request 429 (`RATE_LIMITED`, `BUSY`, `BUDGET_EXHAUSTED`).
- Billing report theo ngày của project. Chạm ngưỡng 80 % budget thì gỡ `allUsers` (§9) trước, điều tra sau.