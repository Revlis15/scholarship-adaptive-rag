# Review M0–M1 (SIG-12) — báo cáo đối chiếu, 2026-10-28

Trạng thái: **REVIEW_DRAFT**. Chưa merge PR #1, chưa sửa code, chưa sửa hợp đồng V3.1, chưa làm M2.

- Đối tượng review: PR #1, head `955024861cee91523a682ed3cbd9108719c287ad`. CI run 40653447757 trên đúng SHA này: `success`.
- Nguồn hợp đồng: Decision Log tab 67, 68, 69, 70, 71. Bản export ngày 2026-10-28, freeze tag `V3.1-P0-GATE-A-20261022`.
- Đề xuất sửa hợp đồng nằm riêng trong [`V3_2_CHANGE_PROPOSAL.md`](V3_2_CHANGE_PROPOSAL.md).

Ký hiệu dùng trong báo cáo:
- **[ĐÃ KIỂM]**: đã chạy lệnh hoặc script và quan sát kết quả trong lần review này.
- **[ĐỌC CODE]**: kết luận rút ra từ việc đọc code hoặc hợp đồng, chưa chạy riêng.

---

## 1. Nguyên văn N1–N7 (`docs/CONTRACT_NOTES.md`, mục "(b) Inconsistencies for owner decision")

Dưới đây là bản sao nguyên văn, không sửa chữ nào:

```
| # | Where | Observation | What the code does now |
|---|---|---|---|
| N1 | PC03 vs SC03 | PC03 output says `SourceVariant{variant_id, …, provenance}`; SC03 defines `source_variant_id` and `provenance_note?`. PC05/SC06 use `variant_id`. | `SourceVariant` follows SC03 field names exactly; ParserRun/ParseRequest follow SC06/PC05 (`variant_id`). |
| N2 | SC06 vs SC28 | SC28 lists "Parser" among deterministic SHA-256 IDs; SC06 types `parser_run_id: UUID`. | `parser_run_id` is a random UUIDv4 (an event identity). Determinism is carried by `clean_sha256` and by chunk/chunkset IDs, which are computed from variant + raw SHA + parser id/version/config hash, **not** from the run UUID, so rebuilds reproduce identical chunk IDs (tested). |
| N3 | PC05 | "Idempotent by raw_sha256+parser_config_hash" but a ParserRun belongs to one variant and N variants may share one artifact. | Idempotency key = (variant_id, content-addressed artifact_id, parser_config_hash). Same request → same run and document. |
| N4 | ST01 vs PC06 | ST01 allows only `RUNNING → PARSED|FAILED|HOLD`, but QA (PC06) runs on the parsed document. | Parser leaves the run `RUNNING`; the ingestion pipeline sets `PARSED` or `HOLD` after QA. HOLD/PARSED/FAILED are terminal; remediation = new run. |
| N5 | T25 | "invalid transition typed error" has no ER code. | Internal `IllegalTransitionError` (not a public ER code). |
| N6 | PC07 | An unknown `parser_run_id` has no listed PC07 failure code. | `INPUT_INVALID` (ER01). A non-PARSED run raises `CRITICAL_CONTENT_LOSS`. |
| N7 | PC05 | A `parser_config_hash` the service does not know has no listed code. | `PARSER_UNSUPPORTED`. |
```

> **Đính chính cho N2 [ĐÃ KIỂM].** Câu "rebuilds reproduce identical chunk IDs" đúng với `chunk_id`, `chunkset_id` và `set_hash`. Tuy nhiên `block_id` đang được băm *có* `parser_run_id` (UUID ngẫu nhiên). Hệ quả: hai lần build khác nhau cho ra bản ghi `Chunk` có **cùng `chunk_id` nhưng khác trường `block_ids`**. Xem phát hiện R1 ở mục 3.

### Code hiện tại xử lý từng điểm

