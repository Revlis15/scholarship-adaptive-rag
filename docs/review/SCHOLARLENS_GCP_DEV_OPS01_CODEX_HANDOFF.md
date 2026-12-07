# ScholarLens: bàn giao nghiệm thu độc lập GCP dev (OPS-01, synthetic)

- Ngày: 07/12/2026. **Cập nhật cùng ngày (19:30Z): focused re-review B1/B2, xem mục 0.** Các mục 1–8 bên dưới là bàn giao vòng đầu, giữ nguyên làm lịch sử; chỗ nào khác mục 0 thì mục 0 đúng.
- **Kết quả (07/12):** Codex nghiệm thu tập trung trên `09ba982`: `GCP_DEV_ACCEPTED_WITH_LIMITATIONS` (báo cáo nghiệm thu mục 10). GCP dev đóng băng: **`GCP_DEV_FROZEN_ACCEPTED_WITH_LIMITATIONS`** (`SCHOLARLENS_GCP_DEV_FREEZE.md`). Handoff này khép lại.
- Trạng thái lúc bàn giao: `GCP_DEV_BLOCKERS_FIXED_PENDING_FOCUSED_ACCEPTANCE` (trước đó `GCP_DEV_DEPLOYED_PENDING_INDEPENDENT_ACCEPTANCE`; vòng nghiệm thu độc lập đầu: `SCHOLARLENS_GCP_DEV_OPS01_INDEPENDENT_ACCEPTANCE.md`, hai blocker B1, B2).
- Phạm vi nghiệm thu: lần triển khai synthetic này trên GCP dev, chỉ một lượt. **Không** review lại Phase 9C (đã đóng: `PHASE9C_LOCAL_ACCEPTED_WITH_LIMITATIONS`, Codex vòng 6).
- Đây không phải phê duyệt real corpus hay production. F3, F4, F5, INT-01, SEC9C-22 vẫn mở. F6/OPS-01 chờ bạn nghiệm thu.

## 0. Focused re-review B1/B2 (07/12/2026)

**Phạm vi đề nghị:** chỉ B1, B2 và regression trực tiếp liên quan (cutover web, harness, rollback). Không review lại Phase 9C hay các mục OPS-01 đã đạt ở vòng đầu. Chi tiết từng bước: kế hoạch triển khai mục 9. Commit: commit "ops(gcp): OPS-01 B1/B2 closure…" ngay sau `e3e33f1` (chỉ `scripts/gcp/`, docs, evidence; `git diff e50dce2 <commit> -- src web/app web/lib web/Dockerfile Dockerfile` phải rỗng).

### 0.1. B2: import đúng artifact

| Mục | Giá trị | Evidence |
|---|---|---|
| Object | `backups/sql/scholarlens_synth-pre-ops01-20261207.sql`, generation `1796655616724172`, 115.775 B, md5 `r/t8GNzypIvrPbm6cAiM5A==` (khớp GCS), SHA-256 `a1f1d0db…af14db6` | `ops01_gcp_b2_export_restore.json` |
| Import | Container local tạm `pgvector/pgvector:pg17`, `psql -X -q -v ON_ERROR_STOP=1`: exit 0, 0 lỗi; không đụng DB GCP | như trên |
| Đối chiếu | 22/22 bảng: số dòng `COPY` trong file = số dòng sau import; schema 22 bảng, 6 index, 1 trigger, 63 constraint; migration, index, run khớp `ops01_gcp_f6_pre_dbcheck.json` | như trên |
| Lần 1 (thất bại, giữ lại) | `role "sl_migrator" does not exist` (`ALTER DEFAULT PRIVILEGES FOR ROLE`), đếm constraint thiếu inline. Sửa script, chạy lại sạch | `ops01_gcp_b2_export_restore_attempt1_role_missing.json` |
| Tái lập | `python docs/review/gcp_dev_deploy_evidence/ops01_b2_export_restore.py` (cần Docker, quyền đọc object; tự xóa container và file tạm) | — |

### 0.2. B1: định danh riêng cho workload synthetic

