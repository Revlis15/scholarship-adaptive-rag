# ScholarLens: đóng băng GCP dev (OPS-01, synthetic)

- Ngày: 07/12/2026 (UTC). Trạng thái: **`GCP_DEV_FROZEN_ACCEPTED_WITH_LIMITATIONS`**.
- Căn cứ: nghiệm thu độc lập tập trung của Codex trên `09ba982`, kết luận `GCP_DEV_ACCEPTED_WITH_LIMITATIONS` ([`SCHOLARLENS_GCP_DEV_OPS01_INDEPENDENT_ACCEPTANCE.md`](SCHOLARLENS_GCP_DEV_OPS01_INDEPENDENT_ACCEPTANCE.md) mục 10).
- Phạm vi: GCP dev `scholarlens-dev` (799956999127, `asia-southeast1`), môi trường **synthetic** với test-double. Đây không phải phê duyệt real corpus, live model hay production.
- Workstream triển khai GCP kết thúc tại đây. Cấu hình live được giữ nguyên. Mọi thay đổi tiếp theo (D8, gate, Phase 9D) cần owner phê duyệt riêng.

## 1. Kết luận nghiệm thu

| Phạm vi | Trạng thái |
|---|---|
| B1: cô lập workload synthetic | **CLOSED** |
| B2: phục hồi từ đúng export | **CLOSED** |
| F6 / OPS-01 | **CLOSED** trong phạm vi GCP dev synthetic |
| Ứng dụng synthetic trên GCP | PASS WITH LIMITATIONS |
| Hạ tầng GCP | ACCEPTED WITH LIMITATIONS (synthetic) |
| Codebase local | PASS WITH LIMITATIONS (Phase 9C, baseline `e50dce2`) |
| Real corpus | **BLOCKED**: INT-01, phần transformation verification của F5, L1 |
| Live model | **BLOCKED**: F3, F4, phần remote embedding của F5 |
| Production | **BLOCKED**: SEC9C-22 và các gate trên |

Các gate **F3, F4, F5, INT-01, SEC9C-22 giữ nguyên trạng thái mở**. Không mở Phase 9D.

## 2. Baseline đã chốt

Đọc live lúc 07/12 20:17Z (chỉ đọc), khớp mục 10.1 của báo cáo nghiệm thu.

| Mục | Giá trị |
|---|---|
| Application commit | `e50dce2a727238264709f01ae4d14320ada18127` (Phase 9C accepted baseline; cả hai revision khai báo `SARAG_GIT_COMMIT` bằng giá trị này) |
| Deployment commits | `e3e33f1` (OPS-01), `09ba982` (B1/B2 remediation), cộng commit freeze này. Branch `deploy/gcp-dev-v1.2`, chỉ local. Diff từ `e50dce2` chỉ chạm `docs/` và `scripts/gcp/` |
| Web phục vụ (100 %) | `scholarlens-web-ops01iso-e50dce2`, tag `t-ops01iso-e50dce2`, SA `sl-synth-web-run`, `CHAT_DAILY_TOKEN_BUDGET=60000` |
| Image web | `asia-southeast1-docker.pkg.dev/scholarlens-dev/scholarlens/web@sha256:265e2893ab21507716fd7c37fd045f21d6da890803d106cb55691d27afe2a6a0` (tag `e50dce2-synthetic`) |
| API phục vụ (100 %) | `scholarlens-api-ops01-e50dce2`, tag `t-ops01-e50dce2`, SA `sl-api-run`, `test-double`, pipeline `smoke-hashing` |
| Image API | `…/api@sha256:a32308642561f173ae4626ab8061ec86e919533f0e1f39c7fa5f5b1df59b1c43` (tag `e50dce2`) |
| Truy cập | Cả hai private. Invoker: `sl-web-run` (web rollback), `sl-synth-web-run` (web synthetic, harness). Ẩn danh nhận 403 |
| Job synthetic | `synth-functional` → `sl-synth-web-run`; `synth-elt` → `sl-synth-elt-job`; `synth-approve-seal`, `synth-{web,rag}-migrate`, `synth-db-roles` → `sl-migrator`. Image `e50dce2` |
| Cloud SQL | `sl-dev-pg`, PostgreSQL 17.12, `db-f1-micro`, 10 GB, backup tự động bật |
| DB `scholarlens_synth` | RAG `0001`–`0008` (SHA-256 khớp baseline); web 4 migration |
| DB `scholarlens` (chính) | RAG `0001`; web 4 migration; không bị chạm tới |
| Index synthetic | `dev-synthetic-v2-e50dce2`, SEALED, 5 member. Binding `26c7980ad71c75713c0bbea508b29c22993f7ebb8af2648cff24cd1037e1d07a`, member `64dd797ea1a8d6b5f4a54c4180091c20a9fb560ecdb1a054ea88a0e4fe6118ae`, content `1a52dc34b86501ef8fbe78adc8beabf3714fb69d8211ff4a0957003bc23d6f81`. `index_ref` = `dev-synthetic-v2-e50dce2@218d8507dbecb9990104ba4ba06936e6cbd7d51dc6d9e5c5466c95b5a5b752ad`. Index cũ `dev-synthetic-phase7` ở `LEGACY` |
| Approval | `ops01-synthetic-v2-e50dce2`, ghi bởi `sl_synth_approver`, key `synthetic-ops01-2026` (private key offline). Allowlist hết hạn 09/12 15:06Z: index đã seal nên không ảnh hưởng; ELT mới cần ký lại |
| Gate model | `gemini-api-key:1` và `openai-api-key:1` DISABLED; không revision hay job nào tham chiếu |

