# ScholarLens · Phase 9B: checkpoint sẵn sàng phát hành

28/11/2026 · Repository chính `D:\VSC\Đồ án 2026\ScholarLens-Dev`, branch `deploy/gcp-dev-v1.2` (local, chưa push).

**Trạng thái:** `PHASE9B_CLOSED — CANDIDATE b33e422 — PENDING_OWNER_UI_ACCEPTANCE_AND_INDEPENDENT_REVIEW`

- **Đã làm:** các finding F-01…F-04 đã sửa; F-05 được chấp nhận; F-06 được chấp nhận có điều kiện; G-01, G-02, G-06 đã xử lý (`SCHOLARLENS_PHASE9B_CLOSURE.md`). Phase 9B dừng phát triển.
- **Chưa chốt `SCHOLARLENS_CLEAN_CODEBASE_UI_POLISHED_RELEASE_CANDIDATE`**, vì còn:
  1. owner nghiệm thu UI;
  2. review độc lập (Codex, `CODEX_PHASE9B_INDEPENDENT_REVIEW_HANDOFF.md`);
  3. D1 (worktree r3 chờ owner xử lý `web/.env.local`).
- **Submission:** bản chính thức chưa sinh lại. `ScholarLens-Submission` (`ed3f4fb`) là **SUPERSEDED — DO NOT DISTRIBUTE**.
- Checkpoint này không có nghĩa là production-ready, sẵn sàng cho corpus, hay đã hoàn thành nghiên cứu Adaptive RAG.

## GCP dev: triển khai synthetic OPS-01 (07/12/2026)

**Trạng thái:** **`GCP_DEV_FROZEN_ACCEPTED_WITH_LIMITATIONS`** (07/12/2026). Chỉ phạm vi synthetic; đây không phải phê duyệt real corpus hay production.

**Freeze (07/12, sau nghiệm thu tập trung của Codex: `GCP_DEV_ACCEPTED_WITH_LIMITATIONS` trên `09ba982`).**
- B1, B2 và F6/OPS-01 đã **CLOSED** trong phạm vi synthetic.
- F3, F4, F5, INT-01, SEC9C-22 vẫn mở; real corpus, live model và production vẫn BLOCKED.
- Giới hạn: hai lượt harness 31/31 chạy trên revision kiểm thử ngân sách (120000). Trên revision đang phục vụ (60000), chỉ có các phép thử không tiêu thụ chat budget. Ngoài ra còn L1, L2, ELT runtime coverage và billing.
- Baseline đã chốt, IAM, backup/rollback và khuyến nghị D8 (chưa xóa gì): [`SCHOLARLENS_GCP_DEV_FREEZE.md`](SCHOLARLENS_GCP_DEV_FREEZE.md). Workstream triển khai GCP kết thúc.

**Cập nhật 07/12, 19:30Z: đóng blocker của nghiệm thu độc lập (self-test đạt, chờ Codex focused acceptance).**
- **B1:** web synthetic chuyển sang `scholarlens-web-ops01iso-e50dce2`, chạy bằng SA riêng `sl-synth-web-run`. Job `synth-functional` chạy `sl-synth-web-run`, job `synth-elt` chạy `sl-synth-elt-job`. Hai SA này không đọc được DSN chính, secret approver/migrator, key LLM, và không impersonate được SA nào. Quyền bucket chỉ theo đúng đường dẫn synthetic. Bằng chứng gồm Policy Troubleshooter, policy evaluator object-level, runtime `testIamPermissions`, ELT probe và catalog SQL. Harness 31/31 trước và sau cutover, chạy trên revision kiểm thử ngân sách. Tag web của SA legacy đã gỡ.
- **B2:** đã import đúng export generation `1796655616724172` vào container local: exit 0, 22/22 bảng khớp số dòng.
- **Ngoại lệ kiểm thử (owner duyệt):** giới hạn ngân sách chat được tạm nâng lên 120000 trên một revision riêng, chỉ trong hai lượt harness. Revision phục vụ cuối dùng lại 60000. Không sửa sổ token.
- **Chi tiết:** kế hoạch triển khai mục 9; handoff mục 0.