| Workload | Trước | Sau |
|---|---|---|
| Web synthetic phục vụ | `scholarlens-web-ops01-e50dce2` / `sl-web-run` | `scholarlens-web-ops01iso-e50dce2` / **`sl-synth-web-run`** (cùng digest `265e2893…`; diff runtime chỉ SA) |
| Job `scholarlens-synth-functional` | `sl-web-run` | **`sl-synth-web-run`** |
| Job `scholarlens-synth-elt` | `sl-elt-job` | **`sl-synth-elt-job`** |
| API | `scholarlens-api-ops01-e50dce2` / `sl-api-run` | không đổi (`sl-api-run` không có quyền DSN chính) |
| Rollback | `pf-1b62122` / `sl-web-run` | không đổi, Ready; `sl-web-run` vẫn đọc được `web-database-url` (cần cho rollback) |

Bằng chứng tách theo **nguồn**, mỗi nguồn có giới hạn riêng:

| Nguồn | Phạm vi | Kết quả | Giới hạn | Evidence |
|---|---|---|---|---|
| (1) Policy Troubleshooter (`gcloud policy-intelligence troubleshoot-policy iam`) | Secret (mọi secret × 2 SA mới, `versions.access`/`add`/`setIamPolicy`), impersonation (6 quyền × mọi SA), 12 job (`run`, `runWithOverrides`, `update`), 2 service (`invoke`, `update`), project (`setIamPolicy`, Cloud SQL user/export/import/connect), 4 bucket khác, bucket artifacts ở cấp bucket | Trước cutover 252/252; sau cutover (19:42Z) 256/256 (thêm 3 quyền cấp bucket × 2 SA). CAN_ACCESS đúng 11 dòng: 5 secret được duyệt, 2 dòng đối chứng legacy, 2 invoke, 2 `cloudsql.instances.connect` | Không xử lý object GCS: v1 từ chối tên object (`accessTuple.fullResourceName`), v3 alpha đánh giá điều kiện `resource.name` của storage là false kể cả binding đang chạy được. 32 dòng object của lần chạy đầu là ERROR công cụ, giữ nguyên trong file | `ops01_gcp_b1_permcheck_pre_troubleshooter.json`, `ops01_gcp_b1_permcheck_post.json` |
| (2) Policy evaluator (`scripts/gcp/ops01_storage_condition_check.py`) | Object-level trên bucket artifacts: policy **live** × mọi object (35) × 11 tên giả mạo/trùng tiền tố, `get`/`create`/`delete` + `list` cấp bucket, cho 2 SA mới. Phạm vi kỳ vọng lấy từ `scholarlens_synth`, không lấy từ grant | Trước 278/278; sau 278/278. ELT: đọc đúng 21 object synth, tạo đúng 12 đường dẫn synth; 0 quyền trên 14 object của DB chính/backup; 0 list, 0 delete. Web: 0 | Đánh giá tĩnh, chỉ nhận CEL `==`/`startsWith`/`||` (dạng khác → fail). Đối chứng âm: `sl-elt-job` (grant không điều kiện) bị bắt 93 vi phạm | `ops01_gcp_b1_storage_conditions_pre.json`, `…_control_legacy_elt.json`, phần `storage_objects` của `ops01_gcp_b1_permcheck_post.json` |
| (3) Runtime `testIamPermissions` từ trong job (`scripts/gcp/ops01_runtime_permissions.ps1`) | Danh tính thật của `sl-synth-web-run`: 24 secret, 7 SA, 12 job, 5 bucket, 36 object (`get`/`update`/`delete`) | Trước và sau cutover: `versions.access` đúng 4 secret (`synth-web-database-url`, `synth-nextauth-secret`, `synth-api-assertion-key`, `google-client-secret`); 0 quyền khác | Chỉ web SA (job ELT có command cố định `sarag-job`, không đổi command ngoài phạm vi duyệt). `storage.objects.create` không hỏi được ở cấp object (API trả 400) | `ops01_gcp_b1_runtime_permissions_web.json`, `…_web_objects.json`, `…_web_post.json` |
| (4) Runtime ELT probe | `sl-synth-elt-job`, index id sai | `DENY_APPROVAL_BINDING`, exit 2, sau khi đọc manifest + allowlist (tức đọc được dưới điều kiện object) và connect DB synth (audit `cloudsql.instances.connect` principal `sl-synth-elt-job`). Không index, member, chunk, run, object mới; index active không đổi | Không chạy ELT thật (không ghi) | `ops01_gcp_b1_elt_probe.json` |
| (5) SQL catalog DB chính | 5 role `sl_synth_*` | CONNECT/TEMP (PUBLIC, = L1 cũ), không CREATE, 0 bảng có DML, 0 object sở hữu, 0 SECURITY DEFINER thực thi được, không membership; RAG chính `0001` | Catalog, không thử đăng nhập | `ops01_gcp_b1_main_acl.json` |