### 2.1. IAM

| Principal | Quyền | Dùng cho |
|---|---|---|
| `sl-synth-web-run` | `roles/cloudsql.client` (project); secretAccessor trên `synth-web-database-url`, `synth-nextauth-secret`, `synth-api-assertion-key`, `google-client-secret`; `run.invoker` trên web và API | Web synthetic, harness |
| `sl-synth-elt-job` | `roles/cloudsql.client`; secretAccessor `synth-rag-database-url`; `objectViewer`/`objectCreator` trên bucket artifacts, có điều kiện `resource.name` theo đúng đường dẫn synthetic (4 binding `b1-synth-elt-*`) | ELT synthetic |
| `sl-api-run` | `roles/cloudsql.client`; secretAccessor `synth-api-database-url`, `synth-api-assertion-key`, `synth-api-replay-database-url` | API |
| `sl-migrator` | `roles/cloudsql.client`; DSN migrator, mật khẩu role, `synth-approver-database-url`; `objectViewer` có điều kiện `raw/manifests/` | Migration, role, approval authority |
| `sl-web-run` (legacy) | Không đổi so với trước B1: DSN chính, secret web chính, secret synthetic cũ, invoker | Web rollback `pf-1b62122`, job `s2s-check`, `web-migrate` |
| `sl-elt-job` (legacy) | Không đổi: `rag-database-url`, `synth-rag-database-url`, bucket không điều kiện | ELT của DB chính |

Hai SA synthetic không có user-managed key, không có IAM ở cấp SA, không impersonate được SA nào, không chạy hay sửa được job. Bằng chứng: `ops01_gcp_b1_permcheck_post.json` (Policy Troubleshooter 256/256, policy evaluator 278/278), runtime `ops01_gcp_b1_runtime_permissions_web_post.json`, kiểm lại độc lập ở báo cáo nghiệm thu mục 10.1.

### 2.2. Backup và rollback

