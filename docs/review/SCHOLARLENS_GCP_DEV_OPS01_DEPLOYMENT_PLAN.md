# ScholarLens: kế hoạch triển khai GCP dev (OPS-01), chờ owner duyệt

- Ngày: 07/12/2026. Nhánh `deploy/gcp-dev-v1.2`; code đã nghiệm thu `e50dce2`, docs freeze `15cc460`.
- Trạng thái: **`GCP_DEV_DEPLOYED_PENDING_INDEPENDENT_ACCEPTANCE`** (07/12/2026, 15:55Z). Trạng thái trước đó: `GCP_DEV_DEPLOYMENT_READY_PENDING_OWNER_APPROVAL`; owner duyệt D1–D9 (D4, D7 có điều kiện, D8 hoãn). Kết quả từng bước nằm ở mục 8.
- Phạm vi: chỉ môi trường synthetic (database `scholarlens_synth`). Database chính `scholarlens` không bị chạm tới; RAG schema ở đó vẫn là `0001`, vì thuộc cutover corpus thật (đang BLOCKED).
- Chưa có thao tác thay đổi nào trên GCP. Mọi kiểm tra trên GCP trong tài liệu này đều chỉ đọc.

## 1. Hiện trạng GCP (chỉ đọc, đã xác minh 07/12)

| Hạng mục | Giá trị |
|---|---|
| Project / tài khoản | `scholarlens-dev` (799956999127), billing bật, region asia-southeast1 |
| Traffic | 100% `scholarlens-web-pf-1b62122` + `scholarlens-api-pf-1b62122`. API chỉ có health (`SARAG_DEMO_ENABLED=false`, không có Cloud SQL). Web dùng DB chính, `CHAT_PROVIDER=gemini`, không mount key |
| Invoker | Cả hai service chỉ có `sl-web-run`; không có `allUsers` |
| Cloud SQL `sl-dev-pg` | PG 17.12, db-f1-micro, `max_connections` 25. Backup tự động hằng ngày (7 bản, bản gần nhất 06/12 19:00 UTC SUCCESSFUL), PITR tắt |
| Ledger RAG, cả hai DB | Chỉ `0001_rag_foundation.sql`, sha `13423251…`, khớp file trong repo. Web: 4 migration, khớp |
| `scholarlens_synth` | Index `dev-synthetic-phase7` (5 member), 1 run `SUCCEEDED`, 0 `RUNNING`, 0 reservation mở |
| Role | `sl_app`, `sl_migrator`, `sl_rag`, `sl_synth_app`, `sl_synth_rag`, `sl_synth_reader`. Chưa có replay và approver |
| RAW trong GCS | Manifest `raw/manifests/dev-synthetic-phase7.json` có sha `1985375b…`, khớp byte-for-byte với `fixtures/dev_synthetic/elt_manifest.json`; 7/7 tài liệu khớp sha. Chưa có object allowlist |
| Job đang chạy | Không có (`scholarlens-synth-elt`, `scholarlens-elt`) |
| Bằng chứng | `gcp_dev_deploy_evidence/ops01_gcp_readonly_check_56s55.txt` |

## 2. Bảng khoảng cách OPS-01 (Stage A3)