| N | File:dòng (nhánh `feat/m0-m1`) |
|---|---|
| N1 | `src/sarag/domain/source/models.py:74` (`SourceVariant.source_variant_id`), `:82` (`provenance_note`), `:94` (`SourceScope.source_variant_id`)<br>`src/sarag/domain/knowledge/models.py:165` (`ParserRun.variant_id`), `:191` (`ParseRequest.variant_id`)<br>`src/sarag/domain/knowledge/pipeline.py:58`: ánh xạ `variant.source_variant_id` → `variant_id`<br>`src/sarag/domain/source/ports.py:12`: `get_variant(source_id, variant_id)`<br>`src/sarag/domain/index/models.py:56` (`Chunk.source_variant_id`)<br>`src/sarag/domain/index/chunking.py:209`, `:237` |
| N2 | `src/sarag/domain/knowledge/parsing.py:144`: `parser_run_id=new_uuid4()`<br>`parsing.py:190-193`: `block_id = content_id("canonical_block", {"parser_run_id": …, "ordinal", …})`<br>`parsing.py:200`: `clean_sha256`<br>`src/sarag/domain/index/chunking.py:208-232`: lineage của chunk/chunkset, không chứa run UUID<br>`src/sarag/contracts/ids.py:56` |
| N3 | `src/sarag/domain/knowledge/parsing.py:32-34` (`find`), `:48` (khóa), `:122-126` (replay)<br>`src/sarag/domain/knowledge/ports.py:81`<br>`src/sarag/domain/source/intake.py:62-75`: một SHA tương ứng một `RawArtifact`, nhờ đó `artifact_id` đóng vai content-addressed |
| N4 | `src/sarag/domain/knowledge/parsing.py:85-89`, `:143-152`: run ở trạng thái RUNNING khi trả về<br>`src/sarag/domain/knowledge/pipeline.py:65-71`: QA xong mới chuyển PARSED hoặc HOLD<br>`src/sarag/domain/knowledge/models.py:149-156`, `:175-183` |
| N5 | `src/sarag/contracts/errors.py:99-111`; `src/sarag/domain/knowledge/models.py:178-182` |
| N6 | `src/sarag/domain/knowledge/parsing.py:36-44` (`INPUT_INVALID`)<br>`src/sarag/domain/index/chunking.py:136-143` (`CRITICAL_CONTENT_LOSS` cho run không ở trạng thái PARSED) |
| N7 | `src/sarag/domain/knowledge/parsing.py:114-120` (`PARSER_UNSUPPORTED`) |

---

## 2. Phân tích từng điểm N

Văn bản hợp đồng trích từ bản export tab 67–71 ngày 2026-10-28. Mỗi điểm được phân tích theo cùng các mục: mâu thuẫn, code hiện tại, phương án, khuyến nghị, migration, test cần thêm.

### N1. `variant_id` và `source_variant_id`

- **Mâu thuẫn hợp đồng:**
  - SC03 định nghĩa `source_variant_id:UUID` và `provenance_note?`.
  - PC03 lại ghi output là `SourceVariant{variant_id,…,provenance}`.
  - Phạm vi lan rộng: tên `variant_id` xuất hiện ở PC02, PC03, PC04, PC05, PC12, PC13, PC23 và SC05, SC06, SC10, SC16, SC17, SC30. Tên `source_variant_id` xuất hiện ở SC03, SC04, SC09, SC19.
- **Code hiện tại:** dùng cả hai tên, theo đúng từng schema hoặc port. Ánh xạ thủ công tại `pipeline.py:58` và `chunking.py:209`. Chưa có test nào khẳng định hai tên trỏ đến cùng một giá trị.
- **Phương án:**
  - (A) Dùng `source_variant_id` làm tên canonical. `variant_id` chỉ là alias tương thích trong PC/SC, không phải ID thứ hai.
  - (B) Đổi toàn bộ sang `variant_id`.
  - (C) Giữ nguyên hiện trạng.
- **Khuyến nghị:** chọn **A**, như owner đề xuất.
  - Code đổi ít nhất: trường lưu trữ đã là `source_variant_id` ở SC03, SC04, SC09.
  - Ở phía code: dùng `validation_alias`/`serialization_alias` của pydantic, hoặc chỉ ghi chú, để trường `variant_id` trong SC06 và PC05 được hiểu là FK tới `SourceVariant.source_variant_id`.
  - Không tạo cột thứ hai.
- **Tác động migration:**
  - Chưa có DB và chưa có dữ liệu thật, nên không cần migrate dữ liệu.
  - Nếu đổi tên trường Python ở SC06/PC05 sang `source_variant_id`, cần sửa khoảng 10 chỗ trong `src/`, cộng test và CLI.
  - Khi làm Postgres (Neon), cột FK đặt tên `source_variant_id` ngay từ đầu.
- **Test cần thêm:**
  - FK test: `ParserRun.variant_id`, `ParseRequest.variant_id`, `Chunk.source_variant_id` và `SourceScope.source_variant_id` đều phải bằng `SourceVariant.source_variant_id` của cùng một variant.
  - Test serialization: JSON chấp nhận cả alias `variant_id` nhưng luôn xuất ra tên canonical. Chỉ thêm test này nếu chọn dùng alias trong model.

