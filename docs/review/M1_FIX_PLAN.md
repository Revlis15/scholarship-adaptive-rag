# Kế hoạch PR "M1-fix (V3.2)" — DRAFT, chưa được phép bắt đầu

- **Trạng thái:** PLAN_ONLY. Chưa có dòng code nào được sửa.
- **Điều kiện bắt đầu** (cần đủ cả hai):
  1. Owner ký duyệt toàn văn V3.2: các dòng trong tab `V32_TECH_DECISIONS_20261028` và `V32_PROPOSAL_REVIEW_20261028` chuyển sang có hiệu lực. Hiện O1 là `TECHNICAL_APPROVAL_CONDITIONAL_NOT_EFFECTIVE`.
  2. Owner cho phép rõ ràng phạm vi code của PR này (M1-FIX: `CONDITIONAL_YES`, "Do not start now"). O8 chỉ cho phép sửa tài liệu.
- **Văn bản V3.1 frozen giữ nguyên**, kể cả ST01, cho tới khi V3.2 được ký (D1).
- **Nền tảng và thứ tự ưu tiên** (khi có điểm lệch, mục đứng trước được ưu tiên):
  1. Quyết định trong `V32_TECH_DECISIONS_20261028`: N1–N7, N2-HOLD, R1–R7, D1–D5, O1–O10, O-11, O-12. Đọc ngày 2026-10-28, kèm D551–D553.
  2. `docs/review/V3_2_AMENDED_CONTRACT.md` bản **r3.1** (SHA-256 `1547e5b1c6c55de7b90019aa1af629f8e960b4b13b78610d6a276848b090e19a`, PROPOSED_NOT_EFFECTIVE; r3.1 = r3 `f1dc5d2b…` + lineage erratum E1, D554).
  3. Đề xuất gốc `docs/review/V3_2_CHANGE_PROPOSAL.md` @ `9bc3c4f`.

  Lịch sử hợp đồng: C1–C11 (§4) đã được giải quyết ở r2 `1ee645b`; O-11/O-12 đưa vào r3 `a0680ca`; erratum lineage E1 (T-R5-a/c, phạm vi breaking của V32-04) đưa vào r3.1. Kế hoạch này đã đồng bộ với r3.1.
- **Nhánh:**
  - `fix/m1-v32` tách từ `feat/m0-m1`; PR riêng, target `feat/m0-m1` (stacked).
  - PR #1 vẫn mở. Chỉ merge PR #1 sau khi R1, R3, R4 đã sửa và kiểm chứng, CI xanh trên đúng commit được review, và đã có review độc lập (PR1-MERGE: HOLD).
- **Ngoài phạm vi:**
  - M2: index, BM25, dense retrieval.
  - PC08 gate (phần thứ hai của R4, thuộc M2).
  - Parser đầy đủ cho bảng không kẻ đường (R3 chỉ yêu cầu fail-closed).
  - Parser cho bảng HTML.
  - Dữ liệu thật, deploy.

## 1. Các quyết định đã chốt áp vào kế hoạch

