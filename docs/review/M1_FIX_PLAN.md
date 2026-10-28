# Kế hoạch PR "M1-fix (V3.2)" — DRAFT, chưa được phép bắt đầu

- **Trạng thái:** PLAN_ONLY. Chưa có dòng code nào được sửa.
- **Điều kiện bắt đầu** (cần đủ cả hai):
  1. Owner ký duyệt toàn văn V3.2: các dòng trong tab `V32_TECH_DECISIONS_20261028` và `V32_PROPOSAL_REVIEW_20261028` chuyển sang có hiệu lực.
  2. Owner cho phép rõ ràng phạm vi code của PR này (M1-FIX: `CONDITIONAL_YES`, "Do not start now").
- **Văn bản V3.1 frozen giữ nguyên**, kể cả ST01, cho tới khi V3.2 được ký (D1).
- **Nền tảng và thứ tự ưu tiên:**
  - Đề xuất gốc: `docs/review/V3_2_CHANGE_PROPOSAL.md` tại commit `9bc3c4f`.
  - Ở mọi điểm lệch, quyết định trong `V32_TECH_DECISIONS_20261028` được ưu tiên: N1–N7, N2-HOLD, R1–R7, D1–D5. Bản đọc ngày 2026-10-28; owner signoff của các dòng: PENDING/NO.
- **Nhánh:**
  - `fix/m1-v32` tách từ `feat/m0-m1`; PR riêng, target `feat/m0-m1` (stacked).
  - PR #1 vẫn mở. Chỉ merge PR #1 sau khi R1, R3, R4 đã sửa và kiểm chứng, CI xanh trên đúng commit được review, và đã có review độc lập (PR1-MERGE: HOLD).
- **Ngoài phạm vi:**
  - M2: index, BM25, dense retrieval.
  - PC08 gate (phần thứ hai của R4, thuộc M2).
  - Parser đầy đủ cho bảng không kẻ đường (R3 chỉ yêu cầu fail-closed).
  - Parser cho bảng HTML.
  - Dữ liệu thật, deploy.

## Các quyết định đã chốt áp vào kế hoạch

| D | Quyết định của owner | Áp vào bước |
|---|---|---|
| D1 | Chọn (a). Vòng đời extraction bất biến: `QUEUED→RUNNING→EXTRACTED\|FAILED`. `QAAssessment` có version, kết quả `PASS/WARN/HOLD`, là thực thể riêng. HOLD là kết quả QA, không phải trạng thái parser và không được retry. **Không thêm cạnh `HOLD→PARSED`.** | 5 |
| D2 | Extraction FAILED → PC07 trả `PARSE_FAILED` và 0 chunk. Extraction thành công nhưng QA phát hiện mất nội dung quan trọng → PC07 trả `QUALITY_HOLD`, đồng thời ghi finding `CRITICAL_CONTENT_LOSS` khi áp dụng. | 6 |
| D3 | Mở rộng ER24 `IDEMPOTENCY_CONFLICT` sang PC05: 409 ở biên công khai, typed error ở nội bộ. Áp khi cùng `parser_run_id` nhưng `request_digest` hoặc payload kết quả bất biến khác nhau. Digest không gồm metadata tạm như trace hay attempt. Nếu xảy ra va chạm SHA thật thì đó là sự cố toàn vẹn, không cập nhật âm thầm. | 4 |
| D4 | Ưu tiên HOLD nhầm (false positive) hơn PASS nhầm khi nghi có bảng quan trọng thiếu liên kết hàng/nhóm/điều kiện. Ghi lý do và tọa độ, chuyển sang review thủ công, không tự động bỏ qua. **Heuristic không đảm bảo zero false negative**: phải đo cả hai tỷ lệ trên bộ fixture PDF thực tế. | 8 |
| D5 | CI matrix `ubuntu-latest` + `windows-latest` cho hash, ID, chuẩn hóa và fixture parser, trong giới hạn GitHub Free. Pin Python, dependency, font, locale. So **checksum manifest dẫn xuất** giữa hai OS như một output của CI, không chỉ dựa vào việc từng job pass. | 2, 11 |

## Thứ tự commit (mỗi bước có test riêng và CI phải xanh)