| Mục | Giá trị |
|---|---|
| Code đang chạy | Accepted baseline **`e50dce2`**, không sửa application source. Commit triển khai (script và docs) là commit ghi trong handoff |
| Traffic (100 %) | `scholarlens-web-ops01iso-e50dce2` (`web@sha256:265e2893…`, SA `sl-synth-web-run`, từ B1), `scholarlens-api-ops01-e50dce2` (`api@sha256:a3230864…`). Cả hai private |
| DB synth | RAG `0001`–`0008`, index `dev-synthetic-v2-e50dce2` SEALED (`identity.ok`), approval do `sl_synth_approver` ghi. DB chính vẫn ở `0001`, không bị chạm tới |
| Kiểm thử | Harness 31/31 trên tag trước cutover và 31/31 qua URL chính sau cutover; xoay credential reader: v1 bị từ chối, v2 đăng nhập được |
| Recovery | Rollback về cặp `pf-1b62122` (`Restore-Default`, đã kiểm cặp này vẫn sống); backup on-demand `1796655219727`; export synth đã thử import |
| Gate | F6/OPS-01: đã triển khai, B1/B2 đã sửa, **chờ Codex focused acceptance** (chưa CLOSED). F3, F4, F5, INT-01, SEC9C-22 không đổi; version của hai key LLM đã disable |
| Hạn chế mới | Image web `e50dce2` thiếu `egress.mjs`/`body.mjs` cho script operator; harness chạy qua shim (sửa gốc cần owner duyệt) |
| Chi tiết | `SCHOLARLENS_GCP_DEV_OPS01_DEPLOYMENT_PLAN.md` (kết quả F0–F13), `SCHOLARLENS_GCP_DEV_OPS01_CODEX_HANDOFF.md` |

## Phase 9C: đóng local và bàn giao (07/12/2026)

**Trạng thái:** `PHASE9C_LOCAL_ACCEPTED_WITH_LIMITATIONS`. Phase 9C kết thúc trong phạm vi local. Không mở Phase 9D.

| Mục | Giá trị |
|---|---|
| Baseline code local được chấp nhận | **`e50dce2`** (`e50dce2a727238264709f01ae4d14320ada18127`) |
| Tài liệu | `1fd4a05` (tự kiểm vòng 6) và commit freeze này |
| Review độc lập (Codex vòng 6) | Local codebase **`PASS_WITH_LIMITATIONS`**; F1-D **`CLOSED`**; F2 **`CLOSED`**; real corpus integration **`BLOCKED`**; deployment **`BLOCKED`** (`SCHOLARLENS_PHASE9C_FOCUSED_CODEX_REVIEW.md`, mục "Vòng 6") |
| Bằng chứng độc lập | Python 619, focused 47, sanitized 11/11, Web unit 238, E2E 63, harness ingestion run 23/23, 24/24 kết quả khớp archive, 19 ca từ chối không để lại trạng thái dở dang; retrieval parity, số câu SQL và số mock provider call không đổi |
| Bằng chứng kế thừa | Các kết quả seal sai trên baseline `5506d65` lấy từ archive của người thực hiện; Codex không chạy lại |
| Chi tiết | `SCHOLARLENS_PHASE9C_FOCUSED_CLOSURE.md`, mục "Đóng Phase 9C": kết luận, bảng evidence độc lập/kế thừa, gate còn mở, OPS-01 hợp nhất |
| Backup | `D:\VSC\ScholarLens-Backup-20261125`: bundle full và các bundle tăng dần đến commit freeze, đã thử khôi phục (`RESTORE.md`) |

**Gate còn mở, không đóng trong lượt freeze:** F3, F4, F5 (gồm transformation verification, cùng INT-01), F6/OPS-01, INT-01, SEC9C-22. OPS-01 gồm 9 bước: migration `0002`–`0008`; role bootstrap và authority duyệt độc lập; credential approver riêng; xử lý stale `RUNNING` run; xác minh configured store; rebuild bằng index ID mới; xác minh danh tính index đang phục vụ; deploy Web/API theo cặp; rehearsal rollback hoặc forward recovery. Chưa triển khai bước nào tại thời điểm freeze. (Cập nhật 07/12: đã triển khai trên GCP dev, phạm vi synthetic; xem mục "GCP dev: triển khai synthetic OPS-01".)

### Bàn giao cho giai đoạn tiếp theo