### N2. ID của Parser: xác định (SC28) hay UUID (SC06/SC07/SC08)

- **Mâu thuẫn hợp đồng:**
  - SC28 ghi: "Deterministic IDs for Parser/ChunkSet/Chunk/Build use SHA-256 of canonical sorted payload including config/version and parent lineage".
  - Nhưng SC06 định kiểu `parser_run_id:UUID`, SC07 và SC08 tham chiếu `parser_run_id:UUID`, PC07 nhận `parser_run_id`.
  - SC07 còn ghi "block content/locator hash determines stable ID **under run**", tức block chỉ ổn định trong phạm vi một run.
  - DF05 yêu cầu "Owner confirms FK relationships, idempotency and canonical SHA identity".
- **Code hiện tại:**
  - `parser_run_id` là UUIDv4.
  - `block_id` băm cả `parser_run_id`, nên **không ổn định giữa các lần build** (R1).
  - `chunk_id`, `chunkset_id`, `set_hash` không phụ thuộc run UUID, nên ổn định: [ĐÃ KIỂM] trùng nhau giữa CI Ubuntu và máy Windows local cho cả 7 case có parse.
- **Phương án:**
  - (A) Theo đề xuất của owner: `parse_id:SHA256Hex = H(schema_version, source_variant_id, raw_sha256, parser_id, parser_version, parser_config_hash)` là danh tính của kết quả parse. Thêm `ParserAttempt{attempt_id:UUIDv4, parse_id, started_at, status, error?}` để ghi lại từng lần thực thi. `block_id` băm theo `parse_id`.
  - (B) Giữ UUID, chỉ sửa SC28 để bỏ "Parser" khỏi danh sách ID xác định. `block_id` băm theo lineage thay vì run UUID.
  - (C) Giữ nguyên hiện trạng.
- **Khuyến nghị:** chọn **A**.
  - Đây là cách duy nhất giữ được SC28 và DF05, đồng thời sửa R1 tận gốc.
  - Đồng thời giải được N3: khóa idempotency chính là `parse_id`.
  - Và giải được R7: retry lỗi tạm thời trở thành một attempt mới, không phải parse mới.
  - **Owner cần quyết thêm một điểm con:** khi một parse bị HOLD được khắc phục mà parser/config không đổi, thì `parse_id` có đổi không. Đề xuất: không. HOLD là trạng thái cuối của `parse_id` đó. Muốn khắc phục thì phải đổi `parser_version` hoặc `parser_config_hash`, hoặc đổi chính artifact (tạo variant mới). Như vậy giữ được quy tắc "remediation = new run" mà không cần trường ngoại lệ.
- **Tác động migration:**
  - Đổi kiểu `parser_run_id` thành SHA256Hex ở SC06, SC07, SC08, PC05 (output), PC06 (precondition) và PC07 (input).
  - Thêm schema `ParserAttempt`.
  - ST01 chuyển sang áp cho attempt, hoặc cho parse; xem N4.
  - Code: `knowledge/models.py`, `parsing.py`, `pipeline.py`, `index/models.py`, `chunking.py`, `cli.py` và test. Chưa có DB nên không phải migrate dữ liệu.
  - Mọi `block_id` đổi giá trị. `chunk_id` và `chunkset_id` **giữ nguyên**, vì lineage của chúng không chứa run ID.
- **Test cần thêm:**
  - Hai container độc lập phải cho cùng `parse_id`, cùng `block_id` và **cùng bản ghi `Chunk`**, không chỉ cùng `chunk_id`.
  - Đổi `parser_version` hoặc config thì `parse_id` phải đổi.
  - Hai attempt của cùng một input có cùng `parse_id` nhưng khác `attempt_id`.

### N3. Khóa idempotency của PC05

- **Mâu thuẫn hợp đồng:**
  - PC05 ghi "Idempotent by raw_sha256+parser_config_hash".
  - Trong khi đó SC06 quy định "Each run 1 variant", và SC03 cho phép N variant dùng chung 1 artifact.
  - PC23 có trường `idempotency_key` riêng, nhưng chưa định nghĩa.
- **Code hiện tại:**
  - Khóa là `(variant_id, artifact_id, parser_config_hash)`.
  - `artifact_id` 1:1 với SHA nhờ `ArtifactIntake` khử trùng lặp theo SHA.
  - Replay một run FAILED luôn trả `PARSE_FAILED`, không bao giờ parse lại (`parsing.py:220-225`).