| # | Bước | V32 / N / R / D | Thay đổi chính | Lý do đứng ở thứ tự này |
|---|---|---|---|---|
| 1 | Chuẩn hóa NFC + version | V32-12 / R5 | `NORMALIZATION_VERSION` đưa vào `config_hash` của mọi adapter. Áp NFC cho text block sau khi kiểm SHA và magic, trước khi băm `clean_sha256`, text và danh tính chunk. Raw bytes và locator vật lý giữ nguyên. | Thay đổi này làm đổi mọi hash dẫn xuất, nên làm trước để hash expected chỉ cập nhật một lần. |
| 2 | Danh tính extraction xác định | V32-02, 04 / N2, R1, D5 | `parser_run_id: SHA256Hex = H(raw_sha256, source_variant_id, parser_id, parser_version, parser_config_hash, normalization_version)`; tên trường giữ nguyên. `block_id` băm theo ID này, không có UUID nào trong đầu vào. Repository ném lỗi khi cùng ID mà payload khác (immutable collision). | Blocker trước merge. Bước 3 đến 9 phụ thuộc bước này. |
| 3 | Attempt và retry | V32-03 / R7 | `ParserAttempt{execution_attempt_id: UUIDv4, parser_run_id, attempt_no, status, error_code?}`. Retry có giới hạn và backoff, chỉ cho lỗi tạm thời (IO/provider). Không retry khi file hỏng, MIME sai hoặc QA HOLD. | Cần ID ở bước 2. |
| 4 | Idempotency theo request_digest | V32-06 / N3, D3 | Lưu `request_digest`: canonical ParseRequest, không gồm trace/attempt. Cùng `parser_run_id` mà digest hoặc payload khác thì trả `IDEMPOTENCY_CONFLICT` (ER24). Có lock nguyên tử (in-memory: một lock; DB sau này: unique constraint). | Cần ID ở bước 2. |
| 5 | Tách extraction khỏi QAAssessment | V32-05, 07 / N2-HOLD, N4, D1 | Vòng đời extraction bất biến `QUEUED→RUNNING→EXTRACTED\|FAILED`. `QAAssessment{qa_assessment_id, parser_run_id, qa_profile_id, qa_profile_version, assessment_version, status: PASS\|WARN\|HOLD, findings, permitted_exclusions?, assessed_at}` append-only. "Indexable" là trạng thái suy ra: extraction EXTRACTED **và** QAAssessment hiệu lực mới nhất là PASS, hoặc WARN kèm exclusion được ghi rõ. Review chỉ đổi QA thì tạo assessment mới, `parser_run_id` và bản ghi extraction không đổi. Nội dung dẫn xuất đổi thì phải có fingerprint mới, tức ID mới. Có bảng tương thích để ánh xạ ST01 V3.1 (`PARSED`/`HOLD`) sang trạng thái mới, phục vụ báo cáo T25. | Phụ thuộc bước 2. |
| 6 | Mã lỗi | V32-08, 09, 10 / R2, N5–N7, D2 | Thêm `INTERNAL_ERROR` (500 đã làm sạch, chỉ cho lỗi bất ngờ). PC07: extraction FAILED → `PARSE_FAILED`; QA HOLD → `QUALITY_HOLD` (findings có `CRITICAL_CONTENT_LOSS` khi áp dụng); run không tồn tại hoặc request sai → `INPUT_INVALID`. PC05: config lạ → `CONFIG_MISMATCH`; MIME/magic không hỗ trợ → `PARSER_UNSUPPORTED`; request sai → `INPUT_INVALID`. CLI bọc mọi lỗi bất ngờ thành envelope đã làm sạch. | Đặt sau bước 5 để mã lỗi bám vào model mới. |
| 7 | Gate CANDIDATE_BUILD ở PC07 | V32-11 / R4 | `ChunkRequest` nhận `admission_ref`. `CANDIDATE_BUILD` không có `AdmissionDecision` APPROVED và có chữ ký thì trả `ADMISSION_UNSIGNED`, không tạo chunk nào. `SANDBOX_DEV` chỉ nhận nguồn `SYNTHETIC_FIXTURE`. Không tin cờ CLI. | Blocker trước merge. PC04 đầy đủ không thuộc M1, nên dùng một stub port luôn từ chối. |
| 8 | Fail-closed cho bảng PDF nghi ngờ | — / R3, D4 | Phát hiện cụm dòng có dạng bảng nằm ngoài bảng có kẻ (nhiều dòng liên tiếp có khoảng trống chia cột thẳng hàng; hoặc marker ghi chú như `(n)`/`*` nằm trong PARAGRAPH). Khi phát hiện: finding CRITICAL `UNVERIFIED_TABLE_STRUCTURE` kèm lý do và tọa độ, QAAssessment HOLD, chuyển sang review thủ công. Thêm tùy chọn `QAProfile.expected_table_count`. Ghi log từng ca nghi ngờ để đo tỷ lệ. | Blocker trước merge. Đặt sau bước 5 để dùng QAAssessment. |
| 9 | Bổ sung bằng chứng T06/T36 | — / R6 | `fixtures/synthetic/expected/*.json` chứa cell→header→bbox (dung sai ±0.5pt). Fixture T36 khoảng 31 dòng, kéo dài sang trang 2, header lặp lại, ghi chú ở trang 2. Báo cáo T-ID có thêm cột evidence (FULL/PARTIAL). | Làm sau khi hash expected đã ổn định. |
| 10 | Bộ đo false positive / false negative cho R3 | — / D4 | Bộ fixture synthetic có nhãn: bảng không viền (dương tính) và đoạn văn thường có cấu trúc gần giống bảng (âm tính). Báo cáo FP/FN thành artifact `reports/r3_table_detection.json`. **Chỉ dùng synthetic ở M1.** Đo trên PDF thực tế cần nguồn được duyệt, nên để ở giai đoạn sau. | Cần bước 8. |
| 11 | CI matrix 2 OS | — / D5 | Job `test` chạy trên `ubuntu-latest` và `windows-latest`. Pin Python 3.12, `uv.lock`, font của fixture (fixture là file nhị phân đã commit, không sinh lại trên CI), locale `C.UTF-8`/`PYTHONUTF8=1`. Mỗi OS xuất `reports/derived_manifest.json` (`clean_sha256`, `parser_run_id`, `block_id`, `chunk_id`, SHA của payload chunk đầy đủ). Job `cross-os-compare` (needs: test) diff hai manifest; khác nhau thì fail. Không có secret trong artifact. | Kiểm R1, R5, R6 trên cả hai OS. |
| 12 | Tài liệu | — | Cập nhật `CONTRACT_NOTES.md` (N1–N7 → tham chiếu V3.2) và README. | — |

