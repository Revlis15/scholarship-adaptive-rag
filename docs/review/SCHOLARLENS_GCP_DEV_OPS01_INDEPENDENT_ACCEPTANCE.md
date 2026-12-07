# ScholarLens — Nghiệm thu độc lập GCP dev OPS-01

Ngày 07/12/2026. Phạm vi là cặp revision synthetic trên GCP dev. Baseline Phase 9C là `e50dce2`, freeze tài liệu `15cc460`, deployment `e3e33f1`.

**Giữ trạng thái `GCP_DEV_DEPLOYED_PENDING_INDEPENDENT_ACCEPTANCE`.** Cặp Web/API đang phục vụ đúng synthetic index và vượt qua các phép thử chức năng. Hai service account dùng chung với môi trường chính có quyền lấy credential chính đang hoạt động, với quyền đọc và ghi vào DB chính. Hồ sơ phục hồi cũng thiếu kết quả import và đối chiếu row count gắn với chính export GCP. F6/OPS-01 tiếp tục mở.

| Phạm vi | Kết luận |
|---|---|
| Local codebase | **`PASS_WITH_LIMITATIONS`** theo Phase 9C. Git xác nhận source được chấp nhận vẫn nguyên vẹn. F1-D và F2 giữ `CLOSED`. |
| GCP infrastructure | **BLOCKED**. Project, traffic, private IAM, image digests, Cloud SQL, backup và export đạt kiểm tra. Workload isolation vướng finding B1. |
| GCP synthetic application | **PASS** trong phạm vi chức năng đã thử trên traffic chính. OAuth Google end-to-end thuộc gate riêng. |
| F6 / OPS-01 | **OPEN** do B1 và B2. |
| Real corpus integration | **BLOCKED**. INT-01, phần transformation verification của F5 và điều kiện cô lập DB chính còn mở. |
| Live model activation | **BLOCKED**. F3, F4 và phần remote embedding của F5 còn mở. |
| Production readiness | **BLOCKED**. SEC9C-22 và các gate liên quan còn mở. |

**Cách xác định nguồn bằng chứng.** “Độc lập” là phép kiểm Git, API GCP, truy vấn SQL chỉ đọc hoặc smoke do lượt này thực hiện. “Log Stage F–G” là kết quả execution của Claude được đọc lại trực tiếp từ Cloud Logging. “Kế thừa” là rehearsal, biên bản hoặc log trong repo do Claude tạo. Nguồn đầu vào gồm [handoff](SCHOLARLENS_GCP_DEV_OPS01_CODEX_HANDOFF.md), [deployment plan](SCHOLARLENS_GCP_DEV_OPS01_DEPLOYMENT_PLAN.md), [checkpoint](SCHOLARLENS_RELEASE_READINESS_CHECKPOINT.md), [kiến trúc](../SCHOLARLENS_SYSTEM_ARCHITECTURE.md), [runbook](../SCHOLARLENS_GCP_OPERATIONS_RUNBOOK.md) và [evidence](gcp_dev_deploy_evidence/).

## 1. Deployment identity và source integrity

Tài khoản gcloud đang active trùng tài khoản chỉ định trong runbook và có binding project Owner. Project `scholarlens-dev` là `ACTIVE`, số `799956999127`. Hai Cloud Run service, Cloud SQL và repo Artifact Registry được xác minh ở `asia-southeast1`. Cả hai revision dưới đây có `Ready=True`, nhận 100% traffic và mang tag `t-ops01-e50dce2`.

| Service | Revision / identity | Exact image digest |
|---|---|---|
| Web | `scholarlens-web-ops01-e50dce2` / `sl-web-run` | `sha256:265e2893ab21507716fd7c37fd045f21d6da890803d106cb55691d27afe2a6a0` |
| API | `scholarlens-api-ops01-e50dce2` / `sl-api-run` | `sha256:a32308642561f173ae4626ab8061ec86e919533f0e1f39c7fa5f5b1df59b1c43` |