- **Phương án:**
  - (A) Khóa = `parse_id` của N2-A. Hàm băm đã gồm `source_variant_id`, `raw_sha256` và config, đồng thời thêm `parser_id` và `parser_version`.
  - (B) Giữ đúng văn bản PC05: dùng chung một kết quả parse cho mọi variant có cùng bytes. Như vậy vi phạm "each run 1 variant" và dễ làm lẫn provenance.
  - (C) Giữ hiện trạng nhưng thêm `parser_version` vào khóa.
- **Khuyến nghị:** chọn **A**.
  - Lý do: khóa hiện tại không trực tiếp chứa `parser_version`. Hiện chưa lỗi vì `config_hash` của cả hai adapter đã băm `parser_id` và `parser_version` [ĐỌC CODE `pdf.py:92-100`, `html.py:89-92`]. Nhưng điều này chỉ là quy ước của adapter. Một adapter mới quên băm version thì nâng phiên bản xong vẫn nhận kết quả cũ. Đưa version vào thẳng `parse_id` để bỏ sự phụ thuộc vào quy ước này.
  - Ở V3.2, ghi rõ: idempotency key = `parse_id`. Bytes trùng nhau giữa các variant có thể dùng chung cache extraction ở tầng adapter, nhưng không dùng chung danh tính.
- **Tác động migration:** đi kèm N2. Thay `ParserRunRepository.find(...)` bằng `get_by_parse_id`.
- **Test cần thêm:**
  - Hai variant khác nhau trỏ cùng một artifact phải ra hai `parse_id` khác nhau, mỗi `Chunk` mang đúng `source_variant_id` của mình.
  - Đổi `parser_version` thì phải ra parse mới.
  - Lỗi tạm thời ở attempt 1 thì attempt 2 được phép chạy, trong giới hạn số lần cấu hình theo ER05 (xem R7).

### N4. Thứ tự giữa ST01 và QA (PC06)

- **Mâu thuẫn hợp đồng:**
  - ST01 chỉ có `QUEUED→RUNNING→PARSED|FAILED|HOLD`, với guard "Hash/content gate validates raw before PARSED; critical loss → HOLD".
  - PC06 lại cần một run đã có nội dung sạch để đánh giá, theo precondition "ParserRun and clean content exist".
  - Hợp đồng không nói QA chạy trước hay sau khi run được gán PARSED.
- **Code hiện tại:**
  - `ParserService` trả về `CanonicalDocument` khi run đang RUNNING.
  - `IngestionPipeline` chạy QA rồi mới chuyển sang PARSED hoặc HOLD.
  - PARSED, HOLD và FAILED đều là trạng thái cuối.
  - Chunker chỉ nhận run PARSED.
- **Phương án:**
  - (A) Giữ hiện trạng. V3.2 ghi rõ "PARSED = extraction thành công và PC06 không HOLD; PC05 trả về document khi run còn RUNNING".
  - (B) Thêm trạng thái `EXTRACTED`: `RUNNING→EXTRACTED→PARSED|HOLD`.
  - (C) Cho phép `PARSED→HOLD`. Cách này mở ra khả năng chunk trong khoảng hở giữa hai trạng thái, nên không nên dùng.
- **Khuyến nghị:**
  - **A** cho M1 và M2 vì đơn giản, không đổi máy trạng thái.
  - Nếu chọn N2-A thì làm **B** cho `ParserAttempt`. Khi có Postgres, run bị kẹt ở RUNNING (crash giữa parse và QA) cần trạng thái rõ ràng và lease/timeout. Hiện tại replay một run RUNNING vẫn được pipeline hoàn tất [ĐỌC CODE `pipeline.py:67`].
- **Tác động migration:** phương án A không đổi gì. Phương án B thêm một giá trị enum và một cạnh chuyển trạng thái.
- **Test cần thêm:**
  - Mô phỏng crash sau khi parse, trước QA: lần ingest sau phải hoàn tất run đó và không tạo run thứ hai.
  - `ParserService.parse` đứng riêng (không qua pipeline) không bao giờ để lại run ở trạng thái PARSED.

### N5. Lỗi chuyển trạng thái không hợp lệ không có mã ER

- **Mâu thuẫn hợp đồng:** T25 yêu cầu "invalid transition typed error", nhưng ER01–ER24 không có mã nào cho trường hợp này.
- **Code hiện tại:**
  - Dùng `IllegalTransitionError` nội bộ, không phải `ContractError`.
  - CLI chỉ bắt `ContractError` (`cli.py:47`, `:121`), nên nếu lỗi này xảy ra thì người dùng thấy traceback. Lỗi chỉ xảy ra khi có bug, vì không có input nào từ bên ngoài dẫn tới đó.