| # | Bước OPS-01 | Trên GCP hiện tại | Bằng chứng local (rehearsal) | Hành động khi triển khai |
|---|---|---|---|---|
| 1 | Migration `0002`–`0008` + bootstrap-roles | `0001` | Từ schema tương đương GCP: chèn lỗi ở `0005` thì ledger dừng ở `0004`, chạy lại thì tiếp `0005`–`0008`; chạy lại lần nữa là no-op | `Invoke-SynthDbSetup` |
| 2 | Role approver + `approve-seal` | Chưa có | ELT trước approval: `DENY_APPROVAL_MISSING`; credential ELT gọi approve: `InsufficientPrivilege`; key lạ: `DENY_SIGNATURE`; sai index: `DENY_APPROVAL_BINDING` | Job `scholarlens-synth-approve-seal` |
| 3 | Credential approver tách riêng | Chưa có secret | Approver và ELT không có membership chung | `make_ops01_secrets.py`, `Grant-Ops01Iam` |
| 4 | Stale `RUNNING` | 0 trên GCP | Run giả lập được đánh dấu `FAILED`; mở lại hoặc đổi tên bị từ chối (23514) | `Invoke-SynthDbCheck -MarkStale` (chỉ chạy khi không có execution nào) |
| 5 | Configured store | — | Mọi `raw_uri` nằm dưới store; `manifest_uri` = root/key | `ops01_db_check.py` (identity) |
| 6 | Index ID mới có version | Index phase7 sẽ thành `LEGACY` | `dev-synthetic-v2-e50dce2` SEALED, reader trả `ANSWER`; trỏ vào index cũ thì nhận `INDEX_PROVENANCE_MISSING` | ELT với `--allowlist` |
| 7 | Danh tính index đang phục vụ | — | `index_ref` = `dev-synthetic-v2-e50dce2@51b7f1db…` | Kiểm env revision + harness `ask` |
| 8 | Deploy Web/API theo cặp | — | Đúng cặp: 31/31. Lệch label thì chat 503 `PROVIDER_NOT_CONFIGURED`; API trỏ index cũ thì ask 503 dù `/health` 200 | `Deploy-Synth*` + `Switch-SynthPair` |
| 9 | Rollback / forward recovery | — | Export → import vào DB mới; reconcile các dòng web phát sinh sau backup; DB chính không đổi | `Restore-Default` + export DB synth |
| + | Role replay (C2) | Chưa có | `/api/v1/answer` dùng replay role | Secret `synth-api-replay-database-url` |
| + | Allowlist v2 do owner ký | Chưa có | Tool tạo payload từ chối manifest không phải synthetic | `synthetic_allowlist_payload.py` + `sign-allowlist` |

Rehearsal chạy trên container PG 17 + pgvector local, dùng code hai tree `9e3934a` (đang chạy trên GCP) và `e50dce2`: 55 bước, 53 ok ngay lần đầu. Hai bước `restore.*` ban đầu báo false do lỗi so sánh của chính script (list và tuple; token `\restrict` ngẫu nhiên của pg_dump 17). Đã sửa script và chạy lại: cả hai đều ok. Bằng chứng: `gcp_dev_deploy_evidence/ops01_local_*`.

**Phát hiện từ rehearsal ảnh hưởng thứ tự triển khai:**

- **R1:** API cũ (`9e3934a`) vẫn trả lời từ index `LEGACY` sau migration, tức fail-open. Cách xử lý là xoay mật khẩu reader (`synth-reader-password:2`): revision cũ dùng DSN `:1` sẽ bị từ chối xác thực. Đã kiểm local: DSN cũ bị từ chối, DSN mới trả lời, `pair_again` 31/31.
- **R2:** `/health` không đủ để kiểm. Smoke phải gồm cả `ask` (harness `PHASE7_ASK=1`, `PHASE8_RAG=1`).
- **R3:** Không bao giờ đưa traffic về các revision synthetic cũ (`*-p9-*`, `*-phase7-synth`). Đích rollback duy nhất là cặp `pf-1b62122`, vốn không dùng DB synth.

## 3. Gate (Stage C)

| Gate | Có bị kích hoạt trong lần triển khai này? | Vì sao fail closed | Blocker? |
|---|---|---|---|
| F3 / F4: outbound, LLM thật | Không. API dùng `SARAG_GENERATION_PROVIDER=test-double` (không gọi mạng); web dùng `CHAT_PROVIDER=rag` với label `test-double` | Gemini cần `GEMINI_FREE_TIER_VERIFIED=1` + key; OpenAI cần `OPENAI_ENABLED=true` + key (`adapters/llm.py`, `web/lib/chat/provider.mjs`). Không revision mới nào mount `gemini-api-key` / `openai-api-key`. Các SA runtime không có quyền deploy (project IAM: chỉ owner) | Không. Ghi chú: hai secret key (version 1 đang enabled) vẫn cấp accessor cho `sl-web-run`. Đề xuất D7 |
| F5 / remote embedding | Không. Pipeline `smoke-hashing` dùng embedder `hashing_test` local | ELT từ chối embedder remote nếu allowlist không có `remote_embedding` khớp (`DENY_REMOTE_EMBEDDING`); allowlist synthetic không có mục này. `GEMINI_API_KEY` không có trên job ELT | Không |
| INT-01 / corpus thật | Không. Chỉ dùng fixture synthetic đã track | Class `synthetic` chỉ nhận byte fixture (`DENY_PROVENANCE`); namespace `raw/` với class khác bị từ chối; API cần `SARAG_RAG_PUBLICATION_APPROVED_INDEX` (không đặt) cho index không phải synthetic | Không |
| Research evaluation | Không. Không có job hay endpoint đánh giá nào được deploy | — | Không |
| F6 / OPS-01 | Đây chính là nội dung triển khai | — | Đóng sau Stage G (chờ nghiệm thu độc lập) |
| SEC9C-22 | Chỉ mục "cloud" bị chạm tới, trong phạm vi synthetic | Phần corpus, OAuth thật, model thật vẫn BLOCKED. Web mới giới hạn `SARAG_ALLOWED_EMAILS` vào tài khoản test `example.invalid` và để service private | Không. Phê duyệt kế hoạch này của owner chính là phê duyệt mục "cloud" ở mức synthetic. Không coi đây là đóng SEC9C-22 |