- **Git.** Nhánh `deploy/gcp-dev-v1.2` ở `e3e33f12b6b6f44dee7d3fcda652f6091c1448da`, ngay sau `15cc4601f6d2b6c089bb2991b91a155d4b78da8d`. Cả hai revision khai báo full commit `e50dce2a727238264709f01ae4d14320ada18127`. Diff từ baseline đến HEAD chỉ gồm `docs/` và `scripts/gcp/`. Riêng `e3e33f1` có 38 file deployment scripts, docs và evidence. Các file untracked sẵn có của Phase 9C và gold pilot nằm ngoài đối chiếu build.
- **Artifact.** Hash của hai manifest và hai OCI config khớp digest tương ứng. Hai config đều có label `org.opencontainers.image.revision` trùng full commit. Đọc trực tiếp hai layer API `COPY src` và `COPY fixtures`, 88/88 file source và 32/32 fixture khớp Git theo byte. Probe xác nhận các file operator hiện diện trong image Web khớp Git. Smoke xác nhận nội dung synthetic. Config OCI Web có entrypoint `node server.js`. Biên bản build/push là nguồn cho việc dùng `git archive` làm build context và build arg profile Web. Kiểm chữ ký attestation của build hoặc tái lập toàn bộ bundle Web nằm ngoài bằng chứng thu được. [Build API](gcp_dev_deploy_evidence/ops01_gcp_f2_build_api.log) · [Build Web](gcp_dev_deploy_evidence/ops01_gcp_f2_build_web.log)
- **Web runtime.** `CHAT_PROVIDER=rag`, nhãn generation `test-double`, API URL và IAM audience cùng trỏ endpoint chính API. Allowlist Ask chỉ có tài khoản fixture đã dùng trong smoke. Cloud SQL attachment là `sl-dev-pg`. Secret refs gồm `synth-web-database-url:1`, `synth-nextauth-secret:1`, `synth-api-assertion-key:1`, `google-client-secret:3`.
- **API runtime.** `SARAG_ENV=gcp-dev-synthetic`, demo bật, Postgres backend, preload bật, index `dev-synthetic-v2-e50dce2`, pipeline `smoke-hashing`, provider `test-double`. Secret refs gồm reader `synth-api-database-url:2`, replay `synth-api-replay-database-url:1`, assertion `synth-api-assertion-key:1`. Cờ publication approval cho index real và cờ remote embedding không được cấu hình. Danh sách API tester khớp email synthetic và principal nội bộ của BFF.

## 2. OPS-01 acceptance matrix

| Bước | Kết quả và bằng chứng |
|---|---|
| 1. Migration và bootstrap | **Đạt về schema, cách ly workload vướng B1.** Job SQL read-only `scholarlens-db-check-98v6k` đọc ledger trực tiếp. RAG synth 8/8 SHA-256 khớp blob Git từ `0001` đến `0008`. RAG main 1/1 còn `0001`. Web 4/4 mỗi DB. Catalog xác nhận constraints đã validate và trigger lifecycle run, freeze member/content, append-only approval đều bật. |
| 2. Authority duyệt seal | **Đạt.** Approval được ghi bởi `sl_synth_approver`. Key ID và digest payload canonical khớp object đã xác minh. |
| 3. Credential approver riêng | **Đạt đối với ranh giới approval.** DSN và password approver chỉ cấp `sl-migrator`. Job approve chỉ mount DSN approver. ELT không có quyền ghi approval, membership approver hay quyền chạy job approver theo policies đã đọc. |
| 4. Run cũ và reader rotation | **Đạt.** Không có ingest run `RUNNING`. Hai job ELT không có execution đang chạy tại snapshot. Log rotation trực tiếp xác nhận v1 bị từ chối, v2 đăng nhập, thao tác ghi nhận `InsufficientPrivilege`. Phiên reader quan sát được sau smoke mở lúc 16:33:07Z, sau rotation 15:36:11Z. |
| 5. Configured store | **Đạt.** ELT và approver dùng bucket artifacts. Manifest byte-for-byte khớp Git. 7/7 object khớp SHA-256 manifest. Cả 5 member có exact URI, source SHA và manifest/pipeline binding khớp approval. |
| 6. Rebuild index mới | **Đạt.** Index `dev-synthetic-v2-e50dce2` là `SEALED`, 5 member từ một run `SUCCEEDED` thuộc chính index. `dev-synthetic-phase7` là `LEGACY`. Member digest và content digest tính lại trùng giá trị seal. |
| 7. Runtime index identity | **Đạt.** Đọc `deps.index` từ chính assistant message do smoke vừa tạo trong DB synthetic. BFF trả lại lịch sử có nguồn sau khi re-check provenance qua API. |
| 8. Web/API cùng baseline và mode | **Đạt về chức năng.** Traffic, commit, mode, auth, retrieval và test-double đã xác minh. Smoke độc lập trên URL chính và kiểm tra trình duyệt đạt sau khi hiệu chỉnh assertion lịch sử. |
| 9. Rollback và forward recovery | **Cấu hình service rollback đạt. B2 còn mở ở phần phục hồi DB.** Cặp `pf-1b62122` tồn tại ở 0%, Ready, image còn trong registry. Backup và export đúng identity. Đã đối chiếu rehearsal và đếm row trong chính export. |

## 3. IAM, database role và workload isolation