| Mã | Quyết định của owner (tóm tắt) | Áp vào bước |
|---|---|---|
| D1 | Vòng đời extraction bất biến tách khỏi `QAAssessment` có version. HOLD là kết quả QA. Không có cạnh `HOLD→PARSED`. | 5 |
| D2 | Extraction FAILED → PC07 trả `PARSE_FAILED`. QA HOLD → PC07 trả `QUALITY_HOLD`, kèm finding `CRITICAL_CONTENT_LOSS` khi áp dụng. | 6 |
| D3 | Mở rộng ER24 `IDEMPOTENCY_CONFLICT` sang PC05 cho trường hợp cùng khóa nhưng `request_digest` khác. Digest không gồm trace, attempt hay thời gian. | 4 |
| D4 | Bảng PDF nghi ngờ thì HOLD theo hướng thận trọng, ghi lý do và tọa độ. Đo cả FP và FN; không hứa zero FN. | 8, 10 |
| D5 | CI matrix Ubuntu + Windows; so checksum manifest dẫn xuất giữa hai OS. | 2, 11 |
| O2 | Cùng ID nhưng payload khác (block, chunk hoặc kết quả extraction) là **lỗi toàn vẹn**: ghi incident nội bộ `IMMUTABLE_PAYLOAD_CONFLICT`; ra ngoài là ER25 `INTERNAL_ERROR` đã làm sạch, kèm trace. **Không dùng ER24.** | 2, 4, 6 |
| O3 | ER10 `BUILD_MODE_DENIED` áp cho PC07 khi mode bị cấm hoặc vi phạm chính sách sandbox. `CANDIDATE_BUILD` thiếu `AdmissionRef` đã ký → ER07 `ADMISSION_UNSIGNED`. Lệch scope → `SCOPE_DISALLOWED`. Caller không tự khẳng định mode đặc quyền được. | 7 |
| O4 | ER25 `INTERNAL_ERROR`, HTTP 500 đã làm sạch, chỉ cho lỗi bất ngờ. 44 mã công khai cũ giữ nguyên. | 6 |
| O5 | Hết ngân sách retry do lỗi tạm thời thì **chỉ đợt thực thi hiện tại** kết thúc FAILED (append-only). Được phép requeue có kiểm soát, cùng fingerprint, với attempt mới. **Không** bắt buộc đổi parser version hay config. Không có vòng lặp tự động vô hạn, không ghi đè kết quả thành công. Lỗi xác định (file hỏng, MIME sai, config lạ) không retry cho tới khi đầu vào được sửa. | 3 |
| O6 | `qa_assessment_id` là UUIDv4 cho mỗi sự kiện. Revision tăng nghiêm ngặt theo `(parser_run_id, QA profile)`. Có hash của evidence và khóa idempotent cho lần nộp. Indexability do QA hợp lệ mới nhất quyết định, không phải parse ID. | 5 |
| O7 | SC06 có `raw_sha256` (kiểm khớp SC02) và `request_digest` canonical, lấy từ đầu vào ngữ nghĩa. `parser_run_id` dẫn xuất từ lineage + version + config đã pin (gồm chuẩn hóa). Không dựng migration DB giả. | 2, 4 |
| O9 | Xác minh độc lập qua GitHub App đang bị chặn (App chưa được cấp quyền vào repo). Không ghi "đã xác minh độc lập". | Báo cáo |
| O-11 | Thêm **ER26 `EXTRACTION_NOT_READY`**. PC05 và PC07 trả mã này khi extraction **đã tồn tại** nhưng chưa `EXTRACTED` (`QUEUED`, `RUNNING`, `RETRY_EXHAUSTED`): không có document hay chunk, không tự requeue. Request sai hoặc không tồn tại vẫn là `INPUT_INVALID`. Không dùng mã của attempt tạm thời cuối cùng, cũng không dùng ER25. ER25 chỉ dành cho lỗi nội bộ bất thường. V3.2 có **46** mã công khai. | 3, 4, 6 |
| O-12 | Requeue: operator không đủ quyền → `AUTH_DENIED` (ER02), kiểm quyền **trước** khi tiết lộ trạng thái. Có quyền nhưng sai trạng thái (`EXTRACTED`, `FAILED`, `QUEUED`, `RUNNING`) hoặc `requeue_ref` thiếu/sai → `INPUT_INVALID`. Không làm thay đổi extraction hay batch. | 3 |

## 2. Thứ tự commit (mỗi bước có test riêng và CI phải xanh)