| Loại | Tham chiếu | Ghi chú |
|---|---|---|
| Rollback service (duy nhất) | `scholarlens-web-pf-1b62122` (`web@sha256:b8ac9c9f80b8cd111566a049e75d1dbf787ef51b8a43ff162ccb569f9bac17dd`), `scholarlens-api-pf-1b62122` (`api@sha256:f6d746c60280006ad44c4fe9d8c393a1abb87b65b366ccb458384364c5689828`) | `Restore-Default` (`scripts/gcp/scholarlens-synthetic.ps1`). Cả hai Ready, image còn trong registry. Không dùng revision synthetic nào chạy SA legacy làm rollback |
| Backup on-demand | `1796655219727` (07/12 14:53Z, SUCCESSFUL, ~5,1 MB) | Chỉ cho thảm họa: restore ghi đè mọi DB của instance |
| Backup tự động | Hằng ngày 19:00Z (mới nhất `1796583600000`, 06/12) | Của Cloud SQL |
| Export synthetic | `gs://scholarlens-dev-799956999127-artifacts/backups/sql/scholarlens_synth-pre-ops01-20261207.sql`, generation `1796655616724172`, 115.775 B, md5 `r/t8GNzypIvrPbm6cAiM5A==`, SHA-256 `a1f1d0db17f10bb479f53881c2c3215c1b70103e32f9d31389b59d93caf14db6` | Forward recovery vào **DB mới**; đã restore thử hai lần (người triển khai và Codex) |
| Repository | Git bundle `gcp-dev-freeze-20261207.bundle` trong `D:\VSC\ScholarLens-Backup-20261125\git\` (`15cc460..HEAD` của commit freeze) | Chuỗi restore đã thử; xem `RESTORE.md` của backup |

## 3. Giới hạn của nghiệm thu (giữ nguyên khi freeze)

1. **Quota Chat:** hai lượt full harness **31/31** (`x2g89` trước cutover, `fgtvw` sau cutover) chạy trên revision kiểm thử `ops01isotest-e50dce2`. Revision này giống hệt `ops01iso` trừ `CHAT_DAILY_TOKEN_BUDGET` (120000 so với 60000; ngoại lệ do owner duyệt). Trên revision đang phục vụ, người triển khai và Codex chỉ dùng các phép thử **không tiêu thụ chat budget**: health/home, `/api/ask` test-double, provenance qua lịch sử, private access, CSRF, oversized body. Sổ ngân sách ngày 07/12 (92.344) được giữ nguyên, không reset hay chỉnh tay.
2. **L1:** các role `sl_synth_*` vẫn CONNECT/TEMP vào DB chính qua PUBLIC, nhưng không có quyền đọc hay ghi dữ liệu ứng dụng. Phải xử lý trước khi tích hợp corpus thật.
3. **L2:** image web thiếu `egress.mjs`/`body.mjs` cho script operator; harness chạy qua `functional_shim.js`. Sửa đóng gói thuộc backlog.
4. **ELT runtime coverage:** chưa có ma trận `testIamPermissions` object-level trực tiếp từ ELT SA. B1 đóng dựa trên policy live, evaluator, đối chứng legacy và hai lần đọc thực tế trong probe. Đường dẫn được cấp là allowlist tĩnh (`$script:SynthEltPaths`).
5. **Billing:** chi phí thực tế và alert chưa xác minh được qua CLI; mọi số tiền là ước tính.

## 4. Khuyến nghị dọn dẹp D8 (chỉ lập danh sách, chưa xóa)

Không xóa tài nguyên cloud trong lượt freeze. Mỗi mục cần owner phê duyệt riêng. Giá là ước tính theo bảng giá công khai; số tiết kiệm thực phụ thuộc layer dùng chung và hạn mức miễn phí của billing account.

| # | Tài nguyên | Lý do có thể xóa | Điều kiện trước khi xóa | Tiết kiệm ước tính |
|---|---|---|---|---|
| 1 | Revision web 0 %: `ops01-e50dce2` (SA legacy), `ops01isotest-e50dce2` (budget 120000) | Không phải rollback target; nếu vô tình nhận traffic thì một cái quay lại tình trạng trước B1, cái kia bỏ qua giới hạn ngân sách | Không có tag (đã kiểm) | 0 USD (revision 0 % với min-instances 0 không tính phí); giảm rủi ro định tuyến nhầm |
| 2 | Revision web 0 %: `p9-double`, `p9-probe`, `p9-ab-old`, `p9-rag`, `phase7-synth`, `b66e1d0`, `phase6-f14c961`, `00001-8wd` | Đọc index `LEGACY` hoặc ghim `synth-api-database-url:1` (đã xoay); không phải rollback | Không có tag | 0 USD; cho phép xóa image ở mục 4 |
| 3 | Revision API 0 %: `p9-probe`, `p9-rag`, `phase7-synth`, `00001-wdn` | Như trên | Không có tag | 0 USD |
| 4 | Image AR không còn tham chiếu sau mục 2–3: web `c5214be-synthetic-pending` (hiện **0** tham chiếu), `9e3934a-synthetic`, `02bf7b6-synthetic`, `b66e1d0`, `phase6-f14c961`; API `9e3934a`, `c5214be` | Chỉ phục vụ revision cũ | Xóa revision trước; đổi keep-list của cleanup policy (`b66e1d0`, `9e3934a*`, `02bf7b6-synthetic`, `c5214be` đang được giữ); giữ log và manifest metadata làm evidence | Repository ~1.019,5 MB; hạn mức miễn phí 0,5 GB, sau đó ~0,10 USD/GB-tháng: tối đa khoảng **0,05 USD/tháng** |
| 5 | Version secret `synth-reader-password:1`, `synth-api-database-url:1` | Đã bị xoay (D6); chỉ revision ở mục 2–3 tham chiếu | Xóa revision trước; disable rồi destroy | ~0,06 USD/version-tháng nếu destroy: khoảng **0,12 USD/tháng** |
| 6 | Version secret đã disable: `google-client-secret:1`, `:2` | Không dùng (v3 đang dùng) | Owner xác nhận | Khoảng **0,12 USD/tháng** nếu destroy |
| 7 | IAM legacy: secret synthetic của `sl-web-run` (`synth-web-database-url`, `synth-nextauth-secret`, `synth-api-assertion-key`), `synth-rag-database-url` của `sl-elt-job`, `run.invoker` của `sl-web-run` trên web | Không còn workload synthetic đang phục vụ nào chạy bằng hai SA này | Xóa revision ở mục 1–2 **trước**: các revision web 0 % `ops01-e50dce2`, `p9-*`, `phase7-synth` vẫn mount `synth-web-database-url`, `synth-nextauth-secret`, `synth-api-assertion-key` bằng `sl-web-run`. Theo inventory sau B1, rollback `pf-1b62122`, job `scholarlens-elt` và `s2s-check` không mount secret synthetic nào | 0 USD; giảm phạm vi quyền |
| 8 | Backup on-demand `1796655219727`, export SQL | Chỉ khi đã có điểm phục hồi thay thế | Codex khuyến nghị **giữ** | Không đáng kể (~5,1 MB và 115 KB) |
| 9 | Local: container `sl-pgvector-test` (đã dừng), working copies trong scratchpad của session, key throwaway của rehearsal | Không còn cần cho B2 hay rehearsal | Giữ kết quả, hash, tài liệu reconcile | Dung lượng máy local |

**Phải giữ:** `pf-1b62122` (web, API); `ops01iso` và API `ops01`; image `265e2893…`, `a3230864…`, `b8ac9c9f…`, `f6d746c6…`; image `2b376b08b272` (web `35bed02e…`, API `38695009…`) vì các job chính (`db-check`, `elt`, `s2s-check`, `web-migrate`, …) còn dùng; job `s2s-check`; `gemini-api-key:1`, `openai-api-key:1` (DISABLED, giữ cho gate F4); manifest, allowlist và fixture synthetic (provenance của index đang phục vụ).

Tổng tiết kiệm trực tiếp nếu làm hết mục 4–6: khoảng **0,3 USD/tháng** (ước tính). Lợi ích chính là giảm rủi ro (revision không cách ly, credential cũ, quyền legacy), không phải chi phí.