Chỉ tổng hợp từ tài liệu và bằng chứng hiện có. Không mục nào dưới đây được đánh dấu là đạt.

| Việc | Hiện trạng | Cần gì để tiến tiếp | Nguồn |
|---|---|---|---|
| Owner nghiệm thu UI | Chưa nghiệm thu (UI vòng 2) | Owner duyệt thiết kế | UI report §7.3; mục Phase 9B ở trên |
| Chính sách history | Đề xuất "ẩn, không xoá", và bỏ câu trả lời RAG khỏi prompt của direct provider; đã cài và test, chưa được owner duyệt | Owner chọn ẩn hay xoá và chốt thời gian lưu giữ | Closure, "Rủi ro còn lại / F2"; Codex SEC9C-22 |
| D1 | Worktree `scholarship-adaptive-rag-r3` chưa gỡ | Owner xử lý `web/.env.local` | Mục Phase 9B ở trên |
| Đóng gói Submission | `ScholarLens-Submission` (`ed3f4fb`) **SUPERSEDED — DO NOT DISTRIBUTE**; script `make-submission.ps1` đã có, gói thử đạt môi trường sạch | Sau khi owner nghiệm thu UI và phê duyệt: chạy script với commit đã nghiệm thu; owner quyết định có kèm snapshot HUST và project ID trong tài liệu hay không | Mục "Submission Candidate" bên dưới |
| Corpus và Golden Dataset | Corpus thật, Golden Dataset và QREL không nằm trong repo này; manifest HUST PENDING; không đụng tới trong Phase 9C | Workstream dataset hoàn thiện; owner phê duyệt manifest và admission | Kiến trúc §7; checkpoint trước tích hợp corpus |
| Tương thích artifact sanitized thật | 11/11 case sanitized là fixture synthetic. Corpus thật chỉ được duyệt từ namespace `sanitized-strict/` hoặc `sanitized-extended/`; import sanitized JSON giữ lineage và locator. Chưa thử với artifact thật | Artifact thật đặt đúng namespace, allowlist v2 do owner ký, `approve-seal`, ELT trên môi trường được phép; kiểm `raw_uri` đúng object key đã ký | Kiến trúc §7 |
| Yêu cầu INT-01 | `BLOCKED`, workstream dataset. 28 lỗi gold pilot (untracked) là số liệu handoff, chưa chạy lại | Cập nhật contract sang allowlist v2 có signed binding, chữ ký mới của `ensure_index`, sealed lifecycle của `run_elt`; approval của authority độc lập trước seal; seal cần run `RUNNING` của đúng index (`0008`). Chạy lại ít nhất 28 ca với fixture mới và derivative profile được duyệt. Transformation verification (F5) | Codex rereview, dòng INT-01; closure vòng 3–6 |
| Nghiên cứu và đánh giá Adaptive RAG | Chất lượng RAG chưa được đánh giá. Live LLM `BLOCKED` (Gemini chờ RPM/TPM/RPD; OpenAI chờ Project ID và spend limit). Embedding cloud chặn cho tới khi triển khai kiến trúc §9 và owner chọn model. Hai stack retrieval cùng tồn tại, việc gộp đã hoãn | Golden Dataset và QREL sẵn sàng; F3 trước outbound, F4 trước live generation; owner cung cấp thông số provider và chọn embedding model | Checkpoint trước tích hợp corpus §5–6; kiến trúc §9 |

## Phase 9C: focused closure F1/F2 (03/12/2026)

**Trạng thái:** `PHASE9C_LOCAL_ACCEPTED_WITH_LIMITATIONS` (trước đó `PHASE9C_LOCAL_BLOCKERS_FIXED_PENDING_REREVIEW`). Commit code được chấp nhận là **`e50dce2`** (vòng 6, 07/12/2026, thay `5506d65`; trước đó `349acb9`, `2dd8b0b`, `2681071`, `75c63e3`, `ce1984b`).