> **Quota D5:** repo private dùng phút miễn phí của GitHub Free. Runner Windows tính phút theo hệ số cao hơn Linux. Trước bước 11, cần kiểm lại hệ số và quota hiện hành trên trang billing của tài khoản; tôi chưa kiểm. Nếu sát hạn mức thì chỉ chạy matrix 2 OS trên `pull_request`, còn `push` chạy Ubuntu.

## Bộ test hồi quy dự kiến

Mỗi test gắn marker `contract(...)` để vào bảng T-ID.

| Nhóm | Test | Gắn với |
|---|---|---|
| Danh tính (R1) | Hai container độc lập phải trùng toàn bộ: serialize đầy đủ `CanonicalDocument`, mọi `Chunk` và `ChunkSet`. | SC07/SC08/SC09/SC28, R1 |
| | `cross-os-compare`: manifest dẫn xuất của Ubuntu và Windows giống hệt. | R1, D5 |
| | Lưu một bản ghi đã tồn tại với payload khác thì ném lỗi immutable collision, không ghi đè. | R1, V32-04 |
| | Đổi `parser_version`, `config` hoặc `normalization_version` thì ra `parser_run_id` mới; bản ghi cũ giữ nguyên. | V32-02, N2-HOLD |
| Attempt (R7) | Lỗi tạm thời mô phỏng ở attempt 1 thì attempt 2 thành công, cùng `parser_run_id`, khác `execution_attempt_id`, kết quả không bị sửa. | ER05, R7 |
| | PDF hỏng chỉ chạy đúng 1 attempt; MIME sai thì 0 attempt; QA HOLD không bị retry. | T05, R7 |
| | Vượt `max_attempts` thì dừng, không retry vô hạn. | R7 |
| Idempotency (D3) | Gửi lặp lại hoặc song song (thread) cùng request thì cùng một run logic. | N3, D3 |
| | Cùng `parser_run_id` nhưng `request_digest` khác thì trả `IDEMPOTENCY_CONFLICT`, không ghi đè. | D3, ER24 |
| | Thay đổi trace hoặc attempt metadata không làm đổi digest. | D3 |
| | Hai variant dùng chung một artifact thì ra hai ID, provenance riêng. | N1, N3 |
| Extraction / QA (D1) | Chuyển trạng thái extraction không hợp lệ bị chặn: không có `EXTRACTED→*`, `FAILED→*`; không có `HOLD→PARSED`. | T25, D1 |
| | Review chỉ đổi QA: tạo `QAAssessment` mới (version tăng), bản ghi extraction không đổi byte nào, `parser_run_id` giữ nguyên. | N2-HOLD, D1 |
| | Không có QAAssessment PASS/WARN hợp lệ thì không indexable và 0 chunk. | N4, D1 |
| | Crash mô phỏng giữa extraction và QA: lần chạy sau hoàn tất, không tạo extraction thứ hai. | N4 |
| | Bảng ánh xạ tương thích ST01 V3.1 → V3.2 cho mọi trạng thái. | D1 |
| Mã lỗi (D2, R2) | Ba test âm ở PC07: extraction FAILED → `PARSE_FAILED`; QA HOLD do mất nội dung → `QUALITY_HOLD` kèm finding `CRITICAL_CONTENT_LOSS`; request sai → `INPUT_INVALID`. Cả ba đều 0 chunk, không tạo artifact. | D2, T06, T32 |
| | PC05: config lạ → `CONFIG_MISMATCH`; MIME sai → `PARSER_UNSUPPORTED`; request sai → `INPUT_INVALID`; không có extraction nào thành EXTRACTED. | N7 |
| | Exception bất ngờ → `INTERNAL_ERROR`, envelope không có stack hay secret; lỗi có kiểu vẫn giữ mã riêng. | N5 |
| Admission (R4) | Gọi thẳng chunker với `CANDIDATE_BUILD` không có `admission_ref` → `ADMISSION_UNSIGNED`, 0 chunk. Ref chưa ký → bị từ chối. `SANDBOX_DEV` với nguồn không phải synthetic → bị từ chối. CLI không có cờ nào nâng được mode. | T07 (một phần, tầng PC07), R4 |
| Bảng PDF (R3, D4) | Fixture bảng không viền có nhóm "Undergraduate"/GPA và ghi chú `(1)`: QA HOLD với `UNVERIFIED_TABLE_STRUCTURE`, có lý do và tọa độ, 0 chunk. | T36 no-go, R3 |
| | Fixture đoạn văn thường tương đương: kết quả được ghi nhận (PASS hoặc HOLD nhầm). Nếu HOLD nhầm thì được đếm vào FP, không làm test fail. | D4 |
| | Mọi fixture có kẻ hiện tại vẫn PASS. Báo cáo `r3_table_detection.json` có FP/FN. | D4 |
| NFC (R5) | Cặp HTML tiếng Việt dạng NFC và NFD cho `clean_sha256`, `block_id`, `chunk_id` trùng nhau; SHA raw khác nhau và bytes được giữ nguyên; đổi `normalization_version` thì hash dẫn xuất đổi. | R5 |
| Bằng chứng (R6) | So cell/header/bbox thực tế với expected JSON cho t06_table_ok và t36 (phiên bản mới, khoảng 31 dòng, 2 trang). Ghi chú ở trang 2 có bbox đúng. | T06, T36, R6 |
| Hồi quy chung | Giữ nguyên 40 test hiện có, chỉ sửa những assert bị đổi có chủ đích (mã lỗi, hash, tên trạng thái). Smoke E00 10/10 cộng các case mới. Hygiene, ruff, mypy strict, gitleaks trên cả hai OS. | toàn bộ |

**Quy tắc báo cáo:**
- T06 và T36 chỉ được ghi `PASS (evidence FULL)` sau bước 9.
- T25 báo theo bảng ánh xạ ST01 V3.1 → V3.2.
- 29 T-ID NOT_RUN giữ nguyên, trừ T07 có thể ghi `PARTIAL (PC07 gate only)`.
- Không T-ID nào được đổi trạng thái chỉ vì sửa tài liệu.

## Còn chờ trước khi viết code

- Owner ký duyệt toàn văn V3.2. Tab `V32_PROPOSAL_REVIEW_20261028`: cột Original text đang được hoàn thiện; "Effective?" = NO.
- Owner cho phép rõ ràng phạm vi code của PR M1-fix.
- Kiểm quota phút Windows của GitHub Free trước bước 11 (D5).