Inventory trước/sau (`ops01_gcp_b1_inventory_before.json`, `…_after.json`, script `scripts/gcp/ops01_iam_inventory.ps1`): thay đổi đúng phạm vi duyệt. SA legacy không đổi; IAM ở cấp job không đổi; version secret không đổi; hai SA mới không có key, không có policy ở cấp SA.

### 0.3. Cutover và regression

| Bước (UTC 07/12) | Kết quả | Evidence |
|---|---|---|
| Ngoại lệ ngân sách (owner duyệt) | Revision `ops01isotest-e50dce2` = `ops01iso` + `CHAT_DAILY_TOKEN_BUDGET` 120000 (diff chỉ một biến) | `ops01_gcp_b1_budget_test_config_diff.txt` |
| Harness trước cutover 19:19Z | Tag `t-ops01isotest-e50dce2`, job SA `sl-synth-web-run`: **31/31** | `ops01_gcp_b1_harness_pre_cutover.log` |
| Cutover 19:21Z | Web 100 % → `ops01isotest`; gỡ tag `t-ops01-e50dce2` (404) | `ops01_gcp_b1_cutover.log` |
| Harness sau cutover 19:22Z | URL chính: **31/31** | `ops01_gcp_b1_harness_post_cutover.log` |
| Kiểm sau cutover | Ẩn danh 403 (web, API, tag); digest web `265e2893…`, API `a3230864…`; DB synth `0008`, `identity.ok`, binding `26c7980a…`, member `64dd797e…`; DB chính `0001`; `pf-1b62122` Ready, image còn | `ops01_gcp_b1_post_checks.txt`, `…_dbcheck_post.json` |
| Khôi phục ngân sách 19:28Z | Web 100 % → `ops01iso` (60000); gỡ tag `t-ops01isotest-e50dce2` (404); probe `/api/health` 200, `/` 200 trên `ops01iso` | `ops01_gcp_b1_budget_restore_probe.txt` |

**Trạng thái cuối:** web `scholarlens-web-ops01iso-e50dce2` 100 % (tag `t-ops01iso-e50dce2`, SA `sl-synth-web-run`, 60000); API `scholarlens-api-ops01-e50dce2` 100 % (tag `t-ops01-e50dce2` trên **API**, SA `sl-api-run`, giữ vì không phải B1). Không tag nào của web trỏ tới revision chạy SA legacy. `ops01-e50dce2` (web) và `ops01isotest` ở 0 %, không tag, không xóa (D8).

**Recovery:** chỉ `Restore-Default` (cặp `pf-1b62122`). Không dùng `scholarlens-web-ops01-e50dce2` hay revision synthetic nào chạy `sl-web-run` làm rollback; không đưa job synthetic về SA legacy.

### 0.4. Hạn chế và điểm cần bạn lưu ý

1. Revision phục vụ cuối `ops01iso` chưa tự chạy harness 31 check: hai lượt 31/31 chạy trên `ops01isotest`, giống hệt `ops01iso` trừ `CHAT_DAILY_TOKEN_BUDGET`. `ops01iso` đã qua probe health/home và kiểm quyền runtime (cùng SA). Sổ ngày 07/12 đang 92.344 > 60.000, nên chat trên `ops01iso` trả `BUDGET_EXHAUSTED` tới 00:00Z 08/12 (đúng hành vi; không sửa sổ). Có thể chạy lại `Invoke-SynthFunctional -Rag` sau mốc này nếu cần bằng chứng trực tiếp.
2. `index_ref` vẫn **suy ra** (như vòng đầu): API không đổi revision, `identity.ok`, digest khớp, harness trả ANSWER/ABSTAIN đúng; chưa đọc trực tiếp từ response.
3. Quyền object-level của ELT dựa trên evaluator (2) và probe (4), không có runtime `testIamPermissions` cho ELT SA.
4. Không thu hồi quyền synthetic secret của `sl-web-run`, `sl-elt-job` (theo phê duyệt); hai SA này không còn chạy workload synthetic nào đang dùng. `sl-web-run` vẫn có `run.invoker` trên web (không còn cần cho harness).
5. L1 (role `sl_synth_*` CONNECT vào DB chính qua PUBLIC) và L2 (thiếu `egress.mjs`/`body.mjs` trong image web) không đổi.
6. Danh sách đường dẫn synthetic trong grant là tĩnh (`$script:SynthEltPaths`); ELT tạo key mới thì phải cập nhật grant trước (runbook 3a mục 8).
## 1. Danh tính