- **Vòng 6:**
  - **F1-D, ingestion run binding:** Codex vòng 5 xác nhận exact object key đạt và F2 vẫn `CLOSED`. Còn hai điểm (Medium): seal không ràng buộc run với index và cấu hình đã duyệt, và tập member rỗng seal được mà không cần run hợp lệ. Trên `5506d65`, run của index khác, run của cấu hình khác, run đã kết thúc, run bị ELT sửa, và seal tập rỗng không có run đều seal được.
  - **Sửa:** migration `0008`. Mọi seal, kể cả tập rỗng, cần một run `RUNNING` của đúng index, đúng manifest và cấu hình đã duyệt; nếu không thì `DENY_APPROVAL_RUN`. Run được khóa trước mọi bước kiểm. Định danh của run bất biến và run kết thúc đúng một lần. Trên `e50dce2`, mọi ca đều bị từ chối; đường hợp lệ, retry và exact object key vẫn đạt.
  - **Kiểm thử:** Python 619 (47 focused), 11/11 case sanitized trên PostgreSQL với kết quả giống baseline, web 238, e2e 63. Parity, số câu SQL và provider call giữ nguyên.
  - **OPS-01:** migrate `0002`–`0008`. Đánh dấu `FAILED` các run `RUNNING` còn sót trước cutover. Seal thủ công phải truyền run `RUNNING` của chính index. Giới hạn local store root vẫn thuộc OPS-01. Chưa triển khai.
  - **Kết quả Codex vòng 6:** local codebase `PASS_WITH_LIMITATIONS`; F1-D và F2 `CLOSED`. Xem mục "Phase 9C: đóng local và bàn giao" ở trên.

- **Vòng 5:**
  - **F1-D, exact object key:** Codex vòng 4 còn đúng một điểm (Medium): `0006` chỉ so đuôi `raw_uri`. Trên `349acb9`, 6 biến thể thêm prefix hoặc segment trước key (local và `gs://`) đều seal được. Migration `0007` lấy store root từ run đã đọc manifest đã ký và yêu cầu `raw_uri = root/key đã duyệt` chính xác. Trên `5506d65`, mọi biến thể đều bị từ chối, còn vị trí đúng vẫn seal, cả với store local lẫn adapter GCS mock.
  - **Kiểm thử:** Python 615 (43 focused), 11/11 case sanitized trên PostgreSQL với kết quả giống baseline, web 238, e2e 63. Parity, số câu SQL và provider call giữ nguyên.
  - **OPS-01:** migrate `0002`–`0007`. Rehearsal kiểm `manifest_uri` và `raw_uri` của index mới nằm dưới raw store đã cấu hình. Chưa triển khai.
  - **Kết quả Codex vòng 5:** `CHANGES_REQUIRED`; exact object key đạt, còn ràng buộc ingestion run (xử lý ở vòng 6).

- **Vòng 4:**
  - **F1-D:** Codex vòng 3 xác nhận F2 CLOSED và còn một blocker High: approval chỉ ràng buộc một chuỗi digest. Migration `0006` lưu những gì authority đã xác minh (binding, cấu hình, embedding profile, metadata từng tài liệu). `seal_index` đối chiếu chúng với dữ liệu thật của index, member và row document sau khi khóa. Trên `2dd8b0b`, 9/9 biến thể giả mạo đều seal được; trên `349acb9` đều bị từ chối.
  - **Kiểm thử:** Python 613 (41 focused), 11/11 case sanitized trên PostgreSQL với hai role thật, web 238, e2e 63. Parity, số câu SQL và provider call giữ nguyên.
  - **OPS-01:** thêm migration `0006`; ký lại approval ghi trước đó; rehearsal với index ID mới, xác minh API phục vụ đúng index đã được duyệt, kiểm cấu hình trỏ nhầm, deployment Web/API theo cặp và rollback. Chưa triển khai.

- **Vòng 3:**
  - **F1-A:** seal cần bản ghi của authority độc lập (`sarag-job approve-seal`, role approver riêng, migration `0005`). DB kiểm lại cửa sổ hiệu lực và phạm vi tài liệu lúc seal; credential ELT không ghi được bản ghi đó.
  - **F2-C:** provenance của tập rỗng vẫn gắn với index.
  - **Kiểm thử:** Python 606, web 238, e2e 63. Parity và số câu SQL giữ nguyên.
  - **OPS-01:** cần thêm role approver và bước `approve-seal` khi cutover. Script GCP chưa sửa.