| # | Bước | V32 / quyết định | Thay đổi chính | Lý do đứng ở thứ tự này |
|---|---|---|---|---|
| 1 | Chuẩn hóa NFC, version nằm trong config | V32-12 / R5 | Khối `text_normalization{form:"NFC", normalizer_version, unicode_version}` đưa vào `parser_config_hash` của mọi adapter. **Không** có trường version chuẩn hóa riêng, **không** tăng `schema_version`. Áp NFC sau khi kiểm SHA và magic, trước `clean_sha256`, `block_id`, danh tính chunk và mọi bước tokenize. Raw bytes và locator vật lý giữ nguyên. **Ràng buộc triển khai cho T-R5-a:** `clean_sha256` chỉ băm nội dung đã chuẩn hóa và cấu trúc (kind, text NFC, section path, table context, vị trí vật lý), **không** băm trường provenance gắn với raw như `HtmlLocator.capture_ref`. Code M1 hiện tại băm cả locator, gồm `capture_ref = sha256:<raw>` (`parsing.py:200`). Đã kiểm ngày 2026-10-28: cùng text HTML nhưng khác bytes raw thì `clean_sha256` khác nhau. Provenance raw vẫn nằm trong `parser_run_id` → `block_id` và trong locator của block. | Làm đổi mọi hash dẫn xuất, nên làm trước để hash expected chỉ cập nhật một lần. |
| 2 | Danh tính extraction xác định | V32-02, 04 / R1, O2, O7, D5 | `parser_run_id: SHA256Hex = SHA256(canonical_json{schema_version, source_variant_id, raw_sha256, parser_id, parser_version, parser_config_hash})`; tên trường giữ nguyên, chuẩn hóa nằm sẵn trong `parser_config_hash`. SC06 có thêm `raw_sha256` (kiểm khớp artifact SC02) và `request_digest`. `block_id` băm theo `parser_run_id`, không có UUID nào trong đầu vào. Repository từ chối khi cùng ID mà payload khác: incident nội bộ `IMMUTABLE_PAYLOAD_CONFLICT`, bên ngoài `INTERNAL_ERROR`. | Blocker trước merge. Bước 3 đến 9 phụ thuộc bước này. |
| 3 | **SC33** ParserAttempt và đợt thực thi | V32-03 / R7, O5, O-12 | `ParserAttempt{execution_attempt_id:UUIDv4, execution_batch_id:UUIDv4, batch_no, parser_run_id, attempt_no, attempt_state, batch_state, error_code?, error_class?, requeue_ref?}`; `requeue_ref` bắt buộc khi `batch_no>1`; mỗi `parser_run_id` có tối đa 1 batch RUNNING. Một **đợt thực thi** (batch) gồm các attempt có retry tự động trong giới hạn, có backoff. Hết ngân sách do lỗi tạm thời: **batch** kết thúc `FAILED` (append-only); extraction logic **không** thành FAILED mà sang `RETRY_EXHAUSTED`. Requeue có kiểm soát (thao tác rõ ràng của operator, có `requeue_ref`) tạo batch mới, cùng `parser_run_id`, attempt mới. Không tự requeue. Lỗi `DETERMINISTIC` (file hỏng, MIME sai, config lạ) → extraction `FAILED`, không được requeue cho tới khi đầu vào đổi (tức fingerprint mới). Lệnh requeue (O-12): không đủ quyền → `AUTH_DENIED`, kiểm trước khi lộ trạng thái; có quyền nhưng sai trạng thái hoặc `requeue_ref` thiếu/sai → `INPUT_INVALID`; không đổi trạng thái. | Cần ID ở bước 2. Mô hình trạng thái ở bước 5. |
| 4 | Idempotency theo request_digest | V32-06 / N3, D3, O2, O7 | `request_digest` = canonical ParseRequest (source_variant_id, artifact_id, sha256, mime, parser_config_hash), không gồm trace, attempt hay thời gian. Cùng `parser_run_id` + cùng digest → dùng lại extraction logic hiện có, không tạo bản trùng: nếu `EXTRACTED` thì trả document bất biến; nếu `QUEUED`/`RUNNING`/`RETRY_EXHAUSTED` thì trả **ER26 `EXTRACTION_NOT_READY`**, không tự requeue (O-11). Cùng `parser_run_id` + **digest khác** → `IDEMPOTENCY_CONFLICT` (ER24). **Payload kết quả khác dưới cùng ID** là lỗi toàn vẹn theo O2 (`INTERNAL_ERROR`), không phải ER24. Có lock nguyên tử (in-memory: một lock; DB sau này: unique constraint). | Cần ID ở bước 2. |
| 5 | Tách extraction khỏi **SC34** QAAssessment | V32-05, 07 / D1, N2-HOLD, N4, O5, O6 | Vòng đời extraction: `QUEUED→RUNNING→EXTRACTED\|FAILED`, cộng `RUNNING→RETRY_EXHAUSTED→QUEUED`; cạnh quay lại chỉ đi được bằng requeue có kiểm soát (O5). `EXTRACTED` và `FAILED` là trạng thái cuối. `QAAssessment{qa_assessment_id:UUIDv4, parser_run_id, qa_profile_id, qa_profile_version, assessment_revision, submission_key, status, findings, permitted_exclusions?, evidence_sha256?, …}` append-only. Revision tăng nghiêm ngặt và duy nhất theo `(parser_run_id, qa_profile_id, qa_profile_version)`. Cùng `submission_key` thì dedup. "Indexable" là trạng thái suy ra: EXTRACTED **và** QA hiệu lực mới nhất là PASS, hoặc WARN mà **mọi** finding WARN đều có `permitted_exclusions`; **WARN thiếu exclusion coi như HOLD**. Review chỉ đổi QA → revision mới, `parser_run_id` và bản ghi extraction giữ nguyên. Nội dung dẫn xuất đổi → fingerprint mới. Có bảng ánh xạ ST01 V3.1 → V3.2 để báo cáo T25. | Phụ thuộc bước 2 và 3. |
| 6 | Mã lỗi | V32-08, 09, 10 / R2, N5–N7, D2, O2, O4, O-11 | Thêm **ER25 `INTERNAL_ERROR`** (500 đã làm sạch, chỉ cho lỗi bất ngờ, gồm cả `IMMUTABLE_PAYLOAD_CONFLICT`; không dùng cho trạng thái chưa sẵn sàng hay lệnh sai) và **ER26 `EXTRACTION_NOT_READY`** (typed nội bộ / HTTP 409 nếu sau này mở ra ngoài). Danh mục công khai: 44 mã V3.1 giữ nguyên, V3.2 có **46**. **PC07:** run không tồn tại hoặc request sai → `INPUT_INVALID`; extraction tồn tại nhưng `QUEUED`/`RUNNING`/`RETRY_EXHAUSTED` → `EXTRACTION_NOT_READY`; extraction FAILED → `PARSE_FAILED`; không indexable → `QUALITY_HOLD` (finding `CRITICAL_CONTENT_LOSS` nằm trong QA khi áp dụng); `CRITICAL_CONTENT_LOSS` **chỉ** là lỗi PC07 khi thiếu sót xảy ra ở giai đoạn chunk (ví dụ ghi chú nằm ngoài allowlist đã resolve). **PC05:** `INPUT_INVALID; CONFIG_MISMATCH; HASH_MISMATCH; PARSER_UNSUPPORTED; PARSE_FAILED; IDEMPOTENCY_CONFLICT; EXTRACTION_NOT_READY`; `CRITICAL_CONTENT_LOSS` **không còn** là lỗi PC05; không có parser dự phòng. CLI bọc mọi lỗi bất ngờ thành envelope đã làm sạch. | Bám vào model của bước 5. |
| 7 | Gate admission ở PC07 | V32-11 / R4, O3 | `ChunkRequest{parser_run_id, config_hash, build_mode, admission_ref?, allowlisted_spans?}`. **CANDIDATE_BUILD:** server tra `admission_ref` sang SC05 `AdmissionDecision` APPROVED, có đủ chữ ký, cùng `source_variant_id`. Allowlist và scope **chỉ** lấy từ admission; caller gửi `allowlisted_spans` → `INPUT_INVALID`. Thiếu hoặc chưa ký → `ADMISSION_UNSIGNED`. Scope hoặc span yêu cầu vượt phạm vi đã duyệt → `SCOPE_DISALLOWED`. **SANDBOX_DEV:** chỉ nguồn `SYNTHETIC_FIXTURE`; ngược lại → `BUILD_MODE_DENIED`. Mọi lỗi đều 0 chunk. Không tin cờ CLI. | Blocker trước merge. PC04 đầy đủ không thuộc M1: dùng stub port, mặc định từ chối. PC08 để M2. |
| 8 | Fail-closed cho bảng PDF nghi ngờ | — / R3, D4 | Cụm dòng có dạng bảng nằm ngoài bảng có kẻ, hoặc marker ghi chú `(n)`/`*` nằm trong PARAGRAPH → finding CRITICAL `UNVERIFIED_TABLE_STRUCTURE` kèm lý do và tọa độ; SC34 HOLD; chuyển sang review thủ công. Thêm tùy chọn `QAProfile.expected_table_count`. Ghi log từng ca nghi ngờ. | Blocker trước merge. Dùng SC34 của bước 5. |
| 9 | Bằng chứng T06/T36 | — / R6 | `fixtures/synthetic/expected/*.json` chứa cell→header→bbox (dung sai ±0.5pt). Fixture T36 khoảng 31 dòng, kéo dài sang trang 2, header lặp lại, ghi chú ở trang 2. Báo cáo tách cột code PASS và coverage FULL/PARTIAL. | Sau khi hash expected đã ổn định. |
| 10 | Đo FP/FN cho R3 | — / D4 | Bộ fixture synthetic có nhãn (bảng không viền: dương tính; đoạn văn thường có cấu trúc gần giống bảng: âm tính). Xuất `reports/r3_table_detection.json`. Chỉ dùng synthetic ở M1. | Cần bước 8. |
| 11 | CI matrix 2 OS | — / D5 | `ubuntu-latest` + `windows-latest`. Pin Python 3.12, `uv.lock`, fixture nhị phân đã commit, `PYTHONUTF8=1`. Mỗi OS xuất `reports/derived_manifest.json`. Job `cross-os-compare` diff hai manifest; khác nhau thì fail. Không có secret trong artifact. | Kiểm R1, R5, R6. |
| 12 | Tài liệu | — | Cập nhật `CONTRACT_NOTES.md` (N1–N7 → V3.2) và README. | — |

