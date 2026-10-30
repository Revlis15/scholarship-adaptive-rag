# Đề xuất change-log V3.2 (PROPOSED — chưa áp dụng)

- Trạng thái: **PROPOSED_FOR_OWNER_REVIEW**, ngày 2026-10-28.
- Hợp đồng V3.1 frozen (`V3.1-P0-GATE-A-20261022`, tab 67–71) **không bị sửa**.
- Theo DF17: "New modifications to approved P0 contracts require versioned V3.2 change log, not silent alteration". Mỗi dòng dưới đây là một thay đổi đề xuất. Khi owner duyệt, dòng đó sẽ được ghi thành tab V3.2 mới (append-only) trong Decision Log, không ghi đè lên tab 67–71.
- Chi tiết phân tích và bằng chứng: [`M0_M1_REVIEW.md`](M0_M1_REVIEW.md).

Cột "Owner" ghi kết quả theo review sơ bộ của owner:
- `OWNER_PROPOSED`: owner đã nêu hướng; chờ xác nhận chính thức.
- `PENDING`: chưa có ý kiến của owner.

## Danh sách thay đổi

| CR | Nguồn | Mục V3.1 bị ảnh hưởng | Văn bản V3.1 (trích) | Đề xuất V3.2 | Loại | Owner |
|---|---|---|---|---|---|---|
| V32-01 | N1 | SC03, PC03; tham chiếu tại PC02/04/05/12/13/23, SC05/06/10/16/17/30 | SC03: `source_variant_id:UUID`; PC03 output: `SourceVariant{variant_id,…,provenance}` | `source_variant_id` là định danh canonical duy nhất của SourceVariant. Mọi trường tên `variant_id` trong PC/SC là **alias tương thích**, mang nghĩa FK tới `SourceVariant.source_variant_id`, không phải ID thứ hai. Sửa PC03 output thành `SourceVariant{source_variant_id,source_id,artifact_id,raw_sha256,capture_kind,provenance_note?}`. Lưu trữ mới (DB) dùng tên cột `source_variant_id`. | Làm rõ, không phá vỡ | OWNER_PROPOSED |
| V32-02 | N2 | SC28, SC06, SC07, SC08, PC05, PC06, PC07 | SC28: "Deterministic IDs for Parser/…"; SC06: `parser_run_id:UUID` | Định nghĩa `parse_id:SHA256Hex = SHA256(canonical_json{schema_version, source_variant_id, raw_sha256, parser_id, parser_version, parser_config_hash})`, digest đầy đủ. SC06 đổi tên/kiểu: `parser_run_id:UUID` → `parse_id:SHA256Hex`. SC07 và SC08 tham chiếu `parse_id`. PC05 output và PC07 input dùng `parse_id`. **UUIDv4 chỉ dùng cho execution attempt** (V32-03). | Phá vỡ (đổi kiểu) | OWNER_PROPOSED |
| V32-03 | N2, R7 | Thêm schema mới (SC32 đề xuất); ER05 | ER05: "Only transient parser provider fault retried by worker <= configured attempts" | `ParserAttempt{attempt_id:UUIDv4, parse_id:SHA256Hex, attempt_no:int>=1, status:AttemptState, started_at:RFC3339, finished_at?:RFC3339, error_code?:ErrorCode}`. Mỗi `parse_id` có N attempt, append-only. Lỗi tạm thời: tạo attempt mới, tối đa số lần cấu hình. Lỗi xác định (`PARSE_FAILED` do bytes hỏng): `parse_id` ở trạng thái FAILED, không retry. | Bổ sung | PENDING |
| V32-04 | N2 | SC07 | "block content/locator hash determines stable ID under run" | `block_id = SHA256(canonical_json{schema_version, parse_id, ordinal, kind, text, locator, table_context?})`. Block ổn định **giữa các lần build**, không chỉ trong một run. Hệ quả: cùng `chunk_id` thì cùng bản ghi Chunk (sửa R1). | Làm rõ + phá vỡ giá trị `block_id` | PENDING |
| V32-05 | N2 (điểm con) | ST01, SC06 | ST01: "PARSED\|FAILED\|HOLD"; DF05 | Trạng thái cuối HOLD hoặc PARSED gắn với `parse_id`. **Khắc phục một parse HOLD bắt buộc thay đổi đầu vào của `parse_id`**: `parser_version`, `parser_config_hash`, hoặc artifact/variant mới. Không có thao tác chuyển HOLD → PARSED tại chỗ. | Làm rõ | **PENDING — cần owner quyết** |
| V32-06 | N3 | PC05 | "Idempotent by raw_sha256+parser_config_hash" | "Idempotent by `parse_id`", tức theo source_variant_id, raw_sha256, parser_id, parser_version và parser_config_hash. Adapter được phép cache extraction theo `(raw_sha256, parser_config_hash)` dùng chung giữa các variant, nhưng **danh tính và provenance luôn theo variant**. `parse_id` được dẫn xuất từ đầu vào nên không thể xung đột. `IDEMPOTENCY_CONFLICT` (ER24) chỉ áp dụng cho `idempotency_key` do client cung cấp ở PC23. | Làm rõ | PENDING |
| V32-07 | N4 | ST01, PC05, PC06 | ST01 `RUNNING→PARSED\|FAILED\|HOLD`; PC06 precondition "ParserRun and clean content exist" | PC05 trả `CanonicalDocument` khi parse còn RUNNING. PC06 chạy trên document đó. Chỉ sau PC06 mới chuyển: QA HOLD → HOLD, ngược lại → PARSED. Định nghĩa: **PARSED = extraction thành công và PC06 không HOLD**. Attempt bị bỏ dở ở RUNNING (crash) được hoàn tất hoặc hết lease ở lần chạy sau, không tạo parse mới. (Tùy chọn khi có DB: thêm trạng thái trung gian `EXTRACTED` cho `ParserAttempt`.) | Làm rõ | PENDING |
| V32-08 | N5 | ST01–ST06, T25, DF12 | T25: "invalid transition typed error" | Chuyển trạng thái không hợp lệ là **lỗi lập trình nội bộ** (typed, không phải ER công khai). Ra API thì thành HTTP 500 với envelope DF12, kèm `trace_id`, không lộ tên trạng thái. **Lưu ý:** ER01–ER24 hiện không có mã chung cho lỗi nội bộ. Vì vậy V3.2 cần thêm một mã chung như `INTERNAL_ERROR` cho mọi 500 ngoài dự kiến; mã này không riêng cho lỗi chuyển trạng thái. Review không khuyến nghị đặt mã riêng cho chuyển trạng thái. | Làm rõ | PENDING |
| V32-09 | N6, R2 | PC07, ER01, ER06 | PC07 failure codes: `CHUNK_CONFIG_INVALID;SCOPE_DISALLOWED;CRITICAL_CONTENT_LOSS` | Thêm `INPUT_INVALID` (parse không tồn tại) và `QUALITY_HOLD` (parse ở trạng thái HOLD) vào PC07. `CRITICAL_CONTENT_LOSS` chỉ dùng khi ghi chú hoặc ngoại lệ của bảng nằm ngoài allowlist, hoặc khi mất nội dung trong lúc chunk. Parse FAILED: `PARSE_FAILED`. | Bổ sung mã lỗi | PENDING |
| V32-10 | N7 | PC05, ER09 | PC05 failure codes không có mã cho config lạ; ER09 ánh xạ PC07–PC14 | Mở rộng ER09 sang PC05: `parser_config_hash` không được đăng ký → `CONFIG_MISMATCH`. `PARSER_UNSUPPORTED` chỉ dùng cho MIME hoặc magic không hỗ trợ. (Phương án thay thế: giữ `PARSER_UNSUPPORTED` cho cả hai và ghi rõ.) | Bổ sung mã lỗi | PENDING |
| V32-11 | R4 | PC07, PC04, ER07 | PC07 input có `build_mode` nhưng không nêu ràng buộc | `build_mode=CANDIDATE_BUILD` chỉ được chấp nhận khi `allowlisted_spans` lấy từ một `AdmissionDecision` (SC05) đã APPROVED và có chữ ký. Nếu không có → `ADMISSION_UNSIGNED`. `SANDBOX_DEV` không bao giờ đủ điều kiện eval hoặc serve. | Làm rõ (fail-closed) | PENDING |
| V32-12 | R5 | SC07, PC05, SC28 | Chưa quy định chuẩn hóa văn bản | `CanonicalBlock.text` được chuẩn hóa **Unicode NFC** trước khi băm `clean_sha256`/`block_id` và trước khi tokenize. Raw bytes giữ nguyên, không bị đụng tới. Thay đổi này làm `clean_sha256` của các bản build cũ (synthetic) thay đổi, nên phải nâng `schema_version`. | Bổ sung | **PENDING — nên quyết trước M2** |

## Không đề xuất đổi (đã xác nhận đúng theo V3.1)

- SC28 "Changing chunk config changes ChunkSet/Chunk IDs": đã kiểm (test PC07).
- PC06 "Technical QA status never equates human source approval": code không có đường nào từ QA PASS sang admission.
- T03 "One alias must not inflate registry count": đúng.

## Ghi chú về thứ tự áp dụng (nếu được duyệt)

1. Owner xác nhận V32-01, V32-02, V32-05 và V32-12. Đây là các quyết định về danh tính và hash, ảnh hưởng mọi ID về sau.
2. Ghi tab V3.2 vào Decision Log (append-only). **Chỉ làm khi owner cho phép ghi lên Drive.**
3. Code: tạo PR riêng "M1-fix (V3.2)" tách khỏi PR #1. Nội dung:
   - Áp V32-02, 03, 04, 06, 09, 10, 11, 12.
   - Sửa R1, R2, R4.
   - Bổ sung bằng chứng R6 (file expected cell/bbox, fixture T36 từ 25 dòng trở lên kéo dài qua trang).
   - Cập nhật `docs/CONTRACT_NOTES.md`.
4. M2 chỉ bắt đầu sau bước 3 và khi có xác nhận rõ ràng của owner.