- **F1:**
  - Vòng 1: nội dung được phục vụ của index đã seal giờ bất biến trong DB (migration `0003`); có content digest; role ELT không còn là chủ bảng.
  - Vòng 2 (F1-A): migration `0004` ràng buộc lifecycle tại ranh giới DB. Index mới luôn khởi đầu ở `BUILDING`; trigger seal tự khóa và kiểm. Role runtime mất quyền ghi trực tiếp, chỉ còn các hàm SECURITY DEFINER.
- **F2:**
  - Vòng 1: điểm quyết định response kiểm toàn bộ evidence đã dispatch cùng phụ thuộc history; BFF lưu provenance và ẩn câu trả lời đã lưu khi nguồn bị thu hồi.
  - Vòng 2 (F2-A, F2-B): một contract chung với các giới hạn tách riêng; provenance gắn index; một câu SQL quyết định cho evidence và history; kiểm thread theo batch.
- **Kiểm thử vòng 2:**
  - Python 590, web 236, e2e 62.
  - Parity giữ nguyên.
  - Số câu SQL: `answer` có history giảm 7 → 5.
- **Tái hiện:** các probe FAIL của Codex đều tái hiện được trên `75c63e3` và đạt trên `2681071`.
- **Tài liệu:** `SCHOLARLENS_PHASE9C_FOCUSED_CLOSURE.md`, `CODEX_PHASE9C_FOCUSED_REREVIEW_HANDOFF.md`.
- **Gate còn mở:** F3–F6, INT-01, SEC9C-22. Chính sách hiển thị history chờ owner.

## Phase 9C: remediation cuối (02/12/2026)

**Trạng thái:** `PHASE9C_REMEDIATED_PENDING_INDEPENDENT_REREVIEW`. Commit candidate code là **`ce1984b`** (thay `c64193f`).

- Review độc lập 01/12 trả `CHANGES_REQUIRED` (C1–C7). Lượt này đóng C1–C7 và RLS-01 bằng mã và test hồi quy (`SCHOLARLENS_PHASE9C_REMEDIATION_REPORT.md`, `PHASE9C_REMEDIATION_TEST_RESULTS.json`).
- **Kiểm thử:**
  - Python 572 pass; web 226 + e2e 58;
  - 11/11 case sanitized;
  - UI survey 76/76;
  - hai gói thử có checksum giống nhau.
- **Thay đổi khi vận hành, phải làm trước bất kỳ lần deploy nào:**
  - áp migration `0002`;
  - tạo role và secret replay (`SARAG_REPLAY_DATABASE_URL`);
  - ký allowlist v2 và build lại index synthetic (index hiện tại thành LEGACY);
  - publication approval dùng dạng `<index>@<identity>`;
  - deploy API và web cùng nhau.
- **Tiếp theo:** Codex re-review (`CODEX_PHASE9C_FINAL_REREVIEW_HANDOFF.md`). Owner nghiệm thu UI, D1 và Submission chính thức vẫn chờ. SEC9C-22 vẫn BLOCKED.

## Phase 9C: bảo mật & an toàn AI (01/12/2026)

**Trạng thái:** `PHASE9C_SECURITY_CANDIDATE c64193f — SELF-TESTED — PENDING_CODEX_INDEPENDENT_REVIEW`. Bản này thay thế `b33e422` làm commit candidate code.

- **SEC9C-00…22:** đã đối chiếu với mã nguồn. Sửa 9 phát hiện (2 High, 3 Medium, 4 Low); không còn finding nghiêm trọng đã xác nhận mà chưa xử lý trong phạm vi release. SEC9C-22 vẫn BLOCKED (chờ owner).
- **Thay đổi khi vận hành:**
  - ELT cần allowlist do owner ký (`--allowlist`, `SARAG_ELT_TRUSTED_KEYS`);
  - embedding từ xa cần `SARAG_REMOTE_EMBEDDING_APPROVED=1`;
  - index có corpus không synthetic cần `SARAG_RAG_PUBLICATION_APPROVED_INDEX`.
- **Kiểm thử:** Python 505 pass, 0 skip; web 214 + e2e 58/58; pip-audit và npm audit 0; gitleaks chỉ có false positive.
- **Tài liệu:** `SCHOLARLENS_PHASE9C_SECURITY_REPORT.md`, `PHASE9C_SECURITY_TEST_RESULTS.json`, `CODEX_PHASE9C_SECURITY_REVIEW_HANDOFF.md`.
- **Vẫn còn từ Phase 9B:** owner nghiệm thu UI; review độc lập (có thể gộp `b5107bf..c64193f`); D1; Submission chính thức chưa sinh lại.