Không trộn synthetic với real: index mới bind `corpus_class=synthetic` và manifest sha của fixture, DB synth tách khỏi DB chính. Không có đường fallback trả phí: không có provider nào được cấu hình, và lỗi provider trả về 502/503 chứ không chuyển sang provider khác.

**Giới hạn của phần kiểm gate:** không đọc IAM của các bucket `-raw`, `-gold`, `-silver`, `-evaluation` (thuộc workstream khác, cố ý không chạm). Project IAM không có role storage nào cho các SA, nhưng các grant ở cấp bucket thì chưa xác minh. Cấu hình OAuth brand không kiểm được qua CLI (API IAP bị tắt).

## 4. Chi phí và tài nguyên (Stage D)

Không có thay đổi cấu hình tài nguyên: không đổi tier SQL, không tạo instance hay service mới, không bật API mới. Image build bằng Docker local, nên không dùng Cloud Build.

| Hạng mục | Hiện tại | Sau triển khai | Ước tính delta/tháng |
|---|---|---|---|
| Cloud SQL db-f1-micro, 10 GB SSD | Đang chạy | Không đổi | 0 |
| Cloud Run web/api (scale về 0, max 2 / 1) | — | Cùng giới hạn | ~0 (dev, ít request) |
| Cloud Run jobs (migrate, roles, approve, ELT, check, functional) | — | Thêm 1 job (approve-seal), mỗi lần chạy vài phút | ~0 (free tier 180k vCPU-s, 360k GiB-s mỗi tháng) |
| Artifact Registry | ~0,93 GB | ≤ ~1,26 GB (thêm API ~141 MB, web ~188 MB) | ~+0,03 USD (0,10 USD/GB-tháng trên 0,5 GB free) |
| Secret Manager | 20 version enabled | +6 (4 secret mới, 2 version reader) | ≤ ~+0,36 USD (~0,06 USD/version-tháng trên 6 version free) |
| Backup on-demand + export SQL (~10 MB) | — | 1 backup + 1 object | Không đáng kể. Giá backup storage của Cloud SQL chưa xác minh trong nguồn |
| Egress / LLM / embedding | 0 | 0 | 0 |

- Nguồn giá: Google Cloud pricing cho Secret Manager, Artifact Registry và Cloud Run, tra qua developer-knowledge.
- Chi phí thực tế (actual) không đọc được qua CLI (không có billing export). Owner xem trong Billing console.
- Budget 800.000 VND/tháng chỉ là cảnh báo, không phải hard cap.

## 5. Kế hoạch triển khai (Stage F, chỉ chạy sau khi owner duyệt)

Thực hiện trong PowerShell: `. .\scripts\gcp\scholarlens-synthetic.ps1`. Mỗi bước có điểm dừng; một bước thất bại thì không chạy bước sau.