Cloud Run cho phép ingress qua Internet ở tầng mạng và yêu cầu IAM ở cả hai service. Invoker binding trực tiếp chỉ có `sl-web-run`. Hai yêu cầu ẩn danh nhận 403. Request có Cloud Run token vào API health nhận 200. Request vào route protected thiếu BFF assertion nhận 401. Đường Web → API chạy thành công với cả hai lớp xác thực. Project chỉ cấp `roles/cloudsql.client` cho bốn SA ScholarLens. Policies riêng của bốn SA và các job liên quan không cấp Token Creator, act-as hay job runner cho workload principals. Cả bốn SA có 0 user-managed keys. Project không có parent hay project-level IAM Deny policy. Policy Troubleshooter trả 403. Kết luận quyền dựa trên IAM policy thực tế, metadata version và SQL catalog. Lượt kiểm traffic và SQL dùng quyền của operator đã xác minh.

| Workload identity | Quyền quan sát được |
|---|---|
| `sl-web-run` | Invoker Web/API, client Cloud SQL, secret Web synthetic và assertion. SA còn accessor tới secret Web chính và hai key LLM đã disable. |
| `sl-api-run` | Client Cloud SQL, accessor reader/replay synthetic và assertion. Approver và LLM secrets không cấp cho SA này. |
| `sl-elt-job` | Client Cloud SQL, accessor DSN ELT synthetic **và DSN RAG chính**. Object Viewer + Object Creator trên bucket artifacts, cho phép đọc và tạo object trên mọi prefix của bucket. UBLA và public access prevention đang bật. |
| `sl-migrator` | Client Cloud SQL, credential migration và bootstrap, password role và DSN approver. Object Viewer được điều kiện hóa chỉ `raw/manifests/`. DB role `sl_migrator` có quyền quản trị trên cả hai DB, theo mô hình operator dùng chung trong runbook. Quyền này cần được tính vào trust boundary khi phân tách synthetic. |

IAM cấp bucket `-raw`, `-gold`, `-silver`, `-evaluation` đã được đọc ở chế độ metadata. Không thấy binding trực tiếp cấp cho bốn SA ScholarLens hoặc public principals. Cả bốn bucket nằm ngoài đường I/O của smoke.

**Quyền SQL hiệu lực.** Trong DB synth, reader chỉ SELECT các bảng RAG. Replay có SELECT/INSERT/DELETE trên `replay.assertions`. Web đọc và ghi các bảng `public` phục vụ ứng dụng. ELT đọc và ghi các bảng ingestion, gọi các hàm lifecycle được cấp và chỉ SELECT trên `seal_approvals`. Approver có SELECT approval/revocation và INSERT approval. Năm role `sl_synth_*` không có membership cấp quyền bổ sung. RAG rollout không thay đổi migration của DB chính.

**NON-BLOCKING LIMITATION L1 — CONNECT vào DB chính qua PUBLIC.** Riêng năm SQL role `sl_synth_*` có CONNECT, TEMP và USAGE schema `public` của DB chính. TEMP cho phép tạo đối tượng tạm theo phiên. Catalog không cho thấy CREATE bền vững ở DB/schema, ownership, quyền SELECT/INSERT/UPDATE/DELETE/TRUNCATE trên bảng hoặc cột ứng dụng, hay đường SECURITY DEFINER khả dụng trong schema ứng dụng. Trước corpus thật cần thu hồi quyền mặc định CONNECT/TEMP không cần thiết và xác minh lại ACL giữa hai DB.