## Đóng Phase 9B (28/11/2026)

| Commit | Nội dung |
|---|---|
| `e3a70a0` | Bản ghi self-review của `0ba3d59` |
| `96e340d` | F-01 "Chương trình tham chiếu"; F-02 xác minh chế độ generation giữa BFF và FastAPI; F-03; F-04; G-01; G-02; G-06 |
| `eab86fa`, `09bdd42` | Bộ quét dư lượng của gói: bỏ qua file nhị phân, khai báo fixture |
| `b33e422` | **Commit candidate:** bố cục dòng phạm vi trên mobile và khi mở panel phạm vi |
| (commit tài liệu sau đó) | Đóng finding, kết quả kiểm thử, checklist, gói review, bàn giao Codex |

**Kiểm thử cuối:**
- **Dev:**
  - Python 450 pass, 0 skip (có PostgreSQL tạm);
  - web unit 208; e2e 58/58, 0 skip;
  - harness RAG 31/31;
  - khảo sát UI 76 lần chụp, mọi chỉ số bằng 0.
- **Gói thử từ `b33e422`:**
  - tái lập được; môi trường sạch đạt;
  - gitleaks: chỉ có false positive.

Chi tiết: `PHASE9B_REVIEW_TEST_RESULTS.json`, `SUBMISSION_SECURITY_CHECKLIST.md`.

## Lịch sử trước khi đóng (đến `0ba3d59`)

| Commit | Nội dung |
|---|---|
| `dea77e8` | Inventory workspace; báo cáo và evidence GCP vào Git |
| `7f15657` | Xóa dead code; sửa hygiene gate (lỗi có sẵn từ `c5214be`); `.env.example` đầy đủ |
| `3eee18b` | UI vòng 1: câu chữ luồng dữ liệu theo backend; nguồn trích dẫn gọn; nhãn tiếng Việt; WCAG 2.4.11 |
| `0a12ec1` | Hiệu năng: link sâu không còn nháy màn mặc định (CLS 0,0825 → 0,0007) |
| `4b66cbb`, `ed3f4fb` | README; script Submission bản đầu |
| `66406d1` | Báo cáo Phase 9B vòng 1 |
| `1af7469` | UI vòng 2 (A1–A5) |
| `6dc5cd1`, `574e6d2`, `0f8156a` | Đóng gói Submission không có snapshot HUST và dữ liệu cá nhân; script GCP tham số hóa |
| (commit này) | Báo cáo vòng 2, gói review, checkpoint |

## Tiêu chí nghiệm thu

| Nhóm | Tiêu chí | Trạng thái | Bằng chứng |
|---|---|---|---|
| Workspace | Tối đa 3 folder code | **CHƯA**: `ScholarLens-Dev`, `scholarship-adaptive-rag` (workstream dataset), `scholarship-adaptive-rag-r3` (chờ D1), `ScholarLens-Submission` (sinh tự động) | `SCHOLARLENS_WORKSPACE_INVENTORY.md` |
| | Một repository; không mất commit hay dữ liệu; backup khôi phục được | **ĐẠT**; backup bổ sung các commit Phase 9B mới (bundle tăng dần, đã thử khôi phục) | Inventory §Backup bổ sung |
| Mã nguồn | Cấu trúc, dead code, cấu hình, tài liệu | **ĐẠT** | `SCHOLARLENS_CODEBASE_REFINEMENT_REPORT.md` |
| UI/UX | Vòng 1 và vòng 2 cùng ảnh before/after | **ĐẠT** | UI report §3–4, §7 |
| | Không control bị che, không focus bị che, không tràn ngang (tự động, 76 lần chụp) | **ĐẠT**: 0 / 0 / 0; axe 0 | UI report §7.2 |
| | Owner nghiệm thu thiết kế | **CHƯA** | UI report §7.3 |
| Hiệu năng | Số liệu trước/sau; không giảm ổn định | **ĐẠT** (vòng 2 không đổi đường tải trang) | `SCHOLARLENS_PERFORMANCE_BEFORE_AFTER.md` |
| Submission | Script tạo gói sạch: không có snapshot HUST chưa duyệt, không có email, số project hay đường dẫn local; tái lập được | **ĐẠT** (gói thử từ `0f8156a`, đã kiểm trong môi trường sạch). Bản chính thức: **chưa sinh lại** | Mục dưới |
| Review | Một vòng review độc lập | **CHƯA CHẠY**: gói đã cập nhật cho `b5107bf..HEAD` | `SCHOLARLENS_PHASE9B_REVIEW_PACKAGE.md` |

