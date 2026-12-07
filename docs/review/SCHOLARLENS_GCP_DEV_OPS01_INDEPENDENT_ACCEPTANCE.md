# ScholarLens — Nghiệm thu độc lập GCP dev OPS-01

**Kết luận hiện hành — `GCP_DEV_ACCEPTED_WITH_LIMITATIONS`.** Lượt nghiệm thu tập trung trên candidate `09ba982` đóng B1, B2 và F6/OPS-01 trong phạm vi synthetic. [Kết quả kiểm chứng và giới hạn còn lại](#10-nghiệm-thu-tập-trung-b1b2-trên-09ba982)

## Kết quả vòng đầu — lịch sử tại `e3e33f1`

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

## 10. Nghiệm thu tập trung B1/B2 trên `09ba982`

Ngày 08/12/2026 theo giờ địa phương, 07/12/2026 UTC. Lượt này tiếp nối kết quả vòng đầu tại các mục 1–9. Đã kiểm độc lập live GCP, SQL catalog, smoke qua URL chính và một lần restore local từ đúng export. Handoff mục 0.4, kế hoạch mục 9 và các file remediation là bằng chứng của người triển khai. Kết quả harness của họ còn được đối chiếu với Cloud Logging. [Handoff](SCHOLARLENS_GCP_DEV_OPS01_CODEX_HANDOFF.md#04-hạn-chế-và-điểm-cần-bạn-lưu-ý) · [Deployment plan](SCHOLARLENS_GCP_DEV_OPS01_DEPLOYMENT_PLAN.md) · [Runbook](../SCHOLARLENS_GCP_OPERATIONS_RUNBOOK.md) · [Checkpoint](SCHOLARLENS_RELEASE_READINESS_CHECKPOINT.md)

| Phạm vi | Verdict |
|---|---|
| B1 — workload isolation | **CLOSED.** Các runtime synthetic đã mất đường lấy credential DB chính, approver, migrator và model thật. SQL catalog xác nhận L1 chỉ còn CONNECT/TEMP và USAGE schema public. |
| B2 — exact export recovery | **CLOSED.** Restore local độc lập của generation `1796655616724172` đạt đầy đủ kiểm tra. |
| F6 / OPS-01 | **CLOSED** trong phạm vi GCP dev synthetic. Rollback service và forward recovery DB có bằng chứng phù hợp. |
| GCP synthetic application | **PASS WITH LIMITATIONS.** Regression độc lập trên revision 60000 đạt trong phạm vi phép thử không dùng quota Chat. Hai lượt full harness 31/31 thuộc revision kiểm thử 120000, cùng cấu hình runtime ngoài giới hạn ngày. |
| GCP infrastructure | **ACCEPTED WITH LIMITATIONS** trong phạm vi synthetic. |
| Local codebase | **PASS WITH LIMITATIONS** theo Phase 9C, baseline `e50dce2`. |
| Real corpus readiness | **BLOCKED.** INT-01, phần transformation verification của F5 và L1 trước corpus thật. |
| Live model readiness | **BLOCKED.** F3, F4 và phần remote embedding của F5 còn mở. |
| Production readiness | **BLOCKED.** SEC9C-22 và các gate real corpus/live model còn mở. |

### 10.1. Danh tính deployment và B1

Project `scholarlens-dev`, số `799956999127`, region `asia-southeast1`. Git xác nhận nhánh `deploy/gcp-dev-v1.2` ở `09ba982`, kế tiếp `e3e33f1`. Diff có tài liệu, evidence và script GCP. Application tree được track khớp `e50dce2a727238264709f01ae4d14320ada18127`. Hai revision đang phục vụ khai báo đúng full commit. Artifact Registry trả 200 và trả đúng digest cho từng manifest.

| Service | Revision Ready, 100% | Runtime SA | Exact image digest |
|---|---|---|---|
| Web | `scholarlens-web-ops01iso-e50dce2` | `sl-synth-web-run` | `sha256:265e2893ab21507716fd7c37fd045f21d6da890803d106cb55691d27afe2a6a0` |
| API | `scholarlens-api-ops01-e50dce2` | `sl-api-run` | `sha256:a32308642561f173ae4626ab8061ec86e919533f0e1f39c7fa5f5b1df59b1c43` |

Web và API private. Job `scholarlens-synth-functional` chạy bằng `sl-synth-web-run`. Job `scholarlens-synth-elt` chạy bằng `sl-synth-elt-job`. So sánh trực tiếp ba revision Web cho thấy giữa `ops01iso` và `ops01isotest` chỉ có giới hạn ngày 60000/120000 khác nhau. Giữa `ops01iso` và `ops01-e50dce2` cũ chỉ khác service account trong cấu hình runtime. Hai revision cũ nhận 0% traffic, không có tag. Tag trên API vẫn trỏ đúng API đang phục vụ.

- **Bằng chứng quyền hiệu lực.** Evidence Policy Troubleshooter post-cutover có 256/256 quyết định khớp, 11 dòng cho phép. Hai dòng trong số đó là đối chứng credential chính của SA legacy. Tôi đối chiếu các quyết định với live project IAM, hai service policies, policies của 24 secret, 12 job, 7 SA và 5 bucket. Project không có parent hay project-level IAM Deny. Policies không có grant nhóm hoặc public áp dụng cho các SA mới. Không có binding trên bất kỳ SA hay job nào trong inventory cho hai principal này. Hai SA mới không có user-managed keys. Ở project cả hai chỉ có `roles/cloudsql.client`. Web có invoker trên Web/API. Không thấy quyền impersonate/act-as, phát token cho principal khác, chạy hoặc sửa job, cập nhật service, đổi IAM hay thao tác SQL admin. [Troubleshooter post-cutover](gcp_dev_deploy_evidence/ops01_gcp_b1_permcheck_post.json)
- **Credential.** Live bindings của Web chỉ có `synth-web-database-url`, `synth-nextauth-secret`, `synth-api-assertion-key` và `google-client-secret`. Runtime `testIamPermissions` độc lập trong `scholarlens-synth-functional-tqjzf` nhận HTTP 200 cho 24 phép kiểm secret, đúng 4 secret có `versions.access`. Kết quả khớp runtime evidence sau cutover. ELT chỉ có accessor trên `synth-rag-database-url`. Các DSN chính, approver/migrator, mật khẩu bootstrap và hai key LLM đều nằm ngoài quyền của hai synthetic SA. Grant DSN chính của `sl-web-run` và `sl-elt-job`, cùng quyền bucket legacy, vẫn khớp inventory trước B1. [Runtime Web sau cutover](gcp_dev_deploy_evidence/ops01_gcp_b1_runtime_permissions_web_post.json) · [Inventory trước B1](gcp_dev_deploy_evidence/ops01_gcp_b1_inventory_before.json)
- **GCS policy.** Đã đọc bốn CEL binding live và chạy lại `ops01_storage_condition_check.py` trên 35 tên object live, 11 tên biên và các role definitions live. Kết quả **278/278**, trong đó Web có 0 quyền object. ELT có quyền đọc 21 object synthetic hiện hữu và tạo theo 12 đường dẫn synthetic hiện hữu. Các grant create gồm bảy prefix `parsed/<sha256>/` và năm exact key curated. Read thêm prefix RAW synthetic có dấu `/` cuối và hai exact key manifest/allowlist. Test đánh giá đúng các tên giả bên ngoài hoặc sát ranh giới và một tên mới nằm trong prefix parsed được phép. Cả 14 object main/backup đều nằm ngoài grant synthetic. Không có list cấp bucket, delete, quyền rộng giúp vượt điều kiện hay managed-folder binding trong năm bucket được kiểm. Evaluator giới hạn CEL ở các dạng đang dùng và phải được đọc cùng IAM project/resource. Đối chứng `sl-elt-job` lại phát hiện **93 vi phạm**. Đây là phép đánh giá policy, không dùng nội dung object để kiểm quyền. [Evaluator](../../scripts/gcp/ops01_storage_condition_check.py) · [Nguồn đường dẫn từ DB](gcp_dev_deploy_evidence/ops01_gcp_b1_storage_paths.json) · [Đối chứng legacy](gcp_dev_deploy_evidence/ops01_gcp_b1_storage_conditions_control_legacy_elt.json)
- **GCS runtime.** Runtime Web evidence kiểm quyền trên 36 tên object, 5 bucket, 7 SA và 12 job, đều không có quyền được hỏi. ELT có command cố định `sarag-job`. Một execution probe trước đó, `scholarlens-synth-elt-fjhx6`, dùng chính SA mới. Cloud Logging xác nhận `DENY_APPROVAL_BINDING` và exit 2. Theo đường thực thi và evidence audit, probe đã đọc manifest và allowlist, kết nối DB synth rồi dừng trước khi ghi. Quyền đọc có bằng chứng runtime cho hai object đó. Create và phần còn lại của object matrix vẫn dựa vào live IAM và evaluator. Không cần chạy ELT hay tạo thêm workload chỉ để phủ ma trận quyền. [ELT probe và audit](gcp_dev_deploy_evidence/ops01_gcp_b1_elt_probe.json)
- **Main SQL.** Execution chỉ đọc `scholarlens-db-check-78st5` xác nhận RAG main vẫn `0001`. Năm role `sl_synth_*` đều có CONNECT/TEMP và USAGE public, không có CREATE ở DB hoặc namespace ứng dụng, DML trên relation ứng dụng, ownership, membership hay đường qua hàm SECURITY DEFINER. Kiểm tra bổ sung `scholarlens-db-check-jbtzt` xác nhận không có DML cấp cột, SUPERUSER, CREATEROLE, CREATEDB, REPLICATION hay BYPASSRLS. Không đọc row nghiệp vụ từ main. Kết hợp ranh giới IAM, không có đường từ Web/ELT synthetic tới role chính có DML. L1 vẫn cần xử lý trước tích hợp corpus thật. [Catalog vòng triển khai](gcp_dev_deploy_evidence/ops01_gcp_b1_main_acl.json)

### 10.2. Exact export và recovery

Restore độc lập bắt đầu bằng metadata GCS và tải đúng generation chỉ định. File tạm được kiểm bằng cả MD5 và SHA-256 trước khi import. Kết quả lặp lại đúng evidence B2.

| Kiểm tra | Kết quả độc lập |
|---|---|
| Object | `backups/sql/scholarlens_synth-pre-ops01-20261207.sql`, generation `1796655616724172`, 115.775 byte |
| MD5 / SHA-256 | `r/t8GNzypIvrPbm6cAiM5A==` / `a1f1d0db17f10bb479f53881c2c3215c1b70103e32f9d31389b59d93caf14db6` |
| Local import | PostgreSQL 17.12, extension `vector`, `psql -X -q -v ON_ERROR_STOP=1` exit 0, stderr 0 |
| Row counts | 22/22 bảng khớp số dòng COPY. Tất cả bảng ứng dụng đều có COPY block |
| Catalog | 22 bảng, 6 index khai báo riêng ngoài index của constraint, 1 trigger, 63 constraint |
| Pre-OPS-01 checkpoint | Web 4 migration, RAG `0001`, index `dev-synthetic-phase7` có 5 member, 1 run `SUCCEEDED`, 0 reservation mở |

Lần restore đầu của người triển khai thoát code 3 do thiếu role `sl_migrator` ở `ALTER DEFAULT PRIVILEGES FOR ROLE`. Số dòng có thể đã khớp dù restore chưa hoàn tất. Script hiện tạo các role cần thiết dưới dạng `NOLOGIN` và đếm cả constraint inline. Lần kiểm độc lập dùng container PostgreSQL local tên riêng và file SQL tạm, sau đó dọn cả hai. [Script restore](gcp_dev_deploy_evidence/ops01_b2_export_restore.py) · [Evidence thành công](gcp_dev_deploy_evidence/ops01_gcp_b2_export_restore.json) · [Lần đầu lỗi](gcp_dev_deploy_evidence/ops01_gcp_b2_export_restore_attempt1_role_missing.json) · [Pre-OPS-01 checkpoint](gcp_dev_deploy_evidence/ops01_gcp_f6_pre_dbcheck.json)

Backup on-demand `1796655219727` vẫn `SUCCESSFUL`. Hai revision `pf-1b62122` vẫn Ready, cùng SA và secret refs như inventory trước B1. Web giữ `web-database-url:1`, `nextauth-secret:1`, `google-client-secret:3`. API health-only không mount DSN hay key. Hai manifest rollback vẫn trả 200 với digest đầy đủ ghi tại mục 6. `Restore-Default` vẫn trỏ đúng cặp duy nhất này. Khôi phục DB synthetic là forward recovery từ export sang DB mới, reconcile dữ liệu sau backup và chạy lại migration, credential hiện hành cùng seal trước khi phục vụ. Không chuyển traffic hoặc restore GCP để thử. [Runbook recovery](../SCHOLARLENS_GCP_OPERATIONS_RUNBOOK.md#3-môi-trường-synthetic-triển-khai-kiểm-thử-rollback) · [Rollback command](../../scripts/gcp/scholarlens-synthetic.ps1)

### 10.3. Regression trên traffic hiện hành

- **Quota và full harness.** DB xác định ngày UTC là `2026-12-07`, đã dùng **92.344/60.000**, reserved/inflight đều 0. Vì vậy không chạy `Invoke-SynthFunctional -Rag` trên revision 60000. Hai lần full harness của người triển khai, `x2g89` trước cutover và `fgtvw` sau cutover, đều có **31/31** check pass trong Cloud Logging. Hai lượt đó dùng `ops01isotest` với ngoại lệ 120000 do owner phê duyệt. Focused smoke không đặt lại quota, không đổi traffic và không gửi câu hỏi qua `/api/chat`. [Budget ledger](gcp_dev_deploy_evidence/ops01_gcp_b1_budget_ledger.txt) · [Pre-cutover](gcp_dev_deploy_evidence/ops01_gcp_b1_harness_pre_cutover.log) · [Post-cutover](gcp_dev_deploy_evidence/ops01_gcp_b1_harness_post_cutover.log)
- **UI và synthetic retrieval.** Playwright đi từ Khám phá đến chi tiết Aurora và mở Chat với scope `SYN-EX-AURORA / SYN-CY-AURORA-2027`. Qua URL chính, BFF `/api/ask` trả ba ANSWER test-double, gồm hạn Meridian 20/01/2027 và câu có cả nguồn Aurora/Lantern. Bốn ca kiểm Ask xác nhận label `TEST_DOUBLE`, locator HTML và capture ref khi có nguồn, từ chối nguồn pending. Guest/tampered session trả 401, CSRF 403, oversized body 413. Các request log xác nhận Web `ops01iso` và API `ops01`. Những ca này chạy qua extractive test-double, không đi qua dispatch/settlement của Chat.
- **Health và private.** Execution `scholarlens-synth-functional-hqfm6` kiểm Web/API health có IAM trả 200, anonymous Web/API trả 403, API thiếu BFF assertion trả 401 và hai URL tag Web đã gỡ trả 404. Probe đầu `tqjzf` có 11/13 assertion đạt. Hai assertion health API dùng nhầm `/healthz`, endpoint dự kiến cho local. Phép kiểm lại dùng `/health` theo runbook Cloud Run. Probe Playwright cũng đã hiệu chỉnh selector để dựa vào composer và scope của màn hình Chat landing.
- **Seal và runtime provenance.** Ledger synthetic `0001`–`0008` khớp SHA-256 của baseline. Index `dev-synthetic-v2-e50dce2` vẫn SEALED với 5 member. Binding `26c7980ad71c75713c0bbea508b29c22993f7ebb8af2648cff24cd1037e1d07a`, member digest `64dd797ea1a8d6b5f4a54c4180091c20a9fb560ecdb1a054ea88a0e4fe6118ae` và content digest `1a52dc34b86501ef8fbe78adc8beabf3714fb69d8211ff4a0957003bc23d6f81` khớp mục 4. Tính lại từ live binding/member được `dev-synthetic-v2-e50dce2@218d8507dbecb9990104ba4ba06936e6cbd7d51dc6d9e5c5466c95b5a5b752ad`, đúng full `index_ref` từng đọc trực tiếp từ assistant metadata trong vòng đầu. Ở vòng này, execution `scholarlens-synth-functional-vjvw9` qua `GET /api/threads/:id` và BFF → API `/api/v1/provenance` xác nhận ba ca. Thread synthetic tạm hiển thị citation khi exact index ref và document hợp lệ. Nó ẩn cả nội dung và nguồn khi digest sai hoặc document chưa được admit. Contract BFF chỉ hiện câu trả lời khi `index_ref` API trả về trùng khớp. Public response không phơi trường nội bộ. Đây là kiểm provenance trên revision hiện tại qua history, không phải metadata của một lượt generation Chat mới. Hai user canary và thread/message do smoke tạo đã được dọn.
- **Gate fail closed.** Cả `gemini-api-key:1` và `openai-api-key:1` vẫn DISABLED. Không tìm thấy ref tới hai key trong 18 revision và 12 job. API dùng `test-double`, pipeline `smoke-hashing`, và không cấu hình cờ cho remote embedding hoặc publication index thật. Synthetic Ask xác nhận pipeline fingerprint `d18bb8e48d5b4c85701b5dab7126ae888f0a8fe556dbd5f453d2c3d022b398a1`. F3, F4, F5, INT-01, SEC9C-22 vẫn mở.

### 10.4. Giới hạn còn lại

- **NON-BLOCKING LIMITATION — L1.** Main CONNECT/TEMP qua PUBLIC vẫn tồn tại. Năm role synthetic không có quyền đọc hoặc ghi dữ liệu ứng dụng chính theo catalog. Xử lý quyền mặc định trước tích hợp corpus thật.
- **NON-BLOCKING LIMITATION — L2.** Hai file `egress.mjs` và `body.mjs` vẫn thiếu cho operator scripts trong image Web có cùng digest. Shim của harness đã được kiểm và runtime Web bundle phục vụ bình thường. Sửa đóng gói thuộc **BACKLOG**.
- **NON-BLOCKING LIMITATION — ELT runtime coverage.** Chưa có ma trận object-level `testIamPermissions` trực tiếp từ ELT SA. Live conditional policy, đối chứng legacy và hai ca đọc thực tế trong probe đủ để đóng B1. Các prefix/hash đường dẫn là allowlist tĩnh, cần đồng bộ khi thay bộ fixture hoặc chunk output theo runbook.
- **NON-BLOCKING LIMITATION — Quota Chat.** Chưa có full harness độc lập trên revision serving 60000 trong lượt này. Bằng chứng gồm hai lượt 31/31 có cùng cấu hình runtime ngoài budget, cùng các phép thử trực tiếp không tiêu thụ quota trên revision phục vụ. Ngân sách hiện hành và ledger được bảo toàn.
- **NON-BLOCKING LIMITATION — Billing.** Actual spend và alert hiện hành qua CLI vẫn chưa xác minh, theo mục 7. Giữ số liệu dưới dạng estimate.
- **FUTURE GATE.** F3, F4, F5, INT-01, SEC9C-22 nằm ngoài việc đóng OPS-01. Không mở Phase 9D.

Đóng lượt nghiệm thu GCP dev synthetic với `GCP_DEV_ACCEPTED_WITH_LIMITATIONS`. Giữ cấu hình live và recovery artifacts, gồm backup/export và cặp `pf-1b62122`. D8 chỉ là khuyến nghị. Hai revision Web B1 ở 0% có thể được xét cùng các revision cũ trong D8 sau phê duyệt, còn image Web hiện hành phải giữ vì vẫn được tham chiếu. Thay đổi duy nhất trong Git working tree của lượt này là phần bổ sung báo cáo.

