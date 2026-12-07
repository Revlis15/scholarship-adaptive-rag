# ScholarLens: bàn giao nghiệm thu độc lập GCP dev (OPS-01, synthetic)

- Ngày: 07/12/2026.
- Trạng thái: **`GCP_DEV_DEPLOYED_PENDING_INDEPENDENT_ACCEPTANCE`**.
- Phạm vi nghiệm thu: lần triển khai synthetic này trên GCP dev, chỉ một lượt. **Không** review lại Phase 9C (đã đóng: `PHASE9C_LOCAL_ACCEPTED_WITH_LIMITATIONS`, Codex vòng 6).
- Đây không phải phê duyệt real corpus hay production. F3, F4, F5, INT-01, SEC9C-22 vẫn mở. F6/OPS-01 chờ bạn nghiệm thu.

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