- **Phương án:**
  - (A) Giữ lỗi nội bộ. V3.2 ghi rõ đây là lỗi lập trình, ra ngoài API thành 500 kèm envelope chung, không bao giờ là mã nghiệp vụ.
  - (B) Thêm một mã ER công khai, ví dụ `STATE_TRANSITION_INVALID`.
- **Khuyến nghị:** chọn **A**. Lỗi này không phải do người dùng gây ra, và công khai nó thì lộ chi tiết nội bộ. Khi có HTTP (PC01/PC02), ánh xạ thành 500 kèm `trace_id`. ER01–ER24 chưa có mã chung cho lỗi nội bộ, nên V3.2 cần thêm một mã như `INTERNAL_ERROR`; xem V32-08.
- **Tác động migration:** không có.
- **Test cần thêm:** khi có tầng HTTP, `IllegalTransitionError` phải ra 500 với envelope DF12, không lộ tên trạng thái trong `message`.

### N6. PC07 gặp `parser_run_id` không tồn tại

- **Mâu thuẫn hợp đồng:** PC07 chỉ liệt kê `CHUNK_CONFIG_INVALID;SCOPE_DISALLOWED;CRITICAL_CONTENT_LOSS`.
- **Code hiện tại:**
  - Run không tồn tại trả `INPUT_INVALID`.
  - Run không ở trạng thái PARSED, kể cả HOLD, trả `CRITICAL_CONTENT_LOSS`.
- **Phương án:**
  - (A) Bổ sung `INPUT_INVALID` vào danh sách lỗi của PC07.
  - (B) Dùng `VARIANT_NOT_FOUND`. Không phù hợp vì sai đối tượng.
  - (C) Thêm `PARSE_NOT_FOUND`.
- **Khuyến nghị:**
  - Chọn **A**.
  - Đồng thời **tách lỗi cho run HOLD sang `QUALITY_HOLD`** (xem R2). ER06 đã có mã này và T06/T32 dùng đúng chữ "QUALITY_HOLD".
- **Tác động migration:** nhỏ, khoảng 1 dòng ở `chunking.py:138-143` và 2 assert trong test T06. Thay đổi mã lỗi công khai, nên ghi vào change-log V3.2.
- **Test cần thêm:** `parser_run_id` không tồn tại trả `INPUT_INVALID`; run HOLD trả `QUALITY_HOLD`; run FAILED trả `CRITICAL_CONTENT_LOSS` hoặc `PARSE_FAILED` (owner chọn).

### N7. PC05 gặp `parser_config_hash` không biết

- **Mâu thuẫn hợp đồng:** PC05 liệt kê `HASH_MISMATCH;PARSER_UNSUPPORTED;PARSE_FAILED;CRITICAL_CONTENT_LOSS`, không có mã cho config lạ. ER09 có `CONFIG_MISMATCH` nhưng ánh xạ tới PC07–PC14.
- **Code hiện tại:** trả `PARSER_UNSUPPORTED`, dùng chung với trường hợp MIME không hỗ trợ.
- **Phương án:**
  - (A) Giữ `PARSER_UNSUPPORTED` và ghi rõ trong V3.2.
  - (B) Dùng `CONFIG_MISMATCH` và mở rộng ER09 sang PC05.
- **Khuyến nghị:** chọn **B**.
  - Hai lỗi này cần xử lý khác nhau. Config lạ là lỗi cấu hình phía vận hành; MIME không hỗ trợ là đặc điểm của nguồn.
  - Gộp làm một sẽ khiến admin không phân biệt được lỗi nằm ở nguồn hay ở triển khai.
  - Phương án A cũng chấp nhận được nếu owner muốn hạn chế sửa ER.
- **Tác động migration:** nếu chọn B, sửa khoảng 1 nhánh ở `parsing.py:114-120`, tách điều kiện config và điều kiện MIME. Thêm 1 test.
- **Test cần thêm:** config hash lạ trả `CONFIG_MISMATCH`; MIME không khớp trả `PARSER_UNSUPPORTED`. Hai trường hợp phải tách biệt.

---

## 3. Phát hiện mới trong lần review này (ngoài N1–N7)