| Bước | Lệnh | Kỳ vọng / điểm dừng |
|---|---|---|
| F0 | Preflight: tài khoản và project, `Get-ActiveEltExecutions` rỗng, ghi lại traffic và revision hiện tại | Sai project hoặc thiếu quyền thì dừng |
| F1 | `Backup-SynthDb -Label pre-ops01` | Backup SUCCESSFUL. Export `backups/sql/scholarlens_synth-pre-ops01.sql` có size và md5; grant tạm cho SA instance đã gỡ. Tải export về, import thử local |
| F2 | Build từ `git archive e50dce2`: API (`docker build`), web (`--build-arg SARAG_CONTENT_PROFILE=dev-synthetic`), push lên AR, ghi digest | Hai digest được ghi lại; label revision = `e50dce2` |
| F3 | Owner: `sarag-job keygen` (offline, key chỉ dùng cho synthetic), đặt `SL_ELT_TRUSTED_KEYS` trong `config.local.ps1` (chỉ public key) | Private key nằm ngoài repo |
| F4 | `python scripts/gcp/make_ops01_secrets.py --dry-run`, sau đó chạy thật | Tạo 4 secret, thêm version 2 cho 2 secret reader; không in giá trị |
| F5 | `Grant-Ops01Iam`; `Set-SynthJobs -WebImage … -ApiImage …` | Các job dùng image `e50dce2`; có job approve-seal; env được set (không merge) |
| F6 | `Invoke-SynthDbSetup` | Web migrate no-op; RAG `0002`–`0008`; bootstrap đủ 5 role, mật khẩu reader xoay sang v2 |
| F7 | `Invoke-SynthDbCheck -MarkStale` | Ledger `0001`–`0008`; phase7 `LEGACY`; `marked_failed` rỗng |
| F8 | `synthetic_allowlist_payload.py` (manifest tải từ bucket) → owner `sign-allowlist` → `Publish-SynthAllowlist -Signed …` | Script đối chiếu sha manifest trước khi upload; upload `--no-clobber` |
| F9 | `Invoke-SynthApprove`, rồi `Invoke-SynthElt` | Approval do `sl_synth_approver` ghi; index `SEALED` |
| F10 | `Invoke-SynthDbCheck` | `identity.ok = true` (SEALED, synthetic, content digest, 1 run SUCCEEDED, store đúng) |
| F11 | `Deploy-SynthApi` / `Deploy-SynthWeb -Suffix ops01-e50dce2 -Commit e50dce2…` (`--no-traffic`) | Revision Ready; env đúng (index, pipeline, label, commit, reader `:2`, replay) |
| F12 | `Switch-SynthPair -Suffix ops01-e50dce2`; `Invoke-SynthFunctional -Rag` | Harness pass toàn bộ, gồm `ask`/chat có `index_ref` mới. Nếu fail: `Restore-Default` ngay |
| F13 | Thu thập bằng chứng (env của revision, traffic, DB check) | Sang Stage G |

**Rollback:**

- Chính: `Restore-Default`, chuyển cả hai service về cặp `pf-1b62122` trong vài giây, không mất dữ liệu (cặp này không dùng DB synth).
- DB synth: forward-only, vì migration không đảo ngược được. Nếu cần phục hồi, import export F1 vào một DB mới và reconcile các dòng web phát sinh sau backup (đã rehearsal).
- Restore từ backup instance chỉ dùng cho thảm họa, vì nó ghi đè cả DB chính.

## 6. Quyết định cần owner

| # | Quyết định | Đề xuất |
|---|---|---|
| D1 | Cho phép thực hiện F0–F13 trên GCP | Đồng ý |
| D2 | Cặp phục vụ sau F12 | Cặp synthetic `e50dce2` ở 100%, service vẫn private. Phương án khác: giữ cặp `pf-1b62122` và để cặp mới ở 0% có tag |
| D3 | Giữ key ký | Ed25519 riêng cho synthetic, sinh offline trên máy owner, lưu ngoài repo; không dùng để ký class `research` |
| D4 | SA chạy approve-seal | `sl-migrator` (không tạo tài nguyên mới; nằm ngoài ranh giới tin cậy của ELT; job chỉ nhận DSN của approver). Phương án khác: SA riêng `sl-approver` |
| D5 | Backup | Backup on-demand + export DB synth vào `backups/sql/`, có grant objectAdmin tạm thời và có điều kiện cho SA instance |
| D6 | Xoay mật khẩu reader (R1) | Bắt buộc |
| D7 | Tạm disable version của `gemini-api-key` / `openai-api-key` (đảo ngược được) | Tuỳ chọn, giúp F4 fail closed ở tầng secret |
| D8 | Xoá các revision synthetic cũ và backup on-demand sau khi nghiệm thu | Làm sau Stage G |
| D9 | Commit script/docs | Chưa commit; làm khi owner yêu cầu |

## 7. Thay đổi local (chưa commit)

- `scripts/gcp/scholarlens-synthetic.ps1`: theo contract `e50dce2`, gồm:
  - set env thay vì merge; commit đúng;
  - role replay và approver, job approve-seal;
  - ELT có `--allowlist` và index mới;
  - API dùng replay và reader `:2`;
  - backup; DB check / mark-stale; kiểm execution đang chạy;
  - rollback về `pf-1b62122`.