| Mục | Giá trị |
|---|---|
| Code đang chạy | `e50dce2a727238264709f01ae4d14320ada18127` (accepted baseline, không sửa application source) |
| Commit triển khai | Commit "ops(gcp): OPS-01 synthetic deployment…" trên `deploy/gcp-dev-v1.2`, ngay sau `15cc460`: chỉ chứa script `scripts/gcp/`, docs và evidence. Kiểm bằng `git diff e50dce2 <commit> -- src web/app web/lib web/Dockerfile Dockerfile` (phải rỗng) |
| Image API | `asia-southeast1-docker.pkg.dev/scholarlens-dev/scholarlens/api@sha256:a32308642561f173ae4626ab8061ec86e919533f0e1f39c7fa5f5b1df59b1c43` (tag `e50dce2`) |
| Image web | `…/web@sha256:265e2893ab21507716fd7c37fd045f21d6da890803d106cb55691d27afe2a6a0` (tag `e50dce2-synthetic`, `SARAG_CONTENT_PROFILE=dev-synthetic`) |
| Label của cả hai image | `org.opencontainers.image.revision=e50dce2a72…` |
| Traffic (100 %) | `scholarlens-web-ops01-e50dce2`, `scholarlens-api-ops01-e50dce2` (tag `t-ops01-e50dce2`) |
| Index | `dev-synthetic-v2-e50dce2`, SEALED. Binding `26c7980a…`, member `64dd797e…`. `index_ref` suy ra: `dev-synthetic-v2-e50dce2@218d8507dbecb9990104ba4ba06936e6cbd7d51dc6d9e5c5466c95b5a5b752ad` |
| Rollback | `scholarlens-{web,api}-pf-1b62122` (`Restore-Default`) |

## 2. Checklist OPS-01 và cách kiểm (chỉ đọc)

Dot-source `scripts/gcp/scholarlens-synthetic.ps1` (PowerShell; cần `config.local.ps1`).

| # | Bước | Kết quả của người triển khai | Cách bạn tự kiểm |
|---|---|---|---|
| 1 | Migration `0002`–`0008` + bootstrap | DB synth có `0001`–`0008` (sha khớp repo); DB chính vẫn `0001` | `Invoke-SynthDbCheck` → `rag_schema_migrations` |
| 2 | Approval authority độc lập | Job `scholarlens-synth-approve-seal` (SA `sl-migrator`, chỉ nhận `SARAG_APPROVER_DATABASE_URL` = DSN `sl_synth_approver`); approval `recorded_by = sl_synth_approver` | `gcloud run jobs describe scholarlens-synth-approve-seal`; `seal_approvals` trong DB check |
| 3 | Credential approver riêng | `synth-approver-*` chỉ cấp cho `sl-migrator`; ELT (`sl-elt-job`) không có quyền; không có IAM ở cấp SA hay job, nên không impersonate được | `gcloud secrets get-iam-policy synth-approver-database-url`; `gcloud iam service-accounts get-iam-policy sl-migrator@…` |
| 4 | Stale `RUNNING` | 0 trước và sau (mark-stale trả rỗng) | `runs_running` |
| 5 | Configured store | `raw_uri_outside_store = 0`; `manifest_uri` = `<bucket>/raw/manifests/dev-synthetic-phase7.json` | `identity` trong DB check |
| 6 | Index ID mới | `dev-synthetic-v2-e50dce2` SEALED; phase7 `LEGACY` | `indexes` |
| 7 | Index đang phục vụ | Env API: `SARAG_RAG_INDEX_ID=dev-synthetic-v2-e50dce2`, `SARAG_RAG_PIPELINE=smoke-hashing`; harness `ask_*` trả ANSWER/ABSTAIN đúng, chỉ trích `SYN-DOC-*` | `gcloud run revisions describe scholarlens-api-ops01-e50dce2` |
| 8 | Deploy theo cặp | `SARAG_RAG_GENERATION_LABEL=test-double` = `SARAG_GENERATION_PROVIDER=test-double`; `SARAG_GIT_COMMIT` = `e50dce2…` ở cả hai | describe hai revision |
| 9 | Recovery | Backup `1796655219727`; export synth (đã thử import); rollback về `pf-1b62122` (web pf trả 200 trước cutover) | `gcloud sql backups describe 1796655219727 --instance=sl-dev-pg` |
| + | Replay (C2) | `SARAG_REPLAY_DATABASE_URL <- synth-api-replay-database-url:1`; có session `sl_synth_replay` | env API, `activity` |
| + | Allowlist v2 do owner ký | `raw/manifests/dev-synthetic-v2-e50dce2.allowlist.json` (gen `1796657923361256`), key `synthetic-ops01-2026` | `gcloud storage objects describe …` |