| # | Phát hiện | Bằng chứng | Mức độ |
|---|---|---|---|
| **R1** | `block_id` phụ thuộc run UUID. Hai lần build cho `Chunk` cùng `chunk_id` nhưng khác `block_ids`. Khi lưu vào Postgres theo khóa `chunk_id`, bản ghi "immutable" sẽ bị ghi đè bằng nội dung khác. | [ĐÃ KIỂM] script kiểm tra: `block_ids equal across runs: False`, `chunk_ids equal: True`, `Chunk records equal: False`, trường khác nhau là `{'block_ids'}`. Test PC07 hiện chỉ so `chunk_ids` nên không phát hiện được. | **Phải sửa trước khi có adapter lưu trữ** (M2 index). Sửa qua N2-A. |
| **R2** | Mã `QUALITY_HOLD` được khai báo nhưng không bao giờ được trả ra. Chunk một run HOLD trả `CRITICAL_CONTENT_LOSS`. | [ĐỌC CODE] grep chỉ thấy `QUALITY_HOLD` ở `errors.py`. Test T06 assert `CRITICAL_CONTENT_LOSS` (`test_t06_t36_tables.py`, test `incomplete_table_is_held`). | Trung bình. Sửa cùng N6. |
| **R3** | Bảng PDF **không kẻ đường** bị làm phẳng thành PARAGRAPH, nhãn nhóm gộp bị mất, mà QA vẫn **PASS**. Đây đúng là no-go "No flattening that drops material qualifier" của T36. | [ĐÃ KIỂM] PDF synthetic bảng không viền cho các block `('PARAGRAPH','Undergraduate IELTS 6.0 (1)')` và `('PARAGRAPH','GPA 3.0')` (mất nhãn "Undergraduate"). QA `SYN_PDF_TABLE_V1` cho kết quả `PASS []`. | **Blocker trước khi đưa PDF thật vào**. Xem mục 4. |
| **R4** | Chunker nhận `build_mode=CANDIDATE_BUILD` mà không kiểm admission. `allowlisted_spans` do caller tự truyền vào. | [ĐÃ KIỂM] `CANDIDATE_BUILD accepted by chunker: True`. `build_mode` không được đọc ở đâu trong `src/`. | Chưa gây hại ở M1 vì chưa có admission. **Phải fail-closed trước hoặc trong M2** (PC04/T07). |
| **R5** | Không chuẩn hóa Unicode (NFC) ở bất kỳ đâu trong `src/`. Text tiếng Việt dạng NFD và NFC sẽ cho `clean_sha256` khác nhau và token BM25 khác nhau. | [ĐỌC CODE] grep `unicodedata\|NFC` trong `src` không có kết quả. | **Owner cần quyết trước M2** (BM25), vì quyết định này làm thay đổi định nghĩa `clean_sha256`. |
| **R6** | Bằng chứng của T06 và T36 chưa đủ theo cột "Evidence requirement": test so một tập cell viết cứng trong code, không so với một file expected cell→header/bbox. Fixture T36 có 7 dòng, trong khi hợp đồng mô tả "31-row-like". | [ĐỌC CODE] `tests/test_t06_t36_tables.py`; `scripts/generate_fixtures.py` (khoảng dòng 93-107). | Trung bình. Xem mục 5. |
| **R7** | Một parse FAILED không bao giờ được thử lại với cùng input. Điều này mâu thuẫn với ER05 "Only transient parser provider fault retried by worker <= configured attempts". | [ĐỌC CODE] `parsing.py:220-225`; test `test_failed_parse_is_not_silently_retried`. | Thấp ở M1. Sửa qua `ParserAttempt` (N2-A). |

---

## 4. Giới hạn của fixture và parser: chấp nhận được ở M1 hay là blocker