- Mới: `scripts/gcp/ops01_db_check.py`, `make_ops01_secrets.py`, `synthetic_allowlist_payload.py`.
- `config.example.ps1`: thêm `SL_APPROVER_TRUSTED_KEYS` (tuỳ chọn).
- Kiểm tra đã chạy: ruff check/format pass; LF; `check_repo_hygiene.py` 0 vấn đề; `test_release_gate.py` 21 passed; `phase7.test.mjs` 7/7; parse và dot-source script PS OK; `ops01_db_check.py` chạy đúng trên DB rehearsal và trên GCP (chỉ đọc).
- Không sửa application source đã freeze.

**Residual ngoài phạm vi:** các role `sl_synth_*` vẫn CONNECT được vào DB chính, vì quyền PUBLIC connect chưa bị thu hồi ở đó. Việc này thuộc DB chính, nên để cho cutover corpus.

## 8. Kết quả triển khai (Stage F–G, 07/12/2026)

Bằng chứng GCP thực tế: `gcp_dev_deploy_evidence/ops01_gcp_*`. Bằng chứng rehearsal local (Stage B): `ops01_local_*`. Hai nhóm này tách riêng.

| Bước | Kết quả (UTC) | Bằng chứng |
|---|---|---|
| F0 | Preflight đạt (project `scholarlens-dev` / 799956999127 / asia-southeast1; traffic `pf-1b62122`; không có execution đang chạy). D4: không có IAM ở cấp SA hay job (chỉ owner impersonate được SA hoặc chạy job); project IAM chỉ có `cloudsql.client` cho các SA. D7: không revision hay job nào tham chiếu key LLM; ngoài ScholarLens không ai dùng. Lần chạy lại sau sự cố RAM: checkpoint khớp, allowlist còn 47,6 giờ hiệu lực | — |
| F1 | Backup on-demand `1796655219727` SUCCESSFUL (14:53Z, ~5,1 MB). Export `backups/sql/scholarlens_synth-pre-ops01-20261207.sql` (115.775 B, md5 `r/t8GNzypIvrPbm6cAiM5A==`, gen `1796655616724172`); import thử local: số bản ghi khớp GCP. **Khác kế hoạch:** grant có điều kiện prefix bị Cloud SQL từ chối (412, hai lần, lần sau đã đợi 90 s), nên dùng `objectCreator` không điều kiện trong vài phút, đã gỡ và kiểm lại | `ops01_gcp_f1_backup_export.log` |
| F2 | Image từ `git archive e50dce2` (archive giống hệt nguồn): API `sha256:a3230864…` (141 MB); web synthetic `sha256:265e2893…` (R3 metadata 0 problem). **Gián đoạn:** lần đầu, Claude Code dừng tiến trình build vì máy local thiếu RAM. Đây là giới hạn tài nguyên local, không phải lỗi build ứng dụng. Lần chạy lại chỉ build web (API dùng lại image đã xác minh identity), chạy foreground, 18 s | `ops01_gcp_f2_*` |
| F3 | Key Ed25519 `synthetic-ops01-2026` sinh offline, lưu ở `%USERPROFILE%\.scholarlens-keys\` (ACL chỉ user admin, không kế thừa); chỉ public key vào `config.local.ps1` | — |
| F4 | 4 secret mới; `synth-reader-password` và `synth-api-database-url` có v2; không in giá trị | `ops01_gcp_f4_secrets.log` |
| F5 | IAM tối thiểu: approver secret chỉ cho `sl-migrator`; `sl-migrator` có objectViewer, điều kiện prefix `raw/manifests/`. Job synth dùng image `e50dce2`; tạo job `approve-seal` | — |
| D7 | `gemini-api-key` v1 và `openai-api-key` v1 bị **disabled** (không destroy) | — |
| F6 | Web migrate no-op; RAG `0002`–`0008`; bootstrap 5 role (thêm replay, approver), mật khẩu reader xoay lúc 15:36:11Z | `ops01_gcp_f6_*` |
| F7 | DB synth `0001`–`0008`, phase7 `LEGACY`, 0 run treo; DB chính vẫn `0001` | `ops01_gcp_f7_dbcheck_markstale.json` |
| F8 | Allowlist `ops01-synthetic-v2-e50dce2` (5 tài liệu ADMITTED, hạn đến 09/12 15:06Z), upload ghi một lần (gen `1796657923361256`) | — |
| F9 | Approval do `sl_synth_approver` ghi (binding `26c7980a…`); ELT `SUCCEEDED`, index SEALED (5 indexed, 2 excluded) | `ops01_gcp_f9_approve_elt.log` |
| F10 | `identity.ok = true`: SEALED, synthetic, có content digest, member `64dd797e…`, 1 run SUCCEEDED của chính index, URI trong store. `index_ref` suy ra: `dev-synthetic-v2-e50dce2@218d8507…` | `ops01_gcp_f10_identity.json` |
| F11 | Revision `ops01-e50dce2` (API, web) Ready, 0 % traffic; env đúng kế hoạch; preload của API không có warning | — |
| F12 | API chuyển traffic trước. Harness trên tag web: lần 1 bị 401 ở lớp IAM (audience là tag URL), lần 2 dùng audience URL chính: **31/31**. Chuyển traffic web, harness qua URL chính: **31/31** | `ops01_gcp_f12_*` |
| D6 | v1 bị từ chối (`password authentication failed`); v2 đăng nhập được, ghi bị chặn (`InsufficientPrivilege`); session reader duy nhất mở lúc 15:42:22Z (sau rotation); revision cũ ghim `:1`. Cặp `pf-1b62122`: web `/api/health` 200 và `/` 200 trước cutover; API pf chỉ có health, không có secret hay DB | `ops01_gcp_d6_reader_rotation.json`, `ops01_gcp_pf_web_probe.txt` |
| F13 | DB cuối: synth `0008`, 0 run treo, 0 reservation mở; session đang mở: reader 1, replay 1, migrator 1 | `ops01_gcp_g_final_dbcheck.json` |

**Lỗi phát hiện khi triển khai (không sửa source):**
- Image web `e50dce2` chỉ copy `gcp-id-token.mjs` cho script operator, trong khi file này import `egress.mjs` (từ `bc57e84`). Hệ quả: harness và `gcp-llm-smoke.mjs` không khởi động được trong image (`ERR_MODULE_NOT_FOUND`). Web server không bị ảnh hưởng.
- Cách xử lý tạm: `scripts/gcp/functional_shim.js`. Shim chèn đúng byte của `egress.mjs`/`body.mjs` từ commit đang deploy vào cây `/tmp` của container job, rồi in sha của cả 4 file.
- Sửa gốc: thêm hai file vào dòng `COPY` thứ 67 của `web/Dockerfile`. Việc này cần owner duyệt riêng, vì đụng vào source đã freeze.

**Chi phí thực tế ghi nhận được** (không đọc được hóa đơn qua CLI):

| Hạng mục | Số liệu |
|---|---|
| Build | Docker local, không dùng Cloud Build |
| AR | 927 MB → 1.019,5 MB |
| Backup on-demand | ~5,1 MB |
| Export | 115 KB |
| Job | 17 execution, mỗi lần 10–20 s |
| Secret | +6 version enabled, −2 (key LLM disabled) |
| LLM / embedding | 0 lần gọi trả phí; generation là `TEST_DOUBLE` |

**D8 (hoãn):** danh sách có thể dọn sau nghiệm thu nằm trong handoff mục 7. Chưa xóa gì.

## 9. Đóng blocker của nghiệm thu độc lập (B1, B2; 07–08/12/2026)

Nguồn: `SCHOLARLENS_GCP_DEV_OPS01_INDEPENDENT_ACCEPTANCE.md` (Codex) nêu hai blocker. Owner phê duyệt phương án B1 (mục 1–6, có điều kiện bổ sung); B2 không cần thay đổi cloud. Application source `e50dce2` và hai image không đổi, không rebuild.

### 9.1. B2: import đúng artifact export (self-test: đạt)

- Object: `gs://…-artifacts/backups/sql/scholarlens_synth-pre-ops01-20261207.sql`, generation `1796655616724172`, 115.775 B, md5 `r/t8GNzypIvrPbm6cAiM5A==` (khớp metadata GCS), SHA-256 `a1f1d0db17f10bb479f53881c2c3215c1b70103e32f9d31389b59d93caf14db6`. Chỉ đọc object, không sửa hay ghi đè.
- Import vào container local tạm `pgvector/pgvector:pg17` (không phải DB GCP), `psql -v ON_ERROR_STOP=1`: exit 0, 0 lỗi. Role mà dump tham chiếu được tạo `NOLOGIN` trước, theo đúng tên trong file.
- Đối chiếu: 22/22 bảng có số dòng `COPY` bằng số dòng sau import; schema 22 bảng, 6 index, 1 trigger, 63 constraint; trạng thái (migration, index, run) khớp pre-check GCP `ops01_gcp_f6_pre_dbcheck.json`. Container đã xóa, file dump local đã xóa.
- Lần 1 thất bại (giữ làm bằng chứng): `role "sl_migrator" does not exist` do `ALTER DEFAULT PRIVILEGES FOR ROLE`, và phép đếm constraint bỏ sót constraint inline. Đã sửa script, chạy lại sạch.
- Script: `gcp_dev_deploy_evidence/ops01_b2_export_restore.py`. Evidence: `ops01_gcp_b2_export_restore.json`, `ops01_gcp_b2_export_restore_attempt1_role_missing.json`.