> **Quota D5:** repo private dùng phút miễn phí của GitHub Free. Runner Windows tính phút theo hệ số cao hơn Linux. Trước bước 11, cần kiểm lại hệ số và quota hiện hành trên trang billing của tài khoản; tôi chưa kiểm. Nếu sát hạn mức thì chỉ chạy matrix 2 OS trên `pull_request`, còn `push` chạy Ubuntu.

### 2.1 Sáu điểm lệch so với bản kế hoạch @ `5ce82c3` (O8)

| # | Trước | Sau (đã sửa ở trên) |
|---|---|---|
| 1 | `parser_run_id = H(…, parser_config_hash, normalization_version)` | Chuẩn hóa NFC chỉ nằm **trong** `parser_config_hash` (bước 1, 2). |
| 2 | ParserAttempt và QAAssessment không có số schema | **SC33** ParserAttempt, **SC34** QAAssessment. SC32 vẫn là ConflictPairOutcome (bước 3, 5). |
| 3 | "WARN kèm exclusion được ghi rõ" | **WARN thiếu exclusion coi như HOLD** (bước 5). |
| 4 | Không phân loại rõ `CRITICAL_CONTENT_LOSS` | Là finding QA; chỉ là lỗi PC07 ở giai đoạn chunk; không còn là lỗi PC05 (bước 6). |
| 5 | "`ChunkRequest` nhận `admission_ref`" | Allowlist và scope do server resolve từ SC05; caller gửi span → `INPUT_INVALID`; phân biệt `ADMISSION_UNSIGNED` / `SCOPE_DISALLOWED` / `BUILD_MODE_DENIED` (bước 7, O3). |
| 6 | Danh sách lỗi PC05 chưa đầy đủ | `INPUT_INVALID; CONFIG_MISMATCH; HASH_MISMATCH; PARSER_UNSUPPORTED; PARSE_FAILED; IDEMPOTENCY_CONFLICT` (+ `EXTRACTION_NOT_READY` từ O-11) (bước 6). |