| Giới hạn | Hiện trạng | Có chấp nhận ở M1 không | Blocker trước… | Điều kiện để gỡ |
|---|---|---|---|---|
| Fixture PDF chỉ ASCII không dấu | Font mặc định của reportlab không có glyph tiếng Việt. Fixture HTML có dấu đầy đủ (T32 PASS với text tiếng Việt). | **Có**. M1 kiểm cấu trúc bảng, không kiểm trích xuất chữ có dấu. | **Trước khi ingest PDF thật** (corpus pilot) và trước beta. | Fixture PDF có nhúng font Unicode (ví dụ DejaVu/Noto, license phải cho phép đưa lên repo) với chữ có dấu, dạng dựng sẵn và tổ hợp. Kèm quyết định NFC (R5). Test so text trích ra với chuỗi expected sau NFC. |
| Bảng PDF không kẻ đường | `find_tables` chỉ dùng chiến lược `lines`. Bảng không viền bị làm phẳng **một cách im lặng** (R3). | **Có, với điều kiện ghi rõ** "M1 chỉ hỗ trợ bảng có kẻ đường". Toàn bộ fixture M1 đều có viền. | **Trước khi ingest PDF thật**. Đây là blocker cứng: lỗi không gây HOLD nên vượt qua QA. | Ít nhất một trong hai: (a) `QAProfile.expected_table_count` lấy từ intake hoặc manual capture (giống `expected_list_count` cho HTML), trích ít bảng hơn thì HOLD; (b) heuristic phát hiện dòng dạng bảng ngoài vùng bảng, phát hiện thì WARN/HOLD. Cả hai đều là lựa chọn triển khai (CONTRACT_NOTES mục a), không đổi hợp đồng frozen. Fixture âm: bảng không viền phải ra HOLD. |
| Bảng HTML bị HOLD | Parser HTML gặp `<table>` thì sinh finding CRITICAL `HTML_TABLE_UNSUPPORTED` và HOLD, không làm phẳng. | **Có**. Đây là cách fail-closed đúng tinh thần ER06. | **Trước beta**, nếu có nguồn được duyệt chứa bảng HTML. Khi chưa có parser HTML table thì những nguồn đó không thể vào index. Cần đếm số nguồn bị ảnh hưởng trong corpus manifest; tôi chưa đếm trong lần review này. | Parser HTML table dùng chung `TableContextSpec` (rowspan/colspan, `<th scope>`, `<caption>`). Fixture có ô gộp và ghi chú, thêm test mức T06 cho HTML. |
| Header/nhãn hàng PDF khai qua cấu hình (`pdf_h1_r1`, `pdf_h2_r1`) | Không tự đoán, cấu hình nằm trong config hash. | **Có**. | Trước khi có corpus nhiều mẫu bảng: cần quy trình gán profile cho từng nguồn. | Gán profile theo từng variant trong registry, và có bước QA người kiểm mẫu (PC06 "sampled human review distinct"). |

---

## 5. Đối chiếu CI, fixture và 7 T-ID đã báo PASS

### CI và fixture [ĐÃ KIỂM]

- PR #1 vẫn OPEN, `mergeable: MERGEABLE`, head `9550248…`. Không có commit mới sau lần báo cáo trước.
- Run 40653447757 (`pull_request`, đúng head SHA):
  - Hai job `lint, types, tests (synthetic only)` và `gitleaks secret scan` đều `SUCCESS`.
- Artifact `test-reports` tải về từ CI:
  - `junit.xml`: `tests="40" failures="0" errors="0" skipped="0"`.
  - `contract_results.md`: `T-ID summary: {'PASS': 7, 'FAIL': 0, 'NOT_RUN': 29}`.
  - `e00_smoke.json`: `mode=SANDBOX_DEV`, `non_benchmark=true`, 10 case, `mismatches=0`.
- Fixture: 12 file trong `fixtures/synthetic/` được git theo dõi (10 fixture, `registry.json`, `MANIFEST.json`). Bước `verify-fixtures` của CI PASS. `.gitattributes` để `-text`, nên SHA không đổi giữa Windows và Linux.
- **Tính tái lập giữa hai máy:** so smoke CI (Ubuntu) với smoke chạy lại trên Windows local.
  - `clean_sha256`, `chunkset_id` và `set_hash` trùng 7/7 case có parse.
  - `parser_run_id` khác nhau, đúng như mong đợi vì là UUIDv4.

### Đánh giá từng T-ID PASS

Cột "Test (CI)" là số test gắn marker T-ID đó trong `contract_results.json` của CI; tất cả đều `passed`.