## Submission Candidate

**Thay đổi so với bản `ed3f4fb`:**
- **Snapshot HUST:** mặc định không đưa vào gói, vì manifest vẫn PENDING. Gói dùng hồ sơ fixture `dev-synthetic`, chuyển bằng chính `select-content-profile.mjs`. Hồ sơ này bị từ chối trong deploy build, nên không vượt publication gate. Snapshot gốc trong Dev không đổi.
- **Dữ liệu cá nhân và máy local:** địa chỉ Gmail, số project GCP và đường dẫn máy local được thay bằng placeholder. Nếu còn sót, hoặc còn giá trị thật của `config.local.ps1`, script dừng.
- **Script GCP:** đọc tài khoản, project, số project và OAuth client ID từ `scripts/gcp/config.local.ps1` (git-ignored; đã tạo sẵn ở máy này với giá trị hiện tại) hoặc từ biến môi trường.
- **Test:** `npm run test:fixture` chạy các test web không cần snapshot HUST. Các test web và Python cần snapshot HUST tự skip khi vắng snapshot; trong Dev chúng vẫn chạy.

**Gói thử (thư mục tạm, đã xóa sau khi kiểm):** commit `0f8156a`, 287 file.
- Checksum 0 lệch; không còn email, số project hay đường dẫn local.
- pytest 424 pass, 19 skip.
- `test:fixture` 152 pass, 7 skip.
- `tsc` sạch; build synthetic đạt.
- Synthetic trong deploy build bị từ chối.
- Smoke web và API đạt.

**Bản chính thức (`ScholarLens-Submission`):** vẫn là bản cũ từ `ed3f4fb`, có snapshot HUST và email. **Cần sinh lại** sau khi owner nghiệm thu UI và review xong:

```powershell
pwsh -NoProfile -File scripts/release/make-submission.ps1 -Commit <commit đã nghiệm thu> -Out <thư mục trống>
```

**Owner quyết định:**
- giữ snapshot HUST trong gói (`-IncludeHustSnapshot`) hay không;
- project ID `scholarlens-dev` (tên, không phải secret) vẫn còn trong tài liệu của gói.

## PASS / BLOCKED / chưa kiểm

| PASS | BLOCKED (chờ owner) | Chưa kiểm |
|---|---|---|
| Inventory, backup, hợp nhất D2–D5, backup bổ sung | D1: gỡ worktree r3 (chờ xử lý `web/.env.local`) | Thiết bị di động thật, bàn phím ảo thật, trình đọc màn hình |
| Dọn mã nguồn, hygiene, cấu hình | Nghiệm thu UI vòng 2 (UI report §7.3) | Review độc lập |
| UI vòng 1 và vòng 2; 0 control bị che, axe 0 | Đổi tên repo gốc (workstream dataset đang chạy) | `r3.browser.mjs` (đã sửa câu chữ, không chạy lại) |
| CLS 0,0825 → 0,0007 | Secret ở gốc workspace (D6) | Triển khai Phase 9B lên GCP dev (chưa được phép) |
| Script Submission mới, gói thử đạt môi trường sạch | Sinh lại Submission chính thức (sau UI và review) | LLM thật, corpus thật, đánh giá RAG |

## Môi trường GCP

**Không thay đổi trong Phase 9B.** Traffic vẫn ở `scholarlens-web-pf-1b62122` và `scholarlens-api-pf-1b62122`, cả hai private.

Script GCP đã được tham số hóa nhưng tạo cùng giá trị cũ. Đã kiểm bằng cách dot-source và đọc lại `--account`, `--project`, URL, bucket, Cloud SQL và service account.

Khi triển khai bản Phase 9B sau này, cần đặt `SARAG_RAG_GENERATION_LABEL` đúng với `SARAG_GENERATION_PROVIDER` của API, để câu chữ quyền riêng tư đúng với cấu hình.