**BLOCKER B1 — Service account synthetic có đường tới credential DB chính.** `sl-web-run` có `roles/secretmanager.secretAccessor` trên `web-database-url:1`, version đang ENABLED, đồng thời là runtime SA của Web OPS-01. `sl-elt-job` có grant tương tự trên `rag-database-url:1`, đồng thời chạy ELT synthetic. DSN chính được tham chiếu bởi Web rollback và job ELT legacy. Version mount trong revision chỉ xác định credential mặc định. IAM grant trên service account cũng áp dụng cho request Secret Manager từ workload dùng cùng định danh. Job SQL read-only `scholarlens-db-check-6ltzl` xác nhận quyền của role chính `sl_app` và `sl_rag`. Cả hai có SELECT/INSERT/UPDATE/DELETE trong schema tương ứng. `sl_app` có quyền trên `users`, bảng chat/quota và ledger RAG của DB chính. `sl_rag` còn sở hữu `rag.chunk_embeddings`. DB chính có một dòng user, năm dòng document và một index tại snapshot. Smoke chạy đúng DSN synthetic và chưa ghi nhận truy cập bất hợp lệ. Điều kiện đóng tối thiểu là tách định danh/quyền của Web và ELT synthetic khỏi credential chính, xác nhận lại cả quyền Secret Manager lẫn ACL SQL, đồng thời giữ cặp rollback hoạt động. [Runbook IAM](../SCHOLARLENS_GCP_OPERATIONS_RUNBOOK.md#5-iam-theo-dependency-thực-tế)

Secret Manager trả `DISABLED` cho v1 của `gemini-api-key` và `openai-api-key`, mỗi secret chỉ có v1 và metadata không có thời điểm destroy. Inventory revision/job không thấy mount hai key hoặc bật provider live. S2S job hiện hữu không mount key. Runbook giữ job cho hoạt động có phê duyệt về sau. Quét 737 log entry Cloud Run/SQL từ 14:45Z đến khoảng 16:34Z và tất cả file evidence theo mẫu token, DSN, API key và OAuth code. Không tìm thấy giá trị secret live. Hai kết quả khớp regex ở source evidence là mẫu chuỗi DSN dùng biến nội suy trong script. Không truy xuất payload Secret Manager hay signing private key.

## 4. Approval và index identity

Đọc allowlist generation `1796657923361256` từ `raw/manifests/dev-synthetic-v2-e50dce2.allowlist.json`. Chữ ký Ed25519 xác minh được với cả hai public key đang cấu hình ở job approver và ELT. Cùng key ID `synthetic-ops01-2026`, SHA-256 của raw public key là `c59f6596559cd828a4c8e4d22696faf102e1605114a2d8706630c039b1375571`. SHA-256 payload canonical `f15bc90989737e5c4acb79115d1a3f503911bd828dbbb7158527548561f7704e` trùng DB approval `ops01-synthetic-v2-e50dce2`, epoch 1. Approval ghi 15:39:04Z và seal 15:39:49Z, trong cửa sổ 07/12 15:01:32Z–09/12 15:06:32Z. Việc owner giữ private key offline là thông tin kế thừa.

| Thực thể | SHA-256 hoặc ID quan sát được |
|---|---|
| Manifest `raw/manifests/dev-synthetic-phase7.json`, gen `1795508895123151` | `1985375b5613047c18048acc9ce63fa7fbd70e786455a280ee367154b6832709` |
| Pipeline `smoke-hashing` | `d18bb8e48d5b4c85701b5dab7126ae888f0a8fe556dbd5f453d2c3d022b398a1` |
| Ingest run chứa 5 member | `bdf1a514-3eaa-4209-8098-2a04d6a1ffa7` |
| Index binding digest | `26c7980ad71c75713c0bbea508b29c22993f7ebb8af2648cff24cd1037e1d07a` |
| Member digest | `64dd797ea1a8d6b5f4a54c4180091c20a9fb560ecdb1a054ea88a0e4fe6118ae` |
| Sealed content digest | `1a52dc34b86501ef8fbe78adc8beabf3714fb69d8211ff4a0957003bc23d6f81` |
| `index_ref` đọc từ message metadata | `dev-synthetic-v2-e50dce2@218d8507dbecb9990104ba4ba06936e6cbd7d51dc6d9e5c5466c95b5a5b752ad` |

Runtime provenance gắn bốn document synthetic đã dispatch, trong khi response chỉ trích các nguồn được chọn. Citation Meridian có HTML locator và capture ref khớp đúng GCS object đã xác minh. API có pipeline config hash khớp binding. Kết hợp metadata runtime, sealed DB state và trace ở BFF đủ để xác định index thực sự phục vụ. BFF giữ trường `index_ref` ở server theo contract hiện hành.

## 5. Synthetic E2E và Web packaging

Đọc [harness trong baseline](../../web/scripts/phase7-functional.mjs) và đối chiếu tên, điều kiện của 31 check. Cloud Logging xác nhận 31/31 trước cutover Web trong execution `scholarlens-synth-functional-k5vst` và 31/31 sau cutover trong `scholarlens-synth-functional-7sl65`. Lượt tag đầu dùng sai audience nên Cloud Run chặn request Web trước khi tới ứng dụng. File vẫn ghi 6 assertion pass do kiểm DB hoặc điều kiện tình cờ khớp status 401. Số phép thử ứng dụng hợp lệ qua tag ở lượt đó là 0. [Lượt tag 401](gcp_dev_deploy_evidence/ops01_gcp_f12_tag_harness_401.log) · [Lượt tag đúng](gcp_dev_deploy_evidence/ops01_gcp_f12_tag_harness_pass.log) · [Lượt live](gcp_dev_deploy_evidence/ops01_gcp_f12_live_harness_pass.log)

| Nhóm harness Stage F–G | Số check và phạm vi |
|---|---|
| Catalogue và cấu hình auth | 5 — home synthetic, loại bản chưa publish và HUST, link policy, provider Google được cấu hình. |
| Tài khoản/session | 3 — upsert giữ cùng account, session đọc viewer, cookie sửa bị xem là guest. OAuth thật không nằm trong nhóm này. |
| Saved programmes | 3 — guest bị từ chối, thêm/đọc/xóa, ID lạ bị từ chối. |
| Chat và history | 7 — guest RAG, chat có scope và lưu, mở history có citations, cách ly tài khoản, xóa thread, CSRF/schema, rate limit và Retry-After. |
| Generation RAG | 4 — abstention, không trích tài liệu pending, citation locator, settlement theo usage. Check tên `rag_multi_source` của nhánh chat kiểm kiểu locator. Kiểm tra nhiều nguồn cụ thể nằm trong `ask_multi_source`. |
| Ask | 7 — tên, hạn nộp, nhiều nguồn cụ thể, pending/rejected bị loại, không có evidence, invite-only. |
| Cleanup và state | 2 — xóa tài khoản/dữ liệu phụ thuộc, không còn reservation/slot/lease giữ chỗ. |

Hai nhánh timeout/provider-error và capacity/busy của harness chạy ở mode synthetic-double ngoài đường RAG. `-Budget` cũng là tùy chọn riêng. Hai lượt 31/31 không dùng các nhánh trên và không kiểm browser handoff, byte limit hoặc điều kiện egress từ chối mạng.

**Lượt độc lập.** `scholarlens-synth-functional-s99xq` kiểm 21 assertion trên URL chính, 20 đạt ngay. Assertion lịch sử đầu tiên tìm document ID trong public response trong khi contract trả `{label, source}`. Sau khi đối chiếu contract, lượt kiểm tập trung `scholarlens-synth-functional-x7xsl` đạt **6/6**, trả hai nguồn và xác minh scope cùng `index_ref`. Hai execution tạo tài khoản có ID riêng và mỗi lượt xóa đúng một account do mình tạo bằng khóa định danh. Ngày kiểm có phát sinh quota test-double trên DB synth. Hai lượt chỉ gọi tổng cộng hai câu generation test-double. Playwright qua Web private đi từ Explore đến chi tiết Aurora rồi bấm sang Chat, xác nhận hash `#/chat?p=SYN-EX-AURORA&c=SYN-CY-AURORA-2027` và scope đúng kỳ. Smoke kiểm thêm production routes trả 413 đúng byte limit ở cả Ask và Chat, CSRF 403, trường chọn model bị loại 422, cookie bị sửa trả 401, người không có Cloud Run IAM bị từ chối, API từ chối request thiếu BFF assertion, fixture pending abstain và generation trả `TEST_DOUBLE` với provenance đã lưu.

**NON-BLOCKING LIMITATION L2 — Dependency của script operator thiếu trong image Web.** Probe trong chính image xác nhận `/app/lib/server/egress.mjs` và `body.mjs` vắng. `gcp-id-token.mjs`, harness và `migrate.mjs` có mặt. SHA-256 của các file có mặt khớp Git. Hai file được shim bổ sung có SHA-256 bắt đầu `eaa9d0ff` và `d54bb988`, còn harness và ID-token helper lần lượt `cd675b2a` và `7add6415`. Cả bốn khớp blob của baseline. Shim dựng cây dependency dưới `/tmp` của job và chỉ chỉnh token audience cho URL tag. HTTP của harness vẫn đi qua Web/API deployed.

Web server chạy Next standalone bundle. Đường Chat/provenance gọi module egress bundled, còn Ask lấy API URL cố định, đặt `redirect: error` và dùng ID-token helper. Bằng chứng runtime gồm BFF→API thành công, production body guard trả 413, provider override bị chặn và test-double là mode thực tế. Lượt này không điều hướng production đến host bị cấm, kiểm redirect upstream, vượt response cap hoặc đánh giá toàn bộ network egress. F3 vẫn mở. Script migration không import hai module trên, service rollback chỉ chuyển revision, SQL recovery dùng export. Chạy thẳng harness hoặc `gcp-llm-smoke.mjs` từ image e50dce2 sẽ vướng dependency. Workaround đã được kiểm cho harness synthetic. Đóng gói dependency operator thuộc **BACKLOG** của release kế tiếp. [Web Dockerfile](../../web/Dockerfile#L67) · [Shim](../../scripts/gcp/functional_shim.js)

## 6. Backup, recovery và deviations

- **Backup instance.** API Cloud SQL xác nhận `1796655219727`, `ON_DEMAND/SUCCESSFUL`, bắt đầu 14:53:39Z. Backup toàn instance là phương án thảm họa. Main DB cùng nằm trong phạm vi restore. Hằng ngày có backup retention 7 bản, PITR tắt.
- **Logical export.** Object `backups/sql/scholarlens_synth-pre-ops01-20261207.sql` gen `1796655616724172`, 115.775 B, MD5 `r/t8GNzypIvrPbm6cAiM5A==`. Lượt kiểm tính lại MD5 từ object đúng generation và đếm các khối COPY. Kết quả gồm 2 users, 1 thread, 4 messages, 1 saved programme, 75 reservations, 64 slots, 2 budget days, 7 documents, 5 index members, 1 index và 1 ingestion run. Số dòng migration là Web 4, RAG 1. Không xuất nội dung dòng SQL.
- **Rehearsal local.** Sau khi sửa phép so sánh của harness, rehearsal ghi `restore.import`, `restore.equals_prestate`, `restore.reconcile_post_backup_web_rows` và `restore.main_db_unchanged` đều đạt. Rehearsal dùng dump local 76.580 B. F1 nói đã import chính dump GCP và row count khớp, nhưng log F1 lưu đến bước export và metadata object. **BLOCKER B2 — thiếu bằng chứng của lần import đúng artifact.** Điều kiện đóng tối thiểu là lưu kết quả import local sạch của chính generation/digest trên và bảng đối chiếu row count trước/sau. Có thể dùng hồ sơ import local đã chạy nếu truy được generation và số dòng. [F1](gcp_dev_deploy_evidence/ops01_gcp_f1_backup_export.log) · [Rehearsal](gcp_dev_deploy_evidence/ops01_local_rehearsal.log)
- **Service rollback.** Chỉ giữ đích `scholarlens-web-pf-1b62122` và `scholarlens-api-pf-1b62122`. Hai image digest lần lượt `sha256:b8ac9c9f80b8cd111566a049e75d1dbf787ef51b8a43ff162ccb569f9bac17dd` và `sha256:f6d746c60280006ad44c4fe9d8c393a1abb87b65b366ccb458384364c5689828`. Web dùng credential DB chính, API health-only, không có SQL attachment hay secret. Stage F ghi Web rollback health và home 200. Rollback service chỉ chuyển traffic. Các revision synth lịch sử phụ thuộc index legacy và DSN reader v1.
- **Forward recovery DB synth.** Import logical export vào DB mới, đối chiếu và reconcile các row Web phát sinh sau export. Chỉ phục vụ lại sau khi migrate đến `0008`, bootstrap với credential reader hiện hành, kiểm lại role/replay và seal index bằng approval hợp lệ cho lần build. Export trước cutover có schema `0001` và thiếu index mới, nên chỉ khôi phục dump chưa đủ để khởi động cặp OPS-01. Tính cả quota/dispatch state trong quyết định reconcile, và giữ service rollback trên `pf-1b62122` trong lúc phục hồi.
- **Temporary export grant.** Stage F ghi hai lần có điều kiện bị HTTP 412, rồi dùng bucket-level Object Creator không điều kiện trong thời gian export. Policy hiện tại không còn grant đó cho Cloud SQL SA. Bằng chứng add/remove lịch sử đến từ người triển khai. Cleanup IAM hiện tại được kiểm trực tiếp.
- **API cutover trước Web.** Audit Log xác nhận API 100% từ 15:44:05Z, Web 100% từ 15:54:27Z. Tag test kiểm cặp mới trong khoảng đó. Web mặc định cũ không dùng RAG API. Packaging shim và lần dừng Web build vì RAM local đều được ghi trong plan. OCI và functional results xác nhận image Web build thành công sau đó. [Deployment plan](SCHOLARLENS_GCP_DEV_OPS01_DEPLOYMENT_PLAN.md#8-kết-quả-triển-khai-stage-fg-07122026)

## 7. Hiệu năng và chi phí

- **Tài nguyên.** Web/API đều 1 vCPU, 512 MiB, request-based CPU và startup boost. Concurrency 20/10, max revision 2/1, min mặc định 0. Service-level max là 3 ở cả hai. Cloud SQL PostgreSQL 17.12, `db-f1-micro`, 10 GB SSD, `max_connections=25`. Cloud Monitoring 14:45–16:36Z ghi tối đa ba backend synth và hai backend quản trị Cloud SQL theo từng series, không quan sát thấy áp lực kết nối trong cửa sổ ngắn.
- **Latency/error.** Từ 15:55 đến 16:37Z, 0/93 HTTP request log có 5xx trên hai revision. Các 4xx gồm cả request kiểm tra từ chối chủ động. Smoke lạnh đo end-to-end khoảng 2,24 s Web health và 3,73 s API health. Request Web health và API health quan sát cùng phép thử lạnh, trong khi hỏi extractive 130 ms, abstain 53 ms, chat 193–249 ms và mở history 59 ms ở các mẫu sau. Monitoring startup có một datapoint trên mỗi revision, khoảng 2,28 s/5,37 s. Các mẫu này phản ánh workload dev trong lượt kiểm.
- **Storage/logging.** Artifact Registry `1.019.531.130` B, tăng khoảng 92,5 MB theo baseline 927 MB của Stage F. Bucket artifacts có 35 object live, tổng 202.603 B, gồm export 115.775 B. GCS soft-delete retention 7 ngày. Monitoring 14:45–16:36Z ghi khoảng 125 KB job log, 143 KB revision log, 98 KB Cloud SQL log và 2 KB Error Reporting. Backup size ~5,1 MB là ước tính kế thừa.
- **Chi phí định kỳ ước tính.** Sáu version tăng thêm, tính khoảng 0,36 USD/tháng theo mức 0,06 USD/version-tháng nếu đã vượt free tier. Version DISABLED vẫn tính là active cho billing, vì vậy D7 không bù trừ hai version. Registry tăng khoảng 0,009 USD/tháng theo mức 0,10 USD/GiB-tháng và dung lượng tăng quan sát được. Backup khoảng 0,0005 USD/tháng theo kích thước báo cáo và giá backup Singapore 0,112 USD/GiB-tháng trong evidence. Export và GCS nhỏ hơn một phần trăm cent mỗi tháng. Khoảng 0,37 USD/tháng là estimate delta storage/secret có cơ sở. Traffic, log, access operation, tỷ giá và quota theo billing account có thể đổi số tiền. [Secret Manager pricing](https://cloud.google.com/secret-manager/pricing) · [Artifact Registry pricing](https://cloud.google.com/artifact-registry/pricing) · [Cloud Storage pricing](https://cloud.google.com/storage/pricing)
- **Chi phí một lần.** Stage F báo 17 job executions và Docker build local. Inventory ghi nhận 15 execution trong cửa sổ 14:35–16:00Z và có thêm preflight trước đó. Với 17 execution ngắn theo số báo cáo, 1 task 1 vCPU, 512 MiB–1 GiB và minimum 60 giây mỗi task, chi phí khoảng 0,023–0,024 USD trước free tier theo SKU Singapore lưu trong evidence. Chi phí export operation và smoke ngắn tách khỏi recurring storage. Không có usage paid LLM hoặc remote embedding trong lượt độc lập. [Cloud Run pricing](https://cloud.google.com/run/pricing) · [Singapore SKUs](gcp_dev_deploy_evidence/pricing_cloudrun_asia_southeast1.json.txt)
- **Billing thực tế và cảnh báo.** Billing link đang enabled. Budget API trả 403 dưới tài khoản review. Hồ sơ Stage 3 ghi budget project 800.000 VND/tháng, ngưỡng 50%, 80%, 100% hiện tại và 100% forecast. Trạng thái alert hiện tại và actual spend chưa xác minh. [Budget evidence](gcp_dev_deploy_evidence/p3_02_budget.json)

## 8. D8 — Khuyến nghị cleanup sau nghiệm thu

| Đối tượng | Tham chiếu, recovery và evidence | Chi phí và quyết định |
|---|---|---|
| Cặp active `ops01-e50dce2`, image `e50dce2`/`e50dce2-synthetic` | 100% traffic, tag hiện hành, jobs synthetic và evidence kiểm thử | Giữ. OCI báo khoảng 143 MB API, 99 MB Web, layer được chia sẻ. |
| Cặp `pf-1b62122`, hai image tag `1b62122` và secret refs đang dùng | 0% traffic và là đích rollback duy nhất. Web cần `web-database-url:1`, `nextauth-secret:1`, `google-client-secret:3`. | Giữ bắt buộc, bảo vệ tag theo policy. Khoảng 141 MB API và 104 MB Web theo kích thước image. |
| Web `p9-double`, `p9-probe`, `p9-ab-old`, `p9-rag`, `phase7-synth` và API `p9-probe`, `p9-rag`, `phase7-synth` | 0%, không tag traffic. Lịch sử tham chiếu image API `9e3934a`/`c5214be` và Web `9e3934a-synthetic`/`02bf7b6-synthetic`. API cũ ghim reader :1. Evidence giữ được bằng log và manifest metadata. | Sau khi đóng blocker, xóa revision khi owner phê duyệt. Xét image sau khi rà job/revision refs, keep policy và nhu cầu lịch sử. Kích thước image khoảng 104–188 MB Web, 141 MB API. Dung lượng giải phóng phụ thuộc layer riêng của từng image. |
| Web `b66e1d0`, `phase6-f14c961`, `00001-8wd` và API `00001-wdn` | 0%, không dùng rollback. Image cặp `2b376b08b272` còn dùng ở các job legacy. API có `db-check` và jobs chính, Web có `web-migrate`, `s2s-check`. `b66e1d0` được keep policy bảo vệ. | Có thể bỏ revision sau phê duyệt. Giữ image còn job tham chiếu. Xét image `phase6-f14c961`, `c5214be-synthetic-pending` sau kiểm ref và giữ evidence. Mỗi image khoảng 188 MB trước dedup. |
| `synth-reader-password:1`, `synth-api-database-url:1` | ENABLED trong Secret Manager, credential v1 đã mất hiệu lực ở Postgres. DSN :1 còn refs ở API legacy. Không dùng cho cặp rollback. | Sau khi loại ref, đề xuất disable. Giữ v2. Disabled vẫn tốn khoảng 0,06 USD/version-tháng nếu hết free tier. Hủy version chỉ theo retention/phê duyệt riêng. |
| `gemini-api-key:1`, `openai-api-key:1` và Google client secret cũ | Hai key live v1 DISABLED, không refs từ revision/job. Google :1/:2 DISABLED, :3 đang dùng. Giá trị v1 của key live cần bảo toàn theo quyết định D7 và gate F4. | Giữ trạng thái disable và giữ Google :3. Chi phí version như trên. |
| Backup `1796655219727`, SQL export gen `1796655616724172`, manifest/allowlist synthetic | Backup và export cần cho B2/recovery. Manifest, allowlist và fixture là provenance của index active, kể cả sau khi allowlist hết hạn cho ELT mới. | Giữ. Chi phí nhỏ như mục 7. Chỉ cân nhắc retire bản backup khi có điểm phục hồi thay thế và B2 đã đóng. |
| Local rehearsal container, dump/working copies, key throwaway | Chỉ phục vụ rehearsal và đối chiếu evidence. Inventory local trong hồ sơ triển khai. | Giữ kết quả, hashes và tài liệu reconcile. Đề xuất dọn working copies và key throwaway sau khi không còn cần cho B2. Chi phí là dung lượng máy local. |

Repository cleanup policy đang `dry-run`, có keep 3 bản mới nhất và một số checkpoint, cùng quy tắc delete sau 30 ngày. Chi phí lưu revision 0% tập trung ở image layers còn được giữ. Không thay policy hay xóa tài nguyên trong lượt này.

## 9. Gate còn mở và điều kiện đóng

| Phân loại | Gate / finding | Điều kiện |
|---|---|---|
| BLOCKER | B1 — Web và ELT synthetic có quyền lấy DSN chính | Cô lập IAM thực tế cho synthetic, sau đó xác minh quyền chính đã mất khỏi workload synthetic mà cặp rollback vẫn sử dụng được credential cần thiết. |
| BLOCKER | B2 — Thiếu đối chiếu import phục hồi gắn với exact SQL export | Thu evidence import + row count gắn generation/MD5 của export. |
| NON-BLOCKING LIMITATION | L1 — Main CONNECT/TEMP của các SQL role synthetic | Xử lý trước real corpus. Kiểm tra ACL của năm SQL role cho thấy quyền data chính được cô lập trực tiếp. |
| NON-BLOCKING LIMITATION | L2 — Standalone operator scripts thiếu hai dependency | Giữ workaround đã xác minh cho harness synthetic. |
| NON-BLOCKING LIMITATION | Billing/alerts | Budget API 403, actual spend và tình trạng cảnh báo hiện hành chưa xác minh. |
| BACKLOG | Packaging operator, reset phạm vi dữ liệu test trong harness | Bổ sung dependency khi đóng gói release sau. Dùng account canary định danh riêng nếu cần chạy harness giữa các lượt kiểm độc lập. |
| FUTURE GATE | F3 và F4 | F3 vẫn cần kiểm soát outbound tổng thể. F4 vẫn cần phê duyệt và cấu hình live provider. Runtime hiện là test-double, key bị disable. |
| FUTURE GATE | F5 và INT-01 | Hashing local, signed allowlist synthetic không có remote embedding. Publication approval cho corpus thật đang trống. Còn transformation verification, artifact sanitized thực và gold pilot theo Phase 9C. |
| FUTURE GATE | SEC9C-22 | Cloud dev synthetic nằm trong phạm vi đã duyệt. OAuth thật, corpus/model thật và production vẫn chờ gate tương ứng. |

Lượt kiểm đọc metadata GCP và SQL catalog, kiểm nội dung fixture synthetic, chạy smoke trên traffic hiện hành và tạo báo cáo này. Ngoài tài khoản/luồng smoke synthetic đã dọn, các thao tác ghi phía GCP là execution records, log và quota test-double phát sinh trong phạm vi kiểm thử. Thay đổi trong repo của lượt review là báo cáo này.