| T-ID | Test (CI) | Hợp đồng yêu cầu (tab 70) | Đánh giá | Đã đủ bằng chứng? |
|---|---|---|---|---|
| T03 | 3 | Alias SRC056_SUP1, SRC178 không tồn tại, không tự thêm, không làm tăng số nguồn | Assert `source_count` không đổi (=4), alias trả về đúng SRC056, SRC178 trả `SOURCE_NOT_FOUND`, variant sai nguồn trả `VARIANT_NOT_FOUND`. | **Đủ** |
| T04 | 3 | Đổi 1 byte, khôi phục từ ZIP, quarantine kể cả khi trùng tên file, không chọn bytes theo tên file | Có đủ: lật 1 bit, khôi phục ZIP, quarantine dù cùng tên file, giữ nguyên bản gốc, parser tự tính lại SHA. | **Đủ** |
| T05 | 4 | MIME/magic không hỗ trợ, PDF hỏng; không có run PARSED; không READY im lặng | ZIP và HTML khai là PDF trả `PARSER_UNSUPPORTED` và không tạo run; PDF bị cắt cụt trả `PARSE_FAILED` với run FAILED và không có document. | **Đủ** (lưu ý R7 về retry) |
| T06 | 5 | Bảng 6 nhóm có ô gộp và footnote; map cell→header; so **expected physical geometry**; nếu không thì QUALITY_HOLD | Đã kiểm map cell→header/nhóm, ô gộp, ô trống, bbox nằm trong vùng bảng, chunk mang ghi chú; thiếu ghi chú hoặc thiếu header thì HOLD. Hai điểm chưa đạt: tọa độ chỉ được so tương đối, không so với một file expected; mã lỗi khi chunk run HOLD là `CRITICAL_CONTENT_LOSS`, không phải `QUALITY_HOLD` (R2). | **Một phần.** Đề xuất ghi chú `PASS (evidence partial: R2, R6)`. |
| T25 | 3 | QUEUED→RUNNING→HOLD; chặn PARSED sau omission; lỗi typed | Đã kiểm bảng chuyển trạng thái, trạng thái cuối, chặn PARSED khi có critical, và luồng thật thiếu ghi chú ra HOLD. | **Đủ** (lỗi typed là lỗi nội bộ, xem N5) |
| T32 | 2 | Bỏ phần extension chèn vào, giữ provenance và số lượng; thiếu một list thì QUALITY_HOLD | Đã kiểm: loại phần bị chèn có ghi finding WARN, `capture_ref` đúng SHA, 4 list đúng section, chunk không chứa phần bị chèn, thiếu một list thì `qa.status=HOLD`. Mã lỗi `QUALITY_HOLD` chưa được assert (R2). | **Đủ về hành vi**; chênh lệch tên mã lỗi như T06 |
| T36 | 3 | Bảng **"31-row-like"**, header gộp, ghi chú ở trang khác; **expected page/bbox/cell-map fixture**; trích dẫn được tọa độ gốc | Đã kiểm header 2 tầng, rowspan/colspan, ghi chú ở trang 2 đi theo từng nhóm hàng, locator có trang 1 và 2, ghi chú nằm ngoài allowlist thì fail-closed. Chưa đạt: fixture chỉ 7 dòng; không có file expected bbox; chưa kiểm "bảng kéo dài qua 2 trang" (chỉ có ghi chú nằm ở trang 2). | **Một phần.** Đề xuất ghi chú `PASS (evidence partial: R6)`. |

**Kết luận mục 5:**
- Không T-ID nào trong 7 cái bị FAIL.
- Về **hành vi chính** cả 7 đều đúng. Tuy vậy T06 và T36 chưa đạt đủ cột "Evidence requirement" của tab 70. Đề xuất giữ PASS trên CI nhưng ghi chú "evidence partial" trong báo cáo M1, cho đến khi bổ sung:
  - file expected cell→header→bbox dạng JSON cho mỗi fixture bảng, test so sánh với dung sai ±0.5pt;
  - fixture T36 có từ 25 dòng trở lên với bảng kéo dài sang trang 2, header lặp lại;
  - assert `QUALITY_HOLD` sau khi sửa R2.
- **29 T-ID NOT_RUN giữ nguyên NOT_RUN:** T01, T02, T07–T24, T26–T31, T33–T35. Không có test nào cho các T-ID này. Không có T-ID nào được chuyển trạng thái trong lần review này.

---

## 6. Owner cần quyết gì (không làm gì cho đến khi có xác nhận)

1. Duyệt các khuyến nghị N1–N7, đặc biệt điểm con của N2 (HOLD được khắc phục mà không đổi parser/config thì `parse_id` có đổi không).
2. Quyết định NFC (R5) trước khi viết tokenizer BM25 cho M2.
3. Chấp nhận phân loại blocker ở mục 4: bảng không kẻ đường và PDF tiếng Việt là blocker trước khi ingest PDF thật, không phải blocker của M2 synthetic.
4. Quyết định có sửa R1, R2, R4, R6 trong PR #1, hoặc PR riêng "M1-fix", trước khi merge hay không. Đề xuất: sửa trên PR riêng sau khi V3.2 được duyệt, vì R1 phụ thuộc N2.