Ngoài 6 điểm trên còn có thay đổi theo **O5**: bản trước ghi "Vượt `max_attempts` thì dừng", ngụ ý extraction FAILED vĩnh viễn. Nay chỉ batch FAILED, còn extraction được requeue có kiểm soát (bước 3, 5).

## 3. Crosswalk và bộ test hồi quy

Mỗi test gắn marker `contract(...)` để vào bảng T-ID. Mã test khớp với §4 của `V3_2_AMENDED_CONTRACT.md`. Các test **mới** hoặc **đổi** theo O2–O7 được đánh dấu ★; theo O-11/O-12 được đánh dấu ☆.

| Test | Khẳng định | V32 | Quyết định |
|---|---|---|---|
| T-N1-a/b | `variant_id` và `source_variant_id` mang cùng UUID xuyên suốt; serialize ra tên canonical; hai giá trị khác nhau thì bị từ chối. | 01 | N1 |
| T-R1-a | Hai container độc lập cho `CanonicalDocument`, mọi `Chunk` và `ChunkSet` giống hệt từng byte. | 02, 04 | R1 |
| T-R1-b | `cross-os-compare`: manifest Ubuntu bằng manifest Windows. | 02, 04, 12 | R1, D5 |
| T-R1-c | Đổi `parser_version` hoặc `parser_config_hash` (gồm cả khối chuẩn hóa) thì ra `parser_run_id` mới; bản ghi cũ giữ nguyên. | 02 | R1, O7 |
| ★ T-R1-d | Ghi `block_id`, `chunk_id` hoặc `parser_run_id` đã có với payload khác: bị từ chối, bản ghi cũ không đổi, incident nội bộ `IMMUTABLE_PAYLOAD_CONFLICT`, bên ngoài `INTERNAL_ERROR` đã làm sạch (không lộ nội dung), có trace. **Không phải ER24.** | 04 | R1, O2 |
| ★ T-O7-a | `raw_sha256` của SC06 không khớp SC02 (bytes bị sửa) → `HASH_MISMATCH`, không có extraction nào. | 02 | O7 |
| T-N2-a | Khắc phục làm đổi nội dung → `parser_run_id` mới; extraction HOLD cũ và các assessment của nó vẫn còn. | 02, 05 | N2-HOLD |
| T-R7-a | Lỗi tạm thời ở attempt 1, attempt 2 thành công: cùng `parser_run_id` và batch, khác `execution_attempt_id`, chỉ một kết quả. | 03 | R7 |
| T-R7-b | PDF hỏng: đúng 1 attempt, extraction `FAILED` (DETERMINISTIC), không requeue được; MIME sai hoặc config lạ: 0 attempt; QA HOLD không bao giờ retry. | 03 | R7, O5 |
| ★ T-R7-c | Hết `max_attempts` do lỗi tạm thời: **batch** `FAILED`, extraction `RETRY_EXHAUSTED` (không FAILED); backoff có giới hạn; không tự requeue. | 03, 07 | R7, O5 |
| ★ T-O5-a | Requeue có kiểm soát sau sự cố: batch mới, **cùng** `parser_run_id`, attempt mới, thành công **không cần** đổi parser version hay config; chỉ một kết quả; batch FAILED cũ vẫn được giữ. | 03, 07 | O5 |
| ★☆ T-O5-b | Requeue (có quyền) khi extraction ở `EXTRACTED`, `FAILED` (DETERMINISTIC), `QUEUED` hoặc `RUNNING` → `INPUT_INVALID`; `requeue_ref` thiếu hoặc sai → `INPUT_INVALID`. Không đổi trạng thái, không ghi đè kết quả đã hoàn tất. | 03, 07 | O5, O-12 |
| ☆ T-O12-a | Requeue không đủ quyền → `AUTH_DENIED`, kể cả khi trạng thái cũng sai, và không tiết lộ trạng thái; có quyền nhưng sai trạng thái hoặc lệnh sai → `INPUT_INVALID`. Mọi trường hợp đều không đổi trạng thái. | 03, 07 | O-12 |
| T-N3-a | Request lặp lại hoặc song song cùng nội dung → một extraction logic. | 06 | N3, D3 |
| T-N3-b | Cùng `parser_run_id`, `request_digest` khác → `IDEMPOTENCY_CONFLICT` (409), không ghi đè. | 06 | D3, O7 |
| T-N3-c | Đổi trace, attempt hoặc thời gian không làm đổi `request_digest`; digest giống nhau trên hai OS. | 06 | D3, O7 |
| T-N3-d | Hai variant dùng chung artifact → hai `parser_run_id`, provenance riêng. | 01, 06 | N1, N3 |
| ★ T-D1-a | Chuyển trạng thái extraction: chỉ có `QUEUED→RUNNING→EXTRACTED\|FAILED` và `RUNNING→RETRY_EXHAUSTED→QUEUED` (cạnh cuối chỉ qua requeue có kiểm soát); trạng thái cuối bất biến; không có `HOLD→PARSED`. | 07 | D1, O5, T25 |
| ★ T-D1-b | Review chỉ đổi QA → SC34 revision n+1 với `qa_assessment_id` UUIDv4 mới; bản ghi extraction không đổi byte nào; `parser_run_id` giữ nguyên. | 05, 07 | D1, O6 |
| T-D1-c | Không có QA hiệu lực PASS, hoặc WARN có đủ exclusion → không indexable, PC07 trả `QUALITY_HOLD`; WARN thiếu exclusion coi như HOLD. | 05, 07, 09 | D1, N4 |
| T-D1-d | Crash giữa extraction và QA: lần chạy sau chỉ bổ sung assessment, không extract lại. | 07 | N4 |
| ★ T-O6-a | Nộp cùng `submission_key` hai lần (kể cả song song) → một assessment. Revision tăng nghiêm ngặt, không trùng, không nhảy ngược. Review HUMAN có `reviewer_ref` và `evidence_sha256`. | 05, 07 | O6 |
| ☆ T-N5-a/b | Lỗi bất ngờ → `INTERNAL_ERROR` (ER25), envelope sạch có `trace_id`; lỗi có kiểu giữ mã riêng; danh mục 44 mã cũ không đổi, V3.2 có **46** (ER25, ER26). | 08 | N5, O4, O-11 |
| T-R2-a | PC07 với extraction FAILED → `PARSE_FAILED`, 0 chunk. | 09 | D2 |
| T-R2-b | PC07 với QA HOLD (thiếu ghi chú, header hoặc list) → `QUALITY_HOLD`, 0 chunk; findings có `CRITICAL_CONTENT_LOSS` khi áp dụng. | 09 | R2, D2 |
| ☆ T-R2-c | PC07 request sai hoặc `parser_run_id` không tồn tại → `INPUT_INVALID`; extraction tồn tại nhưng `QUEUED`/`RUNNING`/`RETRY_EXHAUSTED` → **ER26 `EXTRACTION_NOT_READY`**; mọi trường hợp 0 chunk. | 09 | N6, O5, O-11 |
| T-R2-d | Ghi chú bảng nằm ngoài allowlist đã resolve → `CRITICAL_CONTENT_LOSS` (giai đoạn chunk), 0 chunk. | 09 | T36 |
| ☆ T-O11-a | PC05 gọi lại một parse logic đang `QUEUED`/`RUNNING` → ER26; đang `RETRY_EXHAUSTED` → ER26, chỉ requeue bởi operator; không bao giờ trả mã của attempt tạm thời cuối hay ER25; không tạo parse hay document trùng. | 03, 06, 07, 10 | O-11 |
| ☆ T-O11-b | ER26 có kiểu, đã làm sạch và được ánh xạ cho PC05/PC07 (HTTP 409 nếu mở ra ngoài); ER25 chỉ dùng cho lỗi bất ngờ và hỏng bản ghi bất biến; `RETRY_EXHAUSTED` không bao giờ tự retry. | 07, 08, 09, 10 | O-11 |
| T-N7-a/b/c | PC05: config lạ → `CONFIG_MISMATCH`; MIME/magic → `PARSER_UNSUPPORTED`; request sai → `INPUT_INVALID`; không bao giờ EXTRACTED; không có parser dự phòng. | 10 | N7 |
| T-R4-a | `CANDIDATE_BUILD` không có `admission_ref` → `ADMISSION_UNSIGNED`, 0 chunk. | 11 | R4, O3 |
| T-R4-b | Admission chưa ký, PENDING, hoặc không gắn với variant này → `ADMISSION_UNSIGNED`. | 11 | R4, O3 |
| T-R4-c | `CANDIDATE_BUILD` có `allowlisted_spans` do caller gửi → `INPUT_INVALID`. | 11 | R4 |
| T-R4-d | `SANDBOX_DEV` với nguồn không synthetic → `BUILD_MODE_DENIED`; không cờ CLI nào nâng được mode. | 11 | R4, O3 |
| ★ T-R4-e | Admission hợp lệ nhưng span hoặc scope yêu cầu vượt phạm vi đã duyệt → `SCOPE_DISALLOWED`, 0 chunk. | 11 | O3 |
| ☆ T-R5-a | Hai raw artifact synthetic tiếng Việt, một NFC và một NFD, được đăng ký riêng với provenance bất biến. Bytes gốc và `raw_sha256` **khác nhau**; `text_nfc`, clean text và `clean_sha256` **giống nhau**. Vì `parser_run_id` chứa raw SHA và danh tính variant, `parser_run_id`, `block_id` và `chunk_id` của hai artifact **phải khác nhau**. Không có assertion nào đòi ID giống nhau giữa hai raw artifact khác lineage. | 12 | R5 |
| T-R5-b | Đổi `text_normalization.normalizer_version` → `parser_config_hash` và `parser_run_id` mới; `schema_version` không đổi. | 12 | R5 |
| ☆ T-R5-c | Tính tương đương nội dung chuẩn hóa / `clean_sha256` giữa NFC và NFD đúng trên cả Windows và Ubuntu. Trong **cùng một** raw artifact và config, ID dẫn xuất và payload đầy đủ giống hệt giữa hai OS (T-R1-b). Không so ID giữa hai raw artifact khác nhau. | 12 | R5, D5 |
| T-R3-a/b/c | Bảng không viền → `UNVERIFIED_TABLE_STRUCTURE` có locator, HOLD, 0 chunk; bảng có kẻ vẫn PASS; báo cáo FP/FN, đoạn văn bị HOLD nhầm được ghi nhận chứ không làm test fail. | — | R3, D4 |
| T-R6-a/b | Diff cell/header/bbox với expected JSON trên hai OS; fixture khoảng 31 dòng, 2 trang; báo cáo tách code PASS và coverage. | — | R6 |
| Hồi quy chung | 40 test hiện có giữ nguyên, chỉ sửa assert đổi có chủ đích (mã lỗi, hash, tên trạng thái). Smoke E00 10/10 cộng case mới. Hygiene, ruff, mypy strict, gitleaks trên hai OS. | — | toàn bộ |