### 9.2. B1: định danh riêng cho workload synthetic

| Bước | Kết quả (UTC) | Evidence |
|---|---|---|
| Inventory trước | IAM project, bucket, secret, SA, job, revision | `ops01_gcp_b1_inventory_before.json` |
| Đường dẫn storage | `parsed/` và `curated/` dùng chung với ELT của DB chính (key theo nội dung), giao nhau rỗng. Lấy danh sách chính xác từ `scholarlens_synth`: 7 thư mục `parsed/<source_sha256>/`, 5 chunk set, `raw/dev-synthetic-phase7/`, manifest, allowlist. ELT không cần list (chỉ get/exists/download và `write_once` với `if_generation_match=0`) | `ops01_gcp_b1_storage_paths.json` |
| SA (17:44Z) | `sl-synth-web-run`, `sl-synth-elt-job`: không có key, không có IAM policy ở cấp SA, không có quyền impersonate. SA legacy không đổi | `ops01_gcp_b1_apply_iam.log` |
| Grant | Cả hai: `roles/cloudsql.client` (project). Web: secretAccessor trên `synth-web-database-url`, `synth-nextauth-secret`, `synth-api-assertion-key`, `google-client-secret`; `run.invoker` trên `scholarlens-web`, `scholarlens-api`. ELT: secretAccessor trên `synth-rag-database-url`; bucket artifacts: `objectViewer` và `objectCreator` có điều kiện theo đúng đường dẫn synthetic (4 binding, vì IAM giới hạn 12 toán tử logic mỗi điều kiện) | như trên |
| Revision web (17:48Z) | `scholarlens-web-ops01iso-e50dce2`, cùng digest `265e2893…`; diff runtime so với `ops01-e50dce2` chỉ có `serviceAccountName`. Tag `t-ops01iso-e50dce2`, 0 % | `ops01_gcp_b1_deploy.log`, `ops01_gcp_b1_config_diff.txt` |
| Job (17:49Z) | Không có execution đang chạy trước khi sửa. `synth-elt` → `sl-synth-elt-job`, `synth-functional` → `sl-synth-web-run`; bốn job synth còn lại diff rỗng | như trên |
| Quyền hiệu lực | Policy Troubleshooter: 252/252 khớp (secret, impersonation, job, service, project, bucket khác, bucket-level). Object-level: troubleshooter không đánh giá được điều kiện `resource.name` của storage, nên đánh giá trực tiếp policy live trên 35 object và 11 tên giả mạo: 278/278 khớp; đối chứng với `sl-elt-job` (grant không điều kiện) bị bắt 93 vi phạm | `ops01_gcp_b1_permcheck_pre_troubleshooter.json`, `ops01_gcp_b1_storage_conditions_pre.json`, `…_control_legacy_elt.json` |
| Runtime (web SA) | `testIamPermissions` từ trong job: `versions.access` đúng 4/24 secret; 0 quyền trên 7 SA, 12 job, 5 bucket và 36 object | `ops01_gcp_b1_runtime_permissions_web.json`, `…_web_objects.json` |
| ELT probe (17:54Z) | `sl-synth-elt-job`, index id sai: `DENY_APPROVAL_BINDING`, exit 2, sau khi đọc manifest + allowlist và connect DB synth (audit Cloud SQL `connect` OK). Không index, member, chunk, run hay object mới; index active không đổi | `ops01_gcp_b1_elt_probe.json` |
| ACL DB chính | 5 role `sl_synth_*`: CONNECT/TEMP (PUBLIC, = L1), không CREATE, 0 bảng có quyền DML, 0 object sở hữu, 0 hàm SECURITY DEFINER, không membership. RAG chính vẫn `0001` | `ops01_gcp_b1_main_acl.json` |
| Ngân sách (ngoại lệ kiểm thử, owner duyệt) | Sổ ngày 07/12: 48.310/60.000, không đủ cho hai lượt harness. Owner duyệt tạm nâng giới hạn cho đợt kiểm thử synthetic. Revision `scholarlens-web-ops01isotest-e50dce2` (19:19Z) giống hệt `ops01iso`, chỉ khác `CHAT_DAILY_TOKEN_BUDGET` 60000 → 120000 (`Deploy-SynthWeb -DailyTokenBudget`). Không sửa sổ token, không đổi giới hạn khác | `ops01_gcp_b1_budget_test_deploy.log`, `…_budget_test_config_diff.txt` |
| Harness trước cutover (19:19Z) | Execution `…-x2g89` (SA `sl-synth-web-run`), tag `t-ops01isotest-e50dce2`: **31/31**. Log request: toàn bộ request web vào `ops01isotest`, API vào `ops01-e50dce2` | `ops01_gcp_b1_harness_pre_cutover.log` |
| Cutover (19:21Z) | Web 100 % → `ops01isotest`; gỡ tag `t-ops01-e50dce2` (URL tag trả 404). Không còn tag nào trỏ tới revision web chạy bằng SA legacy; các revision synthetic cũ đều không có tag | `ops01_gcp_b1_cutover.log` |
| Harness sau cutover (19:22Z) | Execution `…-fgtvw`, URL chính: **31/31**; 39 request web đều vào `ops01isotest` | `ops01_gcp_b1_harness_post_cutover.log` |
| Kiểm sau cutover | Ẩn danh: 403 ở web, API và hai tag. Invoker: `sl-web-run`, `sl-synth-web-run`. Digest web `265e2893…`, API `a3230864…`. DB synth `0001`–`0008`, `identity.ok`, index SEALED, binding `26c7980a…`, member `64dd797e…`, 0 run treo; DB chính RAG `0001`. Cặp `pf-1b62122` Ready, image còn trong registry. Runtime web: đúng 4 secret, 0 quyền khác | `ops01_gcp_b1_post_checks.txt`, `…_dbcheck_post.json`, `…_runtime_permissions_web_post.json` |
| Khôi phục ngân sách (19:28Z) | Web 100 % → `scholarlens-web-ops01iso-e50dce2` (60000, revision đã duyệt cho B1); gỡ tag `t-ops01isotest-e50dce2` (404). Probe qua job: `/api/health` 200, `/` 200, đúng revision `ops01iso`. Sổ ngày 07/12 sau hai lượt: 92.344 (không chỉnh), nên chat trả `BUDGET_EXHAUSTED` tới 00:00Z 08/12, đúng hành vi | `ops01_gcp_b1_budget_restore_probe.txt`, `…_budget_ledger.txt` |
| Inventory sau | Chỉ thay đổi đúng phạm vi duyệt (2 SA, grant, 2 revision, 2 job, invoker); SA legacy, IAM của job, version secret không đổi | `ops01_gcp_b1_inventory_after.json` |
| Quyền hiệu lực sau (19:42Z) | `ops01_permission_check.ps1` bản tích hợp: Policy Troubleshooter 256/256 (thêm `storage.buckets.setIamPolicy`, `objects.delete`, `objects.list` cấp bucket cho cả hai SA), policy evaluator object-level 278/278; tổng 534, `failed=0`. CAN_ACCESS đúng 11 dòng như trước cutover | `ops01_gcp_b1_permcheck_post.json` |

**Kết quả nghiệm thu và freeze (07/12):** Codex nghiệm thu tập trung trên `09ba982` cho kết luận `GCP_DEV_ACCEPTED_WITH_LIMITATIONS`: B1, B2, F6/OPS-01 CLOSED trong phạm vi synthetic (báo cáo nghiệm thu mục 10). GCP dev đóng băng ở `GCP_DEV_FROZEN_ACCEPTED_WITH_LIMITATIONS`; baseline, giới hạn và D8 ở `SCHOLARLENS_GCP_DEV_FREEZE.md`.

**Không làm (theo phê duyệt):** không thu hồi quyền synthetic secret của SA legacy; không sửa `sl-web-run`, `sl-elt-job`, `sl-api-run`, `sl-migrator`; không đổi API; không D8; không xóa revision.