## 3. Cô lập credential và gate (đã mask)

- **Reader rotation (D6):** `ops01_gcp_d6_reader_rotation.json`.
  - v1 bị từ chối, v2 đăng nhập được, reader không ghi được.
  - Session reader duy nhất mở lúc 15:42:22Z, sau rotation lúc 15:36:11Z.
  - Revision synthetic cũ ghim `synth-api-database-url:1` (`gcloud run revisions list` / `describe`), nên không tự lấy được v2.
- **LLM thật (F4):**
  - `gemini-api-key` v1 và `openai-api-key` v1 đều **disabled**.
  - Không revision hay job nào tham chiếu hai secret này.
  - API dùng `test-double`. Diagnostics của harness: `backend=TEST_DOUBLE`, `provider=sarag-test-double`.
- **Remote embedding (F5):** pipeline `smoke-hashing` (`hashing_test`), allowlist không có `remote_embedding`, job ELT không có key.
- **Corpus thật / INT-01:**
  - Allowlist class `synthetic`, chỉ nhận byte fixture.
  - Không đặt `SARAG_RAG_PUBLICATION_APPROVED_INDEX`.
  - Không chạm tới các bucket `-raw`, `-gold`, `-silver`, `-evaluation`.
- **Truy cập:** invoker của cả hai service chỉ có `sl-web-run`; web giới hạn `SARAG_ALLOWED_EMAILS=syn-tester-1@example.invalid`.

## 4. Smoke test

| Lượt | Đích | Kết quả | Evidence |
|---|---|---|---|
| Trước cutover, lần 1 | Tag web (audience = tag URL) | 0/31, toàn bộ 401 ở lớp IAM, chưa request nào tới ứng dụng | `ops01_gcp_f12_tag_harness_401.log` |
| Trước cutover, lần 2 | Tag web (audience = URL chính), API mới đã nhận traffic | **31/31** | `ops01_gcp_f12_tag_harness_pass.log` |
| Sau cutover | URL chính | **31/31** | `ops01_gcp_f12_live_harness_pass.log` |

Harness chạy qua `scripts/gcp/functional_shim.js`, vì image web `e50dce2` thiếu `lib/server/egress.mjs` và `body.mjs` cho script operator. Đây là lỗi đóng gói (`web/Dockerfile` dòng 67), chưa sửa vì là source đã freeze. Shim in sha của bốn file; giá trị phải khớp `git cat-file blob e50dce2:<path>`:
- `egress.mjs`: `eaa9d0ff…`
- `body.mjs`: `d54bb988…`
- harness: `cd675b2a…`
- `gcp-id-token.mjs`: `7add6415…`

Để chạy lại: `Invoke-SynthFunctional -Rag`. Mỗi lượt tốn khoảng 22k token của ngân sách ngày (60k).

## 4a. Thay đổi so với kế hoạch