**Quy tắc báo cáo:**
- T06 và T36 chỉ được ghi coverage FULL sau bước 9.
- T25 báo theo bảng ánh xạ ST01.
- T07 ghi `PARTIAL (PC07 gate only)`.
- 29 T-ID NOT_RUN còn lại giữ nguyên. Không đổi trạng thái T-ID nào chỉ vì sửa tài liệu.

## 4. Lịch sử redline C1–C11 (đã đóng)

**Trạng thái: đã áp dụng** vào `V3_2_AMENDED_CONTRACT.md` r2 `1ee645b` (O10_C1_C11, D552). Bảng dưới giữ lại để truy vết; cột "Đoạn hiện tại" là văn bản của r1 `b3045e1`. Hai điểm phát sinh sau đó là O-11 và O-12; cả hai đã đóng ở r3 (ER26 và ánh xạ lỗi requeue).

| # | Vị trí trong hợp đồng | Đoạn hiện tại (trích) | Mâu thuẫn với | Redline đề xuất |
|---|---|---|---|---|
| C1 | §1 V32-03, đoạn cuối | "The extraction becomes `FAILED` only on a deterministic failure or when `max_attempts` is exhausted." | O5 | "A transient-budget exhaustion terminates the current **execution batch** as `FAILED` (append-only) and moves the logical extraction to `RETRY_EXHAUSTED`. An explicit, authorized requeue (`requeue_ref`) opens a new batch with the **same** `parser_run_id` and new attempts; no parser-version or config change is required. Requeue is never automatic. The logical extraction becomes `FAILED` only on a `DETERMINISTIC` failure, which is not requeueable until inputs change." |
| C2 | §1 V32-03, SC33 | `ParserAttempt{execution_attempt_id, parser_run_id, attempt_no, attempt_state, …}` | O5 | Thêm `execution_batch_id:UUIDv4`, `batch_no:int>=1`, `requeue_ref?:ID` (bắt buộc khi `batch_no>1`), `batch_state: RUNNING\|SUCCEEDED\|FAILED`. |
| C3 | §1 V32-07, ST01 | "`QUEUED→RUNNING→EXTRACTED\|FAILED`. `EXTRACTED` and `FAILED` are terminal and immutable. No other edges exist." | O5 | "`QUEUED→RUNNING→EXTRACTED\|FAILED`; `RUNNING→RETRY_EXHAUSTED`; `RETRY_EXHAUSTED→QUEUED` only by authorized requeue. `EXTRACTED` and `FAILED` are terminal and immutable." |
| C4 | §3.3, dòng `FAILED` | "Deterministic failure or exhausted attempts." | O5 | "`FAILED`: deterministic failure only." Thêm dòng: "`RETRY_EXHAUSTED` (no V3.1 equivalent; V3.1 view: `FAILED`, retryable by authorized requeue)." |
| C5 | §4 T-R7-c | "After `max_attempts` transient failures the state is FAILED" | O5 | Thay bằng nội dung T-R7-c, T-O5-a, T-O5-b ở §3 trên. |
| C6 | §1 V32-06 | "…different `request_digest`, **or a different immutable result payload** → `IDEMPOTENCY_CONFLICT` (ER24)…" | O2 | Bỏ cụm "or a different immutable result payload". Thêm: "A different payload under an existing ID is an integrity failure: private incident `IMMUTABLE_PAYLOAD_CONFLICT`, public ER25 `INTERNAL_ERROR` (redacted, with `trace_id`). ER24 is reserved for a different `request_digest` under the same idempotency key." |
| C7 | §1 V32-04 | "Error code for the block/chunk level: O-2." | O2 | "→ private `IMMUTABLE_PAYLOAD_CONFLICT`, public ER25 `INTERNAL_ERROR`; the write never mutates the stored row." |
| C8 | §1 V32-11 | Chỉ nêu `ADMISSION_UNSIGNED`, `INPUT_INVALID`, `BUILD_MODE_DENIED` | O3 | Thêm: "An admitted variant whose requested spans or scopes exceed the approved scopes → `SCOPE_DISALLOWED`. Missing signature is never reported as `BUILD_MODE_DENIED`." Thêm T-R4-e. ER10 mapping thêm PC07 (O-3 → đã quyết). |
| C9 | §1 SC34 | `{qa_assessment_id:UUIDv4, …, assessment_revision:int>=1, …, evidence_ref?}` | O6 | Thêm `submission_key:SHA256Hex` (canonical digest của đầu vào assessment, dùng để dedup) và `evidence_sha256?:SHA256Hex` (bắt buộc khi HUMAN_REVIEW). Ràng buộc: `assessment_revision` tăng nghiêm ngặt và duy nhất theo `(parser_run_id, qa_profile_id, qa_profile_version)`. |
| C10 | §1 V32-02 / SC06 | `raw_sha256` được thêm nhưng chưa nói kiểm với SC02 | O7 | "`raw_sha256` must equal SC02 `RawArtifact.sha256`; mismatch → `HASH_MISMATCH`." Thêm T-O7-a. |
| C11 | §6 bảng điểm mở | O-2…O-7 ghi "Proposal…" | O2–O7 | Chuyển thành "Decided (V32_TECH_DECISIONS O2–O7, D551), pending signoff". O-5 đổi hẳn theo C1–C5. O-9 ghi `BLOCKED_GITHUB_APP_SCOPE`. |

Sau r3, kế hoạch này và hợp đồng khớp nhau về trạng thái (ST01 có `RETRY_EXHAUSTED`), schema (SC06, SC33, SC34), mã lỗi (ER24, ER25, ER26, `AUTH_DENIED`, `INPUT_INVALID`; tổng 46) và mã test (gồm T-O11-a/b, T-O12-a). Mọi mục vẫn PROPOSED_NOT_EFFECTIVE, chờ owner ký.