1. **Export SQL:** grant có điều kiện prefix bị Cloud SQL từ chối (HTTP 412). Thay bằng `roles/storage.objectCreator` không điều kiện cho SA của instance trong vài phút (không đọc, không xóa, không ghi đè được), đã gỡ và kiểm lại.
2. **Kiểm thử trước cutover:** API được chuyển traffic trước khi kiểm thử web, vì `ask` và `answer` chỉ gọi được qua BFF. Lúc đó web `pf-1b62122` (private) không dùng API cho chat; không có người dùng bị ảnh hưởng.
3. **F2:** build bị dừng một lần do máy local thiếu RAM (Claude Code dừng tiến trình). Không phải lỗi build ứng dụng.

## 5. Recovery

- **Rollback:** `Restore-Default`, đưa traffic của cả hai service về `pf-1b62122`. Không mất dữ liệu, vì cặp này không dùng DB synth.
- **DB synth:** forward-only. Nếu cần phục hồi, import export `backups/sql/scholarlens_synth-pre-ops01-20261207.sql` vào **DB mới** cùng instance, rồi reconcile các dòng web mới (quy trình đã rehearsal local: `ops01_local_rehearse.py restore`).
- **Backup instance `1796655219727`:** chỉ dùng cho thảm họa. Restore sẽ ghi đè cả DB chính, nên cần owner duyệt riêng.
- **Không** đưa traffic về revision synthetic cũ.

## 6. Chi phí

| Loại | Số liệu |
|---|---|
| Ước tính tăng | Dưới ~0,4 USD/tháng (estimate, không phải cap) |
| AR | 927 MB → 1.019,5 MB |
| Backup on-demand | ~5,1 MB |
| Export | 115 KB |
| Job | 17 execution, mỗi lần 10–20 s |
| Build | Local Docker |
| Gọi model trả phí | 0 |
| Tài nguyên | Không tăng cấu hình, không tạo service hay instance mới |

Hóa đơn thực tế: Billing console (CLI không đọc được).

## 7. Có thể dọn sau nghiệm thu (D8: chưa làm, cần owner duyệt riêng)

| Nhóm | Mục |
|---|---|
| Revision 0 % (web) | `p9-double`, `p9-probe`, `p9-ab-old`, `p9-rag`, `phase7-synth`, `b66e1d0`, `phase6-f14c961`, `00001-8wd` |
| Revision 0 % (API) | `p9-probe`, `p9-rag`, `phase7-synth`, `00001-wdn` |
| Revision 0 % (web, từ B1) | `ops01-e50dce2` (SA legacy `sl-web-run`, không tag), `ops01isotest-e50dce2` (ngân sách kiểm thử 120000, không tag) |
| IAM legacy (từ B1, cần owner duyệt) | Quyền synthetic secret của `sl-web-run`, `sl-elt-job`; `run.invoker` của `sl-web-run` trên web (không còn cần cho harness) |
| Giữ lại | `pf-1b62122` (rollback) |
| Secret version cũ | Disable `synth-reader-password:1` và `synth-api-database-url:1` (sau khi đã dọn revision dùng chúng) |
| Image AR | Image synthetic cũ (`9e3934a-synthetic`, `02bf7b6-synthetic`, …) theo cleanup policy; giữ `e50dce2*` và `1b62122` |
| Backup | Backup on-demand `1796655219727` và object export: giữ ít nhất tới khi nghiệm thu xong |
| Local | Container `sl-ops01-rehearsal` và key throwaway của rehearsal (tác vụ local; xem báo cáo) |

## 8. Hạn chế còn lại

- `index_ref` đang phục vụ chỉ được **suy ra**: API cấu hình đúng index, `_verify` chỉ phục vụ index SEALED đúng content digest, và DB có các digest tương ứng. Chưa đọc trực tiếp từ response, vì harness tự xóa message của user test.
- Lỗi đóng gói của image web (mục 4).
- Không đọc IAM của các bucket thuộc workstream khác. Không kiểm được cấu hình OAuth brand qua CLI.
- Các role `sl_synth_*` vẫn CONNECT được vào DB chính (PUBLIC connect); việc này thuộc cutover corpus.
- Allowlist hết hạn 09/12 15:06Z. Index đã seal nên không bị ảnh hưởng; chỉ cần ký lại khi chạy ELT mới.
