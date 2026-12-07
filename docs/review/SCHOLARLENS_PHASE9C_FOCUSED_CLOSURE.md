# ScholarLens — Phase 9C Focused Closure (F1, F2)

**Trạng thái:** `PHASE9C_LOCAL_ACCEPTED_WITH_LIMITATIONS` · 07/12/2026. Phase 9C kết thúc trong phạm vi local; xem mục [Đóng Phase 9C](#đóng-phase-9c-local-accepted-with-limitations)

| Mục | Giá trị |
|---|---|
| Nhánh | `deploy/gcp-dev-v1.2` (local, chưa push) |
| Vòng 1 | Đầu vào `ce1984b` + `SCHOLARLENS_PHASE9C_CODEX_REREVIEW.md`; code **`75c63e3`**, tài liệu `40321ad` |
| Focused review vòng 1 | `CHANGES_REQUIRED`: `docs/review/SCHOLARLENS_PHASE9C_FOCUSED_CODEX_REVIEW.md` (F1-A, F2-A, F2-B), checklist tab `87_Phase9C_Focused_Closure` |
| Vòng 2 (remaining F1/F2) | Code **`2681071`**, tài liệu `b3f2bfe`. Xem mục [Vòng 2](#vòng-2-remaining-f1f2-closure-2681071) |
| Focused review vòng 2 | `CHANGES_REQUIRED`: mục "Vòng 2" của cùng báo cáo Codex (F1-A authority, High; F2-C, Low) |
| Vòng 3 (approval boundary & provenance) | Code **`2dd8b0b`**, tài liệu `36e093e`. Xem mục [Vòng 3](#vòng-3-approval-authority-và-empty-evidence-provenance-2dd8b0b) |
| Focused review vòng 3 | `CHANGES_REQUIRED`: mục "Vòng 3" của cùng báo cáo Codex. F2 **CLOSED**; F1-D (High): approval chưa ràng buộc dữ liệu thật của index |
| Vòng 4 (final F1 binding) | Code **`349acb9`**, tài liệu `9a25251`. Xem mục [Vòng 4](#vòng-4-approval-ràng-buộc-dữ-liệu-được-seal-349acb9) |
| Focused review vòng 4 | `CHANGES_REQUIRED`: mục "Vòng 4" của cùng báo cáo Codex. Chỉ còn F1-D, Medium: so object key chính xác thay vì so đuôi `raw_uri` |
| Vòng 5 (exact object key) | Code **`5506d65`**, tài liệu `22737ff`. Xem mục [Vòng 5](#vòng-5-so-khớp-chính-xác-object-key-5506d65) |
| Focused review vòng 5 | `CHANGES_REQUIRED`: mục "Vòng 5" của cùng báo cáo Codex. Exact object key đạt; F2 `CLOSED`. F1-D còn ràng buộc ingestion run và seal tập member rỗng không cần run hợp lệ |
| Vòng 6 (ingestion run binding) | Code **`e50dce2`**, tài liệu `1fd4a05`. Xem mục [Vòng 6](#vòng-6-ràng-buộc-ingestion-run-khi-seal-e50dce2) |
| Focused review vòng 6 | **`PASS_WITH_LIMITATIONS`** cho local codebase: mục "Vòng 6" của cùng báo cáo Codex. F1-D **CLOSED**, F2 **CLOSED**. Real corpus integration và deployment **BLOCKED** |
| Baseline code local được chấp nhận | **`e50dce2`**. Không còn re-review nào mở cho Phase 9C |

Lượt này chỉ sửa hai blocker local F1 và F2. Các gate F3, F4, F5, F6 và INT-01 giữ nguyên trạng thái và **không** được đánh dấu là đạt. Ngoại lệ duy nhất là một điểm F5 nằm trong phần khóa của F1, xem bên dưới.

Các mục từ "Tái hiện" đến "Vòng 6" là kết quả người thực hiện tự kiểm. Kết luận độc lập nằm trong báo cáo Codex và được tóm tắt ở mục [Đóng Phase 9C](#đóng-phase-9c-local-accepted-with-limitations).

**Giới hạn đã giữ đúng:**
- Không push, không deploy, không CI/CD, không sửa GCP hay IAM.
- Không gọi LLM thật, không dùng embedding từ xa, không chạy ELT trên corpus thật hay đánh giá retrieval.
- Không đụng RAW, Golden, Ground Truth, QREL hay snapshot.
- Không sửa file của workstream khác.

## Tái hiện trên baseline `ce1984b`

Script `repro_f1_f2.py` (thư mục evidence) chạy trên PostgreSQL 17 + pgvector tạm. Role runtime được tạo thật bằng `bootstrap_runtime_roles`: ELT ghi bằng role `rag`, API đọc bằng role `reader`. Dữ liệu là fixture `dev_synthetic`.

| Kiểm tra (role ELT thật, index đã SEALED) | `ce1984b` | `75c63e3` |
|---|---|---|
| UPDATE text, locators của chunk | thực hiện được | `23514` (bị chặn) |
| UPDATE title tài liệu, `chunk_count` của chunk set | thực hiện được | `23514` |
| INSERT chunk mới vào chunk set đã thuộc index | thực hiện được | `23514` |
| UPDATE, DELETE embedding | thực hiện được | `23514` |
| `ALTER TABLE rag.chunk_embeddings DISABLE TRIGGER USER` (role ELT là chủ bảng) | **thực hiện được** | `42501` (không còn là chủ bảng) |
| Reader **warm** phục vụ text bị chèn | **có** | không |
| Reader **cold** (instance mới) phục vụ text bị chèn | **có** | không |
| Đổi admission (thu hồi hoặc khôi phục) | được phép | vẫn được phép |
| **F2:** model nhận 3–4 nguồn, chỉ trích E1, các nguồn không được trích bị thu hồi trong lúc sinh | `ANSWER`, 1 citation | **`ABSTAIN` `SOURCE_REVOKED`, 0 citation**, vẫn có usage |

## F1: tính toàn vẹn của index đã seal

Bảng dưới liệt kê mọi dữ liệu có ảnh hưởng tới retrieval, context hoặc citation của một index, và cách mỗi loại được bảo vệ.

| Dữ liệu | Bảo vệ (migration `0003_sealed_content_integrity.sql`) |
|---|---|
| `rag.index_members`, trạng thái và binding của index | Trigger của 0002. Trigger member giờ đọc trạng thái index bằng `FOR SHARE` (dòng 115), nên phải chờ seal đang giữ `FOR UPDATE`. Thêm chặn TRUNCATE |
| `rag.chunk_sets` (document, sha, parser, edition, `chunk_count`) | Append-only: không có UPDATE; DELETE chỉ khi không index nào giữ (dòng 29) |
| `rag.chunks` (text, `text_sha256`, locators, source locators, document, ordinal) | Append-only. Không thêm chunk vào chunk set đã có index giữ |
| `rag.chunk_embeddings` | Append-only. Không thêm embedding cho **đúng model** của index đang giữ chunk set; model khác thì được, để index của model đó dùng chung chunk set |
| `rag.embedding_models` | Không UPDATE. Không DELETE khi còn index dùng model |
| `rag.documents` | Khi đã có index giữ, chỉ được đổi `admission` (cùng `updated_at`); các trường danh tính, sha, `raw_uri`, MIME, title, URL và metadata bị khóa (dòng 94) |
| TRUNCATE | Chặn trên mọi bảng ở trên |

**Thứ tự khóa khi seal** (`commit_index`, `postgres.py:587`):
1. Khóa bảng revocation ở chế độ SHARE.
2. `FOR UPDATE` dòng index.
3. `FOR UPDATE` các chunk set thành viên (sắp theo ID).
4. `FOR UPDATE` các tài liệu của chúng.
5. Kiểm lại approval, đặt sau mọi lần chờ khóa.
6. Thêm member, rồi seal.

Writer nội dung lấy `FOR SHARE` trên chunk set hoặc dòng index mà nó phụ thuộc. Vì vậy writer chỉ có hai khả năng: commit trước seal, khi đó bước kiểm nội dung của seal thấy thay đổi và từ chối; hoặc phải chờ seal xong rồi bị từ chối vì set đã có index giữ.

**Kiểm nội dung khi seal** (dòng 186):
- số chunk khớp `chunk_count`;
- `text_sha256` khớp `sha256(text)`;
- document của chunk khớp document của chunk set;
- mỗi chunk có embedding của model index.

Seal ghi `content_digest = rag.content_digest(index)` (dòng 134). Digest băm chính text, chunk ID, document, ordinal, locators, source locators, embedding, cùng sha, title và URL của tài liệu.

**Reader:**
- **Cold** (mở index): tính lại content digest. Nếu khác thì `INDEX_CONTENT_CHANGED`; nếu index được seal khi chưa có digest thì `INDEX_INTEGRITY_UNPROVEN` (`pg_rag.py:227`). Index lịch sử không được tự duyệt.
- **Warm:** không băm lại toàn corpus trên mỗi request, mà dựa vào các bất biến trong DB.

**Quyền:**
- Role ELT không còn là chủ `rag.chunk_embeddings`. Chủ bảng là migrator, vì chủ bảng có thể tắt trigger.
- Role ELT mất quyền `CREATE` trên schema `rag`.
- HNSW theo model được tạo qua `rag.ensure_model_hnsw`: `SECURITY DEFINER`, kiểm `model_key` và chỉ tạo index theo đúng mẫu (dòng 239).

**Test** (`tests/test_phase9c_focused.py`, dùng role thật):
- 21 lệnh mutation (UPDATE, INSERT, DELETE, TRUNCATE, DISABLE TRIGGER, CREATE), tất cả bị từ chối. Admission đổi được theo cả hai chiều; quarantine được phép; role reader không ghi được. Reader warm và cold vẫn trả đúng chunk và citation như trước.
- Chunk set dùng chung giữa hai index bị khóa; embedding cho model khác vẫn thêm được.
- Race writer và seal theo **cả hai thứ tự**:
  - writer trước: seal chờ rồi báo `cannot be sealed: chunk count`, index vẫn `BUILDING`;
  - seal trước: writer chờ rồi nhận `23514` cho cả chunk lẫn member; index `SEALED` phục vụ bình thường.
- Reader cold từ chối nội dung bị sửa bằng cách vượt trigger (superuser `session_replication_role=replica`), và từ chối index không có digest.
- Mọi bảng `rag` do `sl_migrator` sở hữu; role ELT không có `CREATE`.

**F5, chỉ phần liên quan tới khóa của F1:** quyết định seal kiểm approval **sau** mọi lần chờ khóa trong transaction commit. Các điểm F5 khác vẫn mở: kiểm policy sát mỗi batch outbound, và sau read/parse kéo dài.

## F2: thu hồi bằng chứng đầy đủ

**Phía API** (`pg_rag.py`):
- Ghi lại tập bằng chứng **thực sự được dispatch** (`dispatched`, dòng 365) cùng các tài liệu mà history phụ thuộc.
- Điểm quyết định response (dòng 371) kiểm lại **toàn bộ** tập đó, gồm cả nguồn không được trích và phụ thuộc trong history, bằng tối đa hai câu SQL trong một lần giữ lock (`_still_allowed`, dòng 386).
- Nếu có bất kỳ nguồn nào bị thu hồi, toàn bộ câu trả lời và citation bị ẩn (`SOURCE_REVOKED`), còn `usage` vẫn được trả để BFF settle.
- Mỗi câu trả lời mang `provenance` phía server: `index_id` và mọi tài liệu model đã nhận, không lấy từ citation.

**History khi dùng lại** (`_admitted_history`, dòng 401):
- Lượt assistant chỉ vào prompt nếu có `sources` do server xác minh và mọi nguồn đó còn ADMITTED; `[]` nghĩa là câu trả lời không dùng bằng chứng nào từ index.
- History khách gửi lên và câu trả lời lưu trước khi có provenance bị loại.
- Các phụ thuộc của history được tính như bằng chứng ở điểm quyết định response.

**Phía BFF:**
- `route.ts:168` lưu `deps` (provenance) cùng câu trả lời và không trả `provenance` về trình duyệt.
- `route.ts:107` dựng history bằng `historyTurn`: chỉ dùng provenance đã lưu, không dùng citation.

**Khi mở lại thread** (`threads/[id]/route.ts:31`):
- Gọi `POST /api/v1/provenance` (`http.py:337`, có assertion BFF, tối đa 200 ID, trả về tập con còn được phép trong index đang phục vụ).
- Câu trả lời RAG bị **withhold** khi: một phụ thuộc đã bị thu hồi, không còn trong index, hoặc không có provenance; hay khi API không trả lời được (fail safe).
- Withhold nghĩa là text và citation được thay bằng thông báo, `withheld: true`. Bản ghi vẫn được giữ, không xóa.
- Câu trả lời từ provider khác (Gemini, synthetic) không bị ảnh hưởng.

**Chính sách đề xuất (chờ owner nghiệm thu):** ẩn câu trả lời và citation không còn được phép hoặc thiếu provenance đáng tin; không tự xóa bản ghi lịch sử.

**Thay đổi hành vi owner cần biết:**
- Ở chế độ RAG, câu trả lời trước đó của khách không còn được đưa vào prompt (khách vẫn thấy câu trả lời trên trang). Câu hỏi trước đó vẫn được gửi.
- Câu trả lời RAG lưu trước bản sửa này (không có `deps`) sẽ hiện ở dạng bị ẩn khi mở lại thread.

**Test:**
- **Python:** ca bắt buộc "nhận A+B, chỉ trích A, thu hồi B trong lúc sinh" → ẩn toàn bộ, usage còn, B có trong provenance. Thu hồi nguồn ngoài pack thì câu trả lời giữ nguyên. Phụ thuộc history bị thu hồi trong lúc sinh thì ẩn; bị thu hồi trước thì lượt đó bị loại khỏi prompt. Khách hoặc không có provenance thì bị loại; `[]` thì được giữ. Endpoint provenance: 401 khi không có assertion, trả đúng tập con, 422 khi quá 200 ID.
- **Web** (`phase9c-focused.test.mjs`): provenance chỉ lấy từ API, không lấy từ citation; provenance sai dạng thì bị bỏ hẳn, không cắt bớt thành danh sách nhỏ hơn; ma trận withhold (bị thu hồi, thiếu provenance, check trả null hoặc ném lỗi thì ẩn mọi câu trả lời RAG, còn Gemini giữ nguyên); provenance check có assertion, redirect `error`, response có giới hạn; route chat và route thread dùng đúng helper.

**Đường `ask` (extractive)** vẫn kiểm theo các mục được trích: không có model nào nhận bằng chứng, và câu trả lời chỉ gồm câu lấy từ các mục được trích, nên tập trích dẫn chính là toàn bộ phụ thuộc.

## Hồi quy, query count, parity

| Kiểm tra | Kết quả |
|---|---|
| Python `pytest` (PostgreSQL tạm; bỏ qua hai file gold chưa track) | **582 passed** (572 + 10 test tập trung), 0 skipped. Gồm 11/11 case sanitized, replay, barrier, release gate |
| ruff, ruff format, mypy, repo hygiene | Sạch: 119 file; mypy 79; 495 file tracked, 0 vấn đề |
| Web `npm test` | **231/231** (226 + 5) |
| Web `npm run test:e2e` | **58/58** |
| `tsc`, build HUST | Sạch. Build đạt, metadata 0 vấn đề, publication vẫn PENDING |
| Số câu SQL (`perf.py`, 5×200 câu `ask`) | `ask` 3,6 → 3,6; `answer` 5 → 5 (không đổi) |
| Độ trễ local | `ask` p50 trung vị 8,14 → 6,78 ms, p95 10,87 → 8,51 (biến động giữa các lượt). `answer` p50/p95 10,88/13,68 → 10,24/12,93. `warm` 30,5 → 46,6 ms (thêm kiểm content digest khi mở). ELT 7 tài liệu 447 → 485 ms (kiểm khi seal, khóa) |
| Parity (5 câu cố định: action, answer, hits, items, chunk, doc, excerpt, span của citation) | Digest giống nhau `27ec3aa7…a07` trên `ce1984b` và bản sửa |
| gitleaks (patch `ce1984b..75c63e3`, `--redact`) | 0 phát hiện |
| UI survey | **Không chạy lại**: không có mã UI nào đổi. Phần hiển thị history bị ẩn do server thay text, đã có unit test và kiểm tĩnh |

## Vòng 2: remaining F1/F2 closure (`2681071`)

Focused review của Codex trên `75c63e3` kết luận `CHANGES_REQUIRED` với ba finding. Vòng này đóng cả ba bằng bất biến ở DB và một contract chung, không vá từng trường hợp. Chỉ sửa F1/F2 và các hồi quy trực tiếp.

### Tái hiện probe FAIL trên `75c63e3` và kết quả trên `2681071`

Script `test_repro_r2.py` (thư mục evidence `phase9c-remaining-2681071`) chạy trên cả hai tree, với PostgreSQL 17 + pgvector tạm và role runtime thật từ `bootstrap_runtime_roles`.

| Probe | `75c63e3` | `2681071` |
|---|---|---|
| F1-A: role ELT INSERT index mới ở trạng thái `SEALED` | thực hiện được | `42501` |
| F1-A: role ELT INSERT `index_members` trực tiếp | thực hiện được | `42501` |
| F1-A: role ELT `UPDATE rag.indexes SET state='SEALED'` | thực hiện được | `42501` |
| F1-A: role ELT upsert `ON CONFLICT DO UPDATE` trên `rag.indexes` | thực hiện được | `42501` |
| F1-A: seal bằng SQL trực tiếp trong khi writer chèn chunk vào set thành viên (chưa commit) | seal commit ngay, không chờ writer; set đã seal chứa chunk của writer; digest lệch | seal (`rag.seal_index` gọi trực tiếp) **chờ** writer, rồi từ chối `23514 chunk count`; index vẫn `BUILDING` |
| F2-A: lượt hỏi tiếp có 7 nguồn phụ thuộc | `422 too_long` | được nhận |
| F2-A: `trimHistory` với lượt direct provider (`sources: []`) | bỏ mất `[]`, thành lượt thiếu provenance | giữ `[]` |
| F2-B: nguồn của history bị thu hồi sau lần đọc history, trước quyết định dispatch | lượt đó **vẫn tới provider** (bị ẩn sau đó) | không tới provider; câu trả lời vẫn `ANSWER` |
| F2-B: câu trả lời lưu theo index `ix` được index `ix2` (cùng document ID) xác nhận | xác nhận cả hai tài liệu | `[]` |

### F1-A: seal được ràng buộc ở ranh giới DB

**Kiểm toán đường ghi:**
- **Trước sửa:** role ELT có `INSERT/UPDATE/DELETE` trên `rag.indexes` và `rag.index_members` (bootstrap cấp `ON ALL TABLES`). Bất kỳ đường SQL nào cũng có thể tạo, seal hoặc đổi trạng thái mà không theo thứ tự khóa của repository.
- **Trigger:** trigger seal của `0003` kiểm nội dung nhưng không tự lấy khóa; INSERT không bị kiểm trạng thái khởi tạo.
- **Các đường khác đã xem:** owner hoặc superuser (ngoài phạm vi), `ensure_model_hnsw` (không chạm lifecycle), cascade (`index_members` chỉ cascade khi xoá index `BUILDING`), TRUNCATE (đã chặn từ `0003`).

**Migration mới `0004_index_lifecycle_boundary.sql`** (không sửa migration cũ):
- **Trigger `index_created`** (BEFORE INSERT, áp dụng cho mọi role, kể cả owner): index mới phải ở `BUILDING`, không có member digest, content digest hay `sealed_at`.
- **`rag.index_lifecycle`** (thay bằng bản mới): ở bước `BUILDING → SEALED`, trigger **tự khóa** các chunk set thành viên rồi các document của chúng bằng `FOR UPDATE`, theo cùng thứ tự với job. Dòng index đã bị khóa sẵn bởi chính lệnh UPDATE. Sau đó mới kiểm và băm nội dung. Ngoài `READ COMMITTED` thì từ chối, vì snapshot cố định sẽ không thấy writer đã commit trong lúc chờ. Mọi đường có thể seal, kể cả owner, đều serialize với writer và kiểm đúng dữ liệu đã commit.
- **Thu quyền ghi trực tiếp:** migration thu `INSERT/UPDATE/DELETE/TRUNCATE` trên `rag.indexes` và `rag.index_members` khỏi mọi role không phải owner, áp dụng cho cả DB đã bootstrap trước đó. `bootstrap_runtime_roles` thu lại sau mỗi lần cấp `ON ALL TABLES`, và kiểm leak sẽ từ chối nếu role ELT còn các quyền này.
- **Đường thực thi có kiểm soát** (SECURITY DEFINER, owner là migrator, `search_path` cố định, `EXECUTE` thu khỏi `PUBLIC`; role reader không gọi được):

  | Hàm | Việc làm |
  |---|---|
  | `rag.create_index` | Tạo index `BUILDING` theo binding, hoặc trả về dòng đã có (idempotent) |
  | `rag.lock_index_for_seal` | `approval_revocations` ở chế độ SHARE, rồi index → chunk set → document `FOR UPDATE` |
  | `rag.seal_index` | Lấy cùng các khóa; kiểm binding và các revocation DB đang giữ (allowlist, epoch floor), tức phần approval mà DB kiểm được; rồi thêm members và seal. Nội dung và member digest do trigger kiểm |
  | `rag.quarantine_index` | `BUILDING → QUARANTINED` |

- **Repository:** `ensure_index`, `commit_index` và `quarantine_index` gọi các hàm trên. `commit_index` gọi `lock_index_for_seal`, rồi `assert_active()` kiểm lại approval đã ký (cửa sổ hiệu lực, revocation) sau khi chờ khóa, rồi gọi `seal_index`, tất cả trong một transaction. Mã lỗi `SL409`/`SL403` được ánh xạ về `IndexConflict`, nên ELT dừng và quarantine như trước.
- **Ranh giới approval:** chữ ký Ed25519 và cửa sổ hiệu lực của allowlist không kiểm được trong SQL. Nếu dùng credential ELT để gọi thẳng `seal_index`, đường này bỏ qua đúng bước kiểm đó ở phía job. Nó vẫn không bỏ qua được khóa, revocation, binding hay kiểm nội dung. Approval để **phục vụ** vẫn do API kiểm: synthetic thì kiểm theo bytes, các loại khác cần publication approval của owner theo đúng identity.

**Test với role thật** (`tests/test_phase9c_focused.py`):
- INSERT, INSERT `SEALED`, upsert, UPDATE seal, DELETE, TRUNCATE, members: đều `42501`.
- Role reader không gọi được `seal_index` hay `quarantine_index`.
- Owner cũng không tạo được index `SEALED` (`23514`), không seal được trong `REPEATABLE READ`.
- Gọi `seal_index` trực tiếp khi writer đang giữ khóa: seal chờ rồi từ chối. Binding sai cho `SL409`; epoch floor bị thu hồi cho `SL403`.
- Hai seal đồng thời: một `SEALED`, một `REUSED`.
- Các test race writer-first và seal-first của vòng 1 (đi qua repository), ingest/reuse, admission/thu hồi/quarantine vẫn đạt.

### F2-A: một contract history/provenance

**Contract dùng chung** (`src/sarag/app/history_contract.py` ↔ `web/lib/chat/answer-provenance.mjs`; test web đọc cả hai file và so sánh). Mỗi giới hạn tách riêng:

| Giới hạn | Giá trị | Ý nghĩa |
|---|---|---|
| `HISTORY_MESSAGES`, `HISTORY_MESSAGE_CHARS` | 6, 1500 | Ngữ cảnh prompt, không phải số dependency |
| `MAX_DEPENDENCIES` | 64 | Số tài liệu một câu trả lời được phụ thuộc: evidence + toàn bộ phần kế thừa từ history. Phải ≥ `context.max_chunks` (≤ 50), `PgRag` kiểm khi khởi tạo |
| `PROVENANCE_BATCH` | 128 | Số ID trong một request `/api/v1/provenance` |
| `REQUEST_BODY_BYTES` | 32 768 | Giới hạn byte của body `/api/v1/answer` và `/api/v1/provenance`. Trước đây dùng chung 4 KiB, nên 6 lượt history đầy không vừa. `/ask` giữ 4 KiB. Batch provenance lớn nhất vẫn vừa |
| `DOCUMENT_ID`, `INDEX_REF` | regex | ID được kiểm ở cả hai phía |

**Quy tắc:**
- Dependencies được dedupe theo ID và **gắn với index reference** (`<index_id>@<identity>`).
- Một lượt assistant luôn mang **toàn bộ** tập dependency đã lưu, không bao giờ một phần. Câu trả lời mới kế thừa toàn bộ dependency của các lượt history được dùng, nên tập này tích lũy qua nhiều lượt.
- Đi từ lượt mới nhất về trước: lượt assistant không kiểm chứng được (khách, thiếu provenance, sai dạng, index khác, nguồn bị thu hồi) bị loại **cùng câu hỏi của nó**. Lượt đầu tiên vượt giới hạn message, dependency hoặc byte sẽ cắt history tại đó: lượt ấy và mọi lượt cũ hơn bị loại nguyên vẹn.
- BFF (`fitRagHistory`) và API (`_fit_history`) áp cùng quy tắc. API còn tính cả evidence của câu hỏi hiện tại vào giới hạn 64.
- `[]` (câu trả lời của direct provider, không dùng evidence của index) được giữ, khác với thiếu trường. Đã sửa `trimHistory`.

### F2-B: một điểm quyết định cho evidence và history; ràng buộc index

- **`PgIndexSearch.authorize(chunk_ids, document_ids)`:** **một** câu SQL, tức một snapshot policy, quyết định cả evidence lẫn document của history. Cả hai đều yêu cầu index còn `SEALED`, approval chưa bị thu hồi theo ID hay epoch floor, và document còn `ADMITTED`. Câu SQL này dùng ở dispatch (ngay trước model call), ở response, và ở endpoint provenance. Không còn lần đọc history riêng nào trước đó, nên nguồn bị thu hồi trước quyết định dispatch không tới provider.
- **Provenance** gồm `index_id`, `index_ref` và `documents`. BFF lưu `deps: {index, docs}`. Lượt history gửi `sources` cùng `index`; API chỉ dùng lượt có `index == index_ref` hiện tại. Định dạng cũ (mảng không gắn index, chỉ có ở dữ liệu local của `75c63e3`) được coi là legacy nên bị ẩn.
- **`/api/v1/provenance`:** nhận `{index, documents ≤ 128}` và trả `{index_ref, admitted}`. Index khác thì không xác nhận gì (`[]`); BFF cũng từ chối response có `index_ref` khác. Policy bị thu hồi hoặc index không còn phục vụ được thì trả 503 (fail closed).
- **BFF khi mở thread:** kiểm theo từng index, theo batch ≤ 128, tối đa 8 batch. Batch lỗi chỉ ẩn các câu trả lời phụ thuộc vào nó. Dependency vượt ngân sách batch được coi là chưa biết và bị ẩn.
- **Đổi provider:** câu trả lời RAG đã lưu không bao giờ vào prompt của direct provider, vì đường đó không kiểm được (`historyFor(..., provider.name)`); nó bị loại cùng câu hỏi. Câu trả lời direct vào RAG với `sources: []`.
- **Không giữ transaction DB qua model call.** Không thêm LLM call, cache, service hay framework. Usage và settlement không đổi: câu trả lời bị ẩn vẫn báo usage.

### Test bắt buộc của F2

| # | Ca | Python (`test_phase9c_focused.py`) | Web |
|---|---|---|---|
| 1 | Hỏi tiếp có 7 nguồn phụ thuộc | Qua HTTP thật: 200, không 422. Với ID chưa biết, lượt bị loại nguyên vẹn. Ở mức `PgRag`: dùng đủ 7 | `fitRagHistory` giữ đủ 7; e2e gửi đủ 7 kèm `index` |
| 2 | Tích lũy qua nhiều lượt | Ba lượt nối nhau: `P1 ⊆ P2 ⊆ P3` | Chuỗi 10 → 30 → 60 dependency giữ nguyên |
| 3 | Tại và vượt giới hạn | 64 nhận, 65 → 422; 6 message nhận, 8 → 422; body > 32 KiB → 413. Đúng giới hạn thì giữ; vượt thì bỏ lượt và mọi lượt cũ hơn; không bao giờ cắt | 64/65; hợp hai lượt 80 > 64; số message; byte (ký tự điều khiển và tiếng Việt) |
| 4 | Thu hồi sau khi đọc history, trước quyết định dispatch | Barrier ngay trước câu `authorize`: lượt bị loại trước model call; evidence và history nằm trong **một** câu SQL | — |
| 5 | Thu hồi trong lúc sinh | `ABSTAIN SOURCE_REVOKED`, usage còn (ca A+B của vòng 1 vẫn đạt) | — |
| 6 | History hợp lệ, legacy, bị thu hồi, provenance unavailable | Hợp lệ được dùng; legacy, khách, index khác, nguồn bị thu hồi bị loại cùng câu hỏi; endpoint lỗi → 503 | Ma trận withhold theo batch và theo index; e2e: valid → hiện; revoked, index khác, API down, legacy → ẩn; bản ghi giữ nguyên |
| 7 | Cách ly người dùng, khách | Endpoint chỉ cho principal BFF | DB local: tài khoản B nhận `null` hoặc 404; khách không gửi được `sources` (422); lượt assistant của khách bị loại cùng câu hỏi |

E2E mới `web/tests/rag-history.e2e.test.mjs` chạy trên bản build production (`next start`) với DB local, session ký và một stand-in FastAPI loopback (không model, không corpus). Nó kiểm: provenance được lưu nhưng không ra trình duyệt; follow-up gửi đủ 7 dependency kèm index; hiện hoặc ẩn khi mở lại thread; 404 khi tài khoản khác đọc; history của khách.

### Hồi quy vòng 2

| Kiểm tra | Kết quả |
|---|---|
| Python `pytest` (PostgreSQL tạm; bỏ qua hai file gold chưa track) | **590 passed**, 0 skipped. Gồm 18 test tập trung và **11/11** case sanitized |
| ruff, ruff format, mypy, repo hygiene, `git diff --check` | Sạch: 120 file; mypy 80; 497 file tracked, 0 vấn đề |
| Web `npm test` (có `SARAG_TEST_PG_ADMIN_URL`) | **236/236**, 0 skip |
| Web `npm run test:e2e` | **62/62** (58 cũ + 4 mới). Trong một lượt chạy toàn bộ trước đó, test `provider failures become clear error codes…` của `v12.e2e` thất bại một lần. Chạy lại riêng `v12.e2e` đạt 22/22, chạy lại toàn bộ đạt 62/62; test này đi qua đường Gemini guest với timeout 1,5 s, không qua phần đã đổi |
| `tsc`, build HUST | Sạch; metadata 0 vấn đề, publication vẫn PENDING |
| Số câu SQL | `ask` 3,6 → 3,6; `answer` không history 5 → 5; `answer` có một lượt history **7 → 5** (history gộp vào câu quyết định) |
| Độ trễ local (3 vòng xen kẽ, cùng máy) | `ask` p50 8,62/8,88/7,23 → 8,35/8,16/7,56 ms. `answer` p50 10,74/11,74/7,12 → 12,39/11,60/8,89 ms: trung vị tăng khoảng 1 ms, nằm trong biên dao động giữa các vòng. `warm` 54/40/35 → 34/28/23 ms. ELT 7 tài liệu 402–528 → 311–408 ms |
| Parity (5 câu cố định) | Digest `27ec3aa7…a07` giống hệt trên `75c63e3` và `2681071` |
| gitleaks (patch `75c63e3..2681071`, `--redact`) | 0 phát hiện |
| UI | Không có component UI nào đổi. Phần UI bị ảnh hưởng (API thread và chat) được kiểm qua e2e production mới. Survey 76 trạng thái không chạy lại |

## Vòng 3: approval authority và empty-evidence provenance (`2dd8b0b`)

Codex vòng 2 kết luận `CHANGES_REQUIRED` với hai finding:
- **F1-A (High):** credential ELT tự gọi được đường seal mà không cần chữ ký hay thời hạn hợp lệ.
- **F2-C (Low):** RAG history có tập dependency rỗng bị mất ràng buộc index.

Vòng này chỉ sửa hai điểm đó cùng các hồi quy trực tiếp. Lỗi Unicode F2-L1 (cắt theo UTF-16 trong `trimHistory`) có từ baseline, không làm hỏng contract đang sửa, nên giữ nguyên.

### Tái hiện trên `2681071` và kết quả trên `2dd8b0b`

Script `test_repro_r3.py` và `probe_f2c.mjs` (evidence `phase9c-authority-2dd8b0b`) chạy trên cả hai tree với role runtime thật. Kịch bản F1: job đã từ chối seal (`DENY_EXPIRED` tại quyết định commit), rồi credential ELT tự gọi hàm seal.

| Probe | `2681071` | `2dd8b0b` |
|---|---|---|
| Credential ELT gọi `rag.seal_index` sau khi job từ chối | **thực hiện được** | `SL403` (`DENY_APPROVAL_MISSING`) |
| Trạng thái index sau đó | `SEALED`, reader trả `ANSWER` | `BUILDING`; không có member hay digest |
| Credential ELT tự ghi một approval record | bảng chưa tồn tại (`42P01`) | `42501` |
| API: lượt RAG có `[]` thuộc index khác vào prompt | **có** | không |
| BFF: số lần gọi kiểm provenance cho tập rỗng khi mở lại | 0 | 1 (một batch rỗng cho mỗi index) |
| BFF: câu trả lời tập rỗng bị ẩn khi API không trả lời | **không** | có |
| BFF: lượt tập rỗng gửi lại kèm `index` | **không** | có |

### F1-A: authority độc lập cho seal

**Cách enforcement hoạt động:**
- **Ai làm gì:**
  - Role ELT xây index tới `BUILDING`, nhưng **không** seal được nếu thiếu một bản ghi do authority tạo.
  - Authority là `sarag-job approve-seal` (`src/sarag/jobs/approve.py`), chạy bằng role DB riêng (`SARAG_APPROVER_DATABASE_URL`) và danh sách key tin cậy riêng (`SARAG_APPROVER_TRUSTED_KEYS`). Không có service thường trực, không có dependency mới, chỉ dùng lại Ed25519 và PostgreSQL.
- **Authority xác minh trước khi ghi:**
  - chữ ký Ed25519 bằng key nằm trong danh sách tin cậy của chính nó;
  - cửa sổ hiệu lực và epoch tối thiểu;
  - digest bytes của manifest, corpus label, `config_hash` của pipeline và index đích (`check_run`);
  - các revocation đang có hiệu lực;
  - binding digest, tính bằng cùng hàm `binding_digest` mà job dùng.

  Sai bất kỳ điều nào thì trả `AdmissionDenied` và không ghi gì. Nếu kiểm hết đều đúng, authority ghi một dòng vào `rag.seal_approvals` gồm: index, binding digest, allowlist ID, epoch, digest bản ký, key, cửa sổ hiệu lực và danh sách tài liệu được duyệt (ID, digest bytes, edition).
- **Migration `0005_seal_approval_authority.sql`** (không sửa migration cũ):
  - **`rag.seal_approvals`:**
    - append-only, kể cả với role approver: không UPDATE, DELETE hay TRUNCATE, nên không thể chuyển bản ghi sang index khác hay gia hạn;
    - `recorded_by` và `recorded_at` do DB gán, không theo giá trị người ghi khai;
    - bản ghi phải có dạng hợp lệ.
  - **`rag.seal_index`** (thay bằng bản mới), sau khi lấy khóa và kiểm revocation, yêu cầu thêm một bản ghi approval:
    - đúng index, binding digest, allowlist ID và epoch;
    - cửa sổ còn mở tại **`clock_timestamp()`**, tức thời điểm quyết định sau mọi lần chờ khóa, không phải lúc transaction bắt đầu;
    - bao phủ mọi tài liệu thành viên (ID, digest bytes, edition).

    Thiếu điều kiện nào thì trả `SL403`: `DENY_APPROVAL_MISSING`, `DENY_EXPIRED` hoặc `DENY_APPROVAL_SCOPE`. Các phần còn lại giữ nguyên: thứ tự khóa, binding, member digest, kiểm nội dung, content digest và publication gate. Cả lần seal là một transaction, nên khi thất bại không để lại trạng thái dở dang.
  - **Thu quyền:** migration thu mọi quyền ghi trên bảng và sequence mới khỏi các role không phải owner, gồm cả quyền mà default privileges của schema `rag` đã tự cấp cho role ELT. DB đã bootstrap trước `0005` vì thế cũng an toàn.
- **Bootstrap** (`approver_role=`, CLI dùng `SARAG_APPROVER_ROLE` và `APPROVER_PW`):
  - approver chỉ được `USAGE` trên schema `rag`, `SELECT` trên `approval_revocations`, `SELECT, INSERT` trên `seal_approvals`, và `USAGE` trên sequence của bảng đó;
  - role ELT bị thu quyền ghi trên approvals sau mỗi lần cấp `ON ALL TABLES`;
  - kiểm leak từ chối khi: role runtime nào có quyền ghi approvals; approver có quyền ghi ở bảng khác, có quyền DDL, hoặc có `EXECUTE` trên hàm SECURITY DEFINER; role ELT và role approver là thành viên của nhau theo bất kỳ chiều nào.
- **Job ELT** giữ nguyên luồng và vẫn kiểm approval đã ký sau khi chờ khóa (`assert_active`). Thứ tự vận hành là: authority duyệt, sau đó ELT chạy. Nếu chạy ELT trước thì job dừng ở `DENY_APPROVAL_MISSING`, index vẫn `BUILDING`; khi authority đã duyệt, chạy lại job thì seal thành công.

**Ma trận quyền DB** (đã kiểm bằng role thật):

| Quyền | ELT (`rag`) | Approver | API (`reader`) | App |
|---|---|---|---|---|
| `rag.indexes`, `rag.index_members`: INSERT, UPDATE, DELETE, TRUNCATE | không | không | không | không |
| `rag.seal_approvals`: INSERT | **không** | **có** (append-only) | không | không |
| `rag.seal_approvals`: UPDATE, DELETE, TRUNCATE | không | không (cả trigger lẫn quyền) | không | không |
| `rag.seal_approvals`: SELECT | có | có | có | không |
| `rag.approval_revocations` | SELECT, INSERT (chỉ thêm, chỉ từ chối thêm) | SELECT | SELECT | không |
| EXECUTE `create_index`, `lock_index_for_seal`, `seal_index`, `quarantine_index` | có (seal vẫn cần approval) | **không** | không | không |
| EXECUTE `ensure_model_hnsw` | có | không | không | không |
| CREATE trên schema `rag` | không | không | không | không |
| Tài liệu, chunk, embedding | ghi theo trigger `0003` | không | đọc | không |
| Thành viên của nhau | ELT ⟂ approver (bootstrap từ chối nếu có) | | | |
| Owner (`sl_migrator`) hoặc superuser | ngoài ranh giới (tin cậy) | | | |

**Acceptance test** (`tests/test_phase9c_focused.py`, role runtime thật):

| Yêu cầu | Test |
|---|---|
| ELT gọi trực tiếp seal bị từ chối | Không có approval: job dừng ở `DENY_APPROVAL_MISSING`; gọi thẳng hàm thì nhận `SL403`; trạng thái `BUILDING`, 0 member, digest null. Sau khi authority duyệt, chạy lại job thì seal thành công |
| ELT không tạo hay sửa được approval | ELT: INSERT, UPDATE, DELETE, TRUNCATE, `nextval` đều `42501`. Approver: UPDATE (chuyển index, gia hạn), DELETE, TRUNCATE bị từ chối. Approver không gọi được hàm lifecycle, không UPDATE `indexes`/`documents`, không INSERT revocation, không DDL. `recorded_by` là role approver dù người ghi khai khác |
| Thiếu, sai chữ ký, hết hạn, bị thu hồi, sai binding | 9 ca tham số hóa: chữ ký sai, key không tin cậy, hết hạn, chưa tới hạn, approval của index khác, manifest khác, cấu hình khác, allowlist bị thu hồi, epoch dưới floor. Mỗi ca đều trả đúng mã, 0 bản ghi, seal `SL403`, index vẫn `BUILDING` |
| Approval của A không dùng được cho B | `ix-a` đã seal, `ix-b` cho `DENY_APPROVAL_MISSING`. Bản ghi thiếu tài liệu cho `DENY_APPROVAL_SCOPE`. Revocation ghi sau approval vẫn thắng (`DENY_REVOKED`) |
| Hết hạn sau khi chờ khóa | Bản ghi có cửa sổ đóng sau 2 giây, seal chờ khóa của writer 3 giây, kết quả `DENY_EXPIRED`, index vẫn `BUILDING` |
| Writer/seal concurrency | Các test writer-first, seal-first, seal trực tiếp chờ writer, hai seal đồng thời của vòng 1–2 vẫn đạt (đi qua approval hợp lệ) |
| Transaction lỗi không để lại trạng thái dở dang | Mọi ca từ chối đều được kiểm lại `("BUILDING", None, None, 0)` |
| Bootstrap không khôi phục quyền sai | DB bootstrap kiểu cũ ở `0004` (có default privileges), nâng lên `0005`: ELT không có quyền ghi approvals. Bootstrap hai lần vẫn giữ nguyên. ELT và approver không là thành viên của nhau; cấp membership cho approver thì bootstrap từ chối |
| Approval synthetic ký hợp lệ vẫn build và seal | Mọi ELT trong bộ test giờ đều đi qua authority thật, gồm `test_phase7_synthetic` với role thật và 11 case sanitized. CLI `approve-seal`: thiếu credential cho exit 2; dùng credential ELT thì `InsufficientPrivilege`; dùng credential approver thì ghi được, output chỉ có định danh, rồi job seal |

### F2-C: provenance của tập rỗng vẫn gắn index

- **Response và persistence:**
  - Câu trả lời RAG không có evidence (ABSTAIN trước mọi model call) vẫn trả `{index_id, index_ref, documents: []}`.
  - BFF lưu `deps: {index, docs: []}`.
  - Thiếu `index_ref`, hoặc `index_ref` sai dạng, thì `deps` là `null`; câu trả lời bị ẩn khi mở lại và không đưa vào history.
- **History và dispatch:**
  - **Lượt RAG:** luôn mang `index`, kể cả khi tập rỗng. API chỉ dùng lượt này khi `index == index_ref`.
  - **`sources: []` không kèm `index`:** chỉ dành cho câu trả lời direct provider mà BFF đã phân loại.
  - **Tập rỗng kèm `index` sai dạng:** bị loại cùng câu hỏi, không bị coi là câu trả lời direct.
- **Mở lại thread:** mỗi index được kiểm ít nhất một lần, với batch rỗng nếu không có ID. Câu trả lời chỉ hiện khi API đã xác nhận đang phục vụ đúng index đó.
  - Kiểm qua `createProvenanceCheck`; nếu `index_ref` khác thì kết quả là `null`.
  - Index khác hoặc API không trả lời thì câu trả lời bị ẩn.
  - Legacy và thiếu identity vẫn bị ẩn; câu trả lời direct giữ nguyên.
- **Test:**

  | Tầng | Phạm vi |
  |---|---|
  | Python | ABSTAIN có `index_ref`, usage 0; lượt rỗng của index khác bị loại, cùng index được dùng, direct `[]` được dùng; endpoint trả `index_ref` cho tập rỗng |
  | Web | Response → persistence → history → dispatch; mở lại thread (index hiện tại, index cũ, legacy, direct, API lỗi hoặc ném lỗi); cutover qua check thật |
  | E2E production | Lưu `{index, docs: []}`, follow-up gửi `sources: []` kèm `index`, mở lại hiện khi đúng index, ẩn khi API phục vụ index khác hoặc mất API |

### Hồi quy vòng 3

| Kiểm tra | Kết quả |
|---|---|
| Python `pytest` (PostgreSQL tạm; bỏ qua hai file gold chưa track) | **606 passed**, 0 skipped. Gồm 34 test tập trung (thêm 15 ca authority và 1 ca F2-C) và **11/11** case sanitized, lúc này đã đi qua authority |
| ruff, ruff format, mypy, repo hygiene, `git diff --check` | Sạch: 121 file; mypy 81; 500 file tracked, 0 vấn đề |
| Web `npm test` (có `SARAG_TEST_PG_ADMIN_URL`) | **238/238**, 0 skip |
| Web `npm run test:e2e` | **63/63** (thêm ca F2-C) |
| `tsc`, build HUST | Sạch; metadata 0 vấn đề, publication vẫn PENDING |
| Số câu SQL (cùng fixture) | `ask` 3,6 → 3,6; `answer` 5 → 5; `answer` có history 5 → 5. Kiểm approval nằm trong lời gọi `seal_index` sẵn có |
| Độ trễ local (3 vòng xen kẽ) | `ask` p50 6,30/5,74/4,54 → 5,30/5,26/5,04 ms; `answer` p50 8,25/8,42/8,60 → 7,87/8,47/8,62 ms; `warm` 34,8/47,0/23,9 → 25,0/21,5/21,5 ms; ELT 418/333/247 → 338/297/311 ms. Bước `approve-seal` của operator: 23–48 ms |
| Parity (5 câu cố định) | Digest `27ec3aa7…a07` giống hệt trên `2681071` và `2dd8b0b` |
| gitleaks (patch `2681071..2dd8b0b`, `--redact`) | 0 phát hiện |
| Giữ nguyên | Parity, batch hydrate, quyết định chung cho evidence và history, follow-up 7 nguồn, giới hạn payload UTF-8, cách ly người dùng, ghi nhận provider, token budget và settlement: không đổi, test tương ứng vẫn đạt |

### Yêu cầu vận hành (OPS-01, chưa triển khai)

1. Chạy `sarag-job migrate` (`0002`–`0005`) bằng role migrator.
2. Chạy `sarag-job bootstrap-roles` với `SARAG_APPROVER_ROLE` và `APPROVER_PW` (secret mới). Role này không được là thành viên của role ELT.
3. Giữ secret `SARAG_APPROVER_DATABASE_URL` tách khỏi job ELT. `SARAG_APPROVER_TRUSTED_KEYS` là danh sách key do owner chọn cho authority.
4. Với mỗi index ID mới có version: owner ký allowlist → operator chạy `approve-seal` → chạy ELT → kiểm content digest → smoke Web/API theo contract mới → chuẩn bị rollback hoặc forward recovery. Index cũ không có approval sẽ không seal được.
5. `scripts/gcp/scholarlens-synthetic.ps1` **chưa** có approver role hay bước `approve-seal`. Cần bổ sung khi cutover (F6). Vòng này không sửa GCP hay IAM.

Vòng 4 bổ sung các yêu cầu này, xem [mục OPS-01 của Vòng 4](#ops-01-bổ-sung-từ-vòng-4-chưa-triển-khai).

## Vòng 4: approval ràng buộc dữ liệu được seal (`349acb9`)

Codex vòng 3 kết luận `CHANGES_REQUIRED`. F2 đã **CLOSED**. Blocker duy nhất còn lại là **F1-D (High)**: approval chỉ ràng buộc một chuỗi digest.
- `rag.create_index` lưu JSON binding, digest và các cột build theo tham số của role ELT mà không đối chiếu chúng với nhau.
- `seal_index` (0005) chỉ so digest đã lưu, allowlist ID và epoch.
- Kiểm scope chỉ xét `document_id`/`source_sha256`/`edition` của chunk set. Hàm không xét parser, chunking hay row `rag.documents` mà reader phục vụ.

Vòng này chỉ sửa F1-D. F2 không đổi; không mở hạng mục tối ưu nào khác.

### Tái hiện trên `2dd8b0b` và kết quả trên `349acb9`

**Kịch bản** (`test_repro_r4.py`, role runtime thật trên PostgreSQL 17):
1. Authority (role approver) ghi một approval **hợp lệ, ký đúng** cho mỗi index.
2. Role ELT giữ nguyên binding digest đã duyệt, nhưng đổi từng trường thật của index, member hoặc document.
3. Role ELT tự gọi `rag.seal_index`.

Lỗi được tái hiện đầy đủ trên baseline: không cần suy luận từ SQL.

| Biến thể (digest đã duyệt giữ nguyên) | `2dd8b0b` | `349acb9` |
|---|---|---|
| JSON binding: đổi corpus class, namespace, manifest digest | **SEALED** | `SL403 DENY_APPROVAL_BINDING` |
| JSON binding: đổi `chunking_hash`, `pipeline_config_hash` bên trong | **SEALED** | `DENY_APPROVAL_BINDING` |
| Cột `corpus_label` | **SEALED** | `DENY_APPROVAL_BINDING` |
| Cột `chunking_hash` | **SEALED** | `DENY_APPROVAL_BINDING` |
| Cột `model_key` trỏ sang model khác, đã có embedding | **SEALED** | `DENY_APPROVAL_BINDING` |
| Member có parser không được duyệt | **SEALED** | `DENY_APPROVAL_SCOPE` |
| Member có chunking không được duyệt | **SEALED** | `DENY_APPROVAL_SCOPE` |
| Hai chunk set cho cùng một document | **SEALED** | `DENY_APPROVAL_SCOPE` |
| Row document: đổi digest, MIME, title, URL, vị trí, edition | **SEALED**; reader trả `ANSWER` với title `FORGED TITLE` và URL giả | `DENY_APPROVAL_SCOPE` |
| Đối chứng: index đúng như đã duyệt | SEALED | SEALED |

### Bảng đối chiếu contract (lập trước khi sửa)

| Trường trong allowlist đã ký | Authority xác minh và lưu | Dữ liệu thật trong DB | Đối chiếu khi seal (sau khóa) | Ai đổi được trước seal | Negative test |
|---|---|---|---|---|---|
| `binding.index_id` | `check_run`; cột `index_id` | `indexes.index_id` | bằng nhau | ELT (khi tạo; bất biến sau đó) | authority "approval of another index"; "A không seal B" |
| `allowlist_id`, `approval_epoch` | `binding` + hai cột; trigger buộc khớp | `indexes.binding` | jsonb bằng nhau; revocation | ELT khi tạo | "epoch as text"; record "another allowlist/epoch" |
| Danh sách `entries` | `binding.entries_sha256` | `indexes.binding` | jsonb bằng nhau | ELT khi tạo | "approved entries" |
| `corpus_label` (= label của manifest) | `binding.corpus_label` | cột `indexes.corpus_label` + JSON | bằng nhau; NULL là sai | ELT khi tạo | "corpus label column", "… NULL" |
| `corpus_class`, `namespace` | `binding` | `indexes.binding`; `documents.raw_uri` | jsonb bằng nhau; `input_ref` nằm trong namespace | ELT | "corpus class and namespace" |
| `manifest_key`, `manifest_sha256` | `check_run` trên bytes manifest; `binding` | `indexes.binding` | jsonb bằng nhau | ELT | "manifest binding", "manifest key" |
| `pipeline_config_hash` | `check_run` với `config_hash`; `binding` | `indexes.binding` | jsonb bằng nhau | ELT | "pipeline build" |
| Chunking (thuộc pipeline đã duyệt) | `binding.chunking_hash`, `build.chunking` | `indexes.chunking_hash`, `chunk_sets.chunking_hash`/`strategy` | bằng nhau | ELT (chunk set append-only khi đã giữ) | "chunking column/in the binding"; member "chunking not approved" |
| Embedding profile | `binding.model_key`, `build.embedding` | `indexes.model_key`; `embedding_models` (provider, model, revision, dimension, config) | bằng nhau (config bỏ `batch_size`) | ELT (đăng ký model; append-only) | "embedding model column"; "registered … profile" |
| `parsers` theo MIME | `binding.parsers`; `parser_key` mỗi document | `chunk_sets.parser_key` | `= parsers[mime]` | ELT | "parser profile"; member "parser not approved" |
| `document_id` | `documents[]` (chỉ những gì job sẽ admit) | `chunk_sets`, `documents` | tra cứu theo ID; một chunk set mỗi document | ELT | "document not approved"; "second chunk set" |
| `sha256` | `documents[].sha256` | `chunk_sets.source_sha256` **và** `documents.source_sha256` | bằng nhau | ELT (document đóng băng khi đã giữ) | "bytes digest" |
| `edition` | `documents[].edition` | `chunk_sets.edition`, `documents.metadata.edition` | bằng nhau | ELT | "edition" |
| `mime` | `documents[].mime` | `documents.mime` | bằng nhau | ELT | "MIME type" |
| `input_ref` | `documents[].input_ref` | `documents.raw_uri` | đuôi `'/' + input_ref` | ELT | "input object key", "location outside" |
| Title, URL, metadata (manifest, ràng buộc qua digest) | `documents[]` | `documents.title/source_url/metadata` | bằng nhau (NULL là giá trị) | ELT | "title", "title NULL", "source URL", "metadata field" |
| `admission`, `privacy` | chỉ ghi ADMITTED + APPROVED | `documents.admission` | `= ADMITTED` (cùng trigger 0001) | policy (thu hồi) | test revocation sẵn có |
| Cửa sổ hiệu lực | `not_before`, `not_after` | — | `clock_timestamp()` | không ai | sẵn có (expiry sau lock wait) |

Ngoài contract đã ký, giữ nguyên là trust boundary của builder và F5:
- text chunk và vector có đúng với bytes nguồn hay không;
- store (bucket hoặc thư mục) chứa key;
- ngân sách remote embedding (C5, kiểm phía job).

### Cách enforcement hoạt động

- **Migration `0006_seal_binding_verification.sql`** (không sửa `0001`–`0005`):
  - **`rag.seal_approvals`:**
    - thêm `binding` (chính bản ghi mà `binding_sha256` được tính từ đó) và `build` (cấu hình chunking và embedding của pipeline đã duyệt);
    - mỗi tài liệu được duyệt có thêm MIME, `input_ref`, `parser_key`, title, URL và metadata.
  - **Trigger insert từ chối** (áp dụng cả với role approver):
    - bản ghi thiếu các phần trên;
    - trường thiếu, NULL hoặc sai kiểu;
    - `binding` không khớp với cột allowlist hoặc epoch của chính bản ghi;
    - một tài liệu được liệt kê hai lần.
  - **Bản ghi dạng 0005** không còn seal được gì nữa (`DENY_APPROVAL_MISSING`).
  - **`rag.seal_index`:** sau khi khóa xong và kiểm revocation, lọc dần cùng một tập ứng viên:
    1. `DENY_APPROVAL_MISSING`: không có bản ghi dạng mới cho index, digest, allowlist và epoch;
    2. `DENY_APPROVAL_BINDING`: `rag.approval_binds_index` so JSON binding (bằng nhau theo cấu trúc jsonb, nên thứ tự khóa và khoảng trắng không ảnh hưởng), cột chunking, model, corpus label và row `embedding_models`;
    3. `DENY_EXPIRED`: cửa sổ không mở tại `clock_timestamp()`;
    4. `DENY_APPROVAL_SCOPE`: `rag.approval_covers_members` kiểm mỗi member và row document theo bảng trên, một chunk set mỗi document. Giá trị NULL bị coi là không khớp (fail closed). Tập member là tập con của approval thì vẫn hợp lệ.
  - **Tính nhất quán:** mọi kiểm tra chạy trong transaction của seal, dưới các khóa sẵn có (index, chunk set và document `FOR UPDATE`; model và approval là append-only). Dữ liệu được so sánh chính là dữ liệu được seal.
  - **Không dùng state của session** (như temp table) trong hàm SECURITY DEFINER, để caller không thể chuẩn bị trước. `search_path` của `seal_index` có `pg_temp` ở cuối.
- **Authority (`src/sarag/jobs/approve.py`):**
  - tính `binding`/`build` từ allowlist và pipeline đã xác minh;
  - chỉ liệt kê những tài liệu mà chính hàm `check` của job sẽ admit, kèm title, URL và metadata của manifest đã ràng buộc. Ở 3/11 ca sanitized (MIME sai, edition sai, prefix RAW), phạm vi được duyệt vì thế hẹp hơn baseline;
  - từ chối manifest có trùng `document_id` (`DENY_MANIFEST_FIELDS`);
  - trả `DENY_APPROVAL_OUTDATED` khi cùng approval đã được ghi theo dạng 0005: owner phải ký lại.
- **Không đổi:** quyền và vai trò (ma trận vòng 3 vẫn đúng; hai hàm helper không phải SECURITY DEFINER và đã thu `EXECUTE` khỏi `PUBLIC`), expiry, revocation, membership bất biến, content digest, publication gate, luồng job.
- **Chi phí:**
  - Kiểm scope tuyến tính theo số member (map theo ID tính một lần):
    - 1.000 / 5.000 / 20.000 tài liệu: 15 / 63 / 269 ms;
    - kiểm 3 trường của 0005: 5 / 20 / 85 ms.
  - Bản viết đầu tiên phụ thuộc plan: ở 5.000 tài liệu mất 2,5 s. Đã sửa trước khi commit.

**Acceptance test mới** (`tests/test_phase9c_focused.py`, role runtime thật; mỗi ca từ chối đều kiểm lại index `("BUILDING", None, None, 0)`):

| Yêu cầu | Test |
|---|---|
| Index identity, manifest, corpus class và namespace, config/pipeline, parser, embedding; trường thiếu, NULL, sai kiểu, thừa | `test_the_seal_compares_the_approved_binding_with_the_index_row`: 16 biến thể, đều `DENY_APPROVAL_BINDING`. JSON cùng nội dung nhưng khác thứ tự khóa và khoảng trắng vẫn seal, reader trả `ANSWER` |
| Embedding profile đăng ký sai dưới key đã duyệt | `test_the_registered_embedding_model_must_be_the_approved_profile`: job và seal trực tiếp đều `DENY_APPROVAL_BINDING` |
| Member không được duyệt | `test_the_seal_compares_members_with_the_approved_build_and_documents`: parser, chunking, chunk set thứ hai, document ngoài approval đều `DENY_APPROVAL_SCOPE`; tập con được duyệt vẫn seal |
| Document identity, edition, metadata nguồn | `test_the_seal_compares_the_served_document_rows_with_the_approval`: 9 thay đổi row (digest, MIME, title, title NULL, URL, key, vị trí, edition, metadata), đều `DENY_APPROVAL_SCOPE`; khôi phục thì seal và phục vụ được |
| Bản ghi thiếu, NULL, trùng | `test_an_approval_record_holds_every_verified_field`: 13 dạng sai bị từ chối (`23514`), kể cả từ approver; ELT `42501` |
| Authority và canonicalization | `test_the_authority_lists_only_what_the_job_may_admit`: title/URL/key/parser khớp manifest; manifest trùng ID bị từ chối, không ghi gì |
| Nâng cấp từ bản ghi 0005 | `test_approvals_recorded_before_0006_no_longer_seal`: sau migrate thì `DENY_APPROVAL_MISSING`; cùng allowlist cho `DENY_APPROVAL_OUTDATED`; ký lại thì seal |
| Ca hợp lệ được giữ | Synthetic ký đúng; build, seal, `REUSED`; hết hạn hoặc thu hồi; concurrency writer/seal; rollback; role và bootstrap: các test vòng 1–3 vẫn đạt. Ba bản ghi viết tay trong test cũ được chuyển sang dạng 0006 |

### Hồi quy vòng 4

| Kiểm tra | Kết quả |
|---|---|
| Python `pytest` (PostgreSQL tạm; bỏ qua hai file gold chưa track) trên commit `349acb9` | **613 passed**, 0 skipped. Gồm 41 test tập trung (thêm 7) và **11/11** case sanitized |
| 11 case sanitized trên PostgreSQL với hai role thật (authority và ELT) | 11/11 đúng outcome trên cả `2dd8b0b` và `349acb9`, kết quả giống nhau: ca hợp lệ seal 1 member với locator nguyên vẹn, 10 ca từ chối không thêm member, 0 lần đọc RAW |
| ruff, ruff format, mypy, repo hygiene, `git diff --check` | Sạch: mypy 81 file; 503 file tracked, 0 vấn đề; không có CRLF |
| Web `npm test`, `npm run test:e2e`, `tsc`, build | **238/238**, **63/63**, sạch, sạch (Web không đổi trong vòng này) |
| Số câu SQL và model call (cùng fixture) | `ask` 3,6 → 3,6; `answer` 5 → 5; có history 5 → 5; 1 provider call mỗi lần `answer` ở cả hai tree. Mọi kiểm tra nằm trong lời gọi `seal_index` sẵn có |
| Độ trễ local (3 vòng xen kẽ) | `ask` p50 5,60/5,13/5,14 → 4,94/5,45/6,11 ms; `answer` p50 7,30/10,17/7,27 → 9,22/6,61/9,64 ms; ELT 379/376/373 → 360/391/364 ms; `approve-seal` 51/27/28 → 52/42/43 ms. `seal_index` (5 member) p50 3,6/3,6 → 4,0–4,4 ms |
| Parity (5 câu cố định) | Digest `27ec3aa7…a07` giống hệt trên `2dd8b0b` và `349acb9` |
| gitleaks (patch `2dd8b0b..349acb9`, `--redact`) | 0 phát hiện |

### OPS-01 bổ sung từ vòng 4 (chưa triển khai)

- **Kết quả upgrade probe của Codex (vòng 3):** một index synthetic seal hợp lệ trước `0005` vẫn `SEALED` và vẫn được phục vụ sau khi migrate, dù không có bản ghi authority nào. Migration không thu hồi seal cũ, và điều này vẫn đúng sau `0006`. Hệ quả: không được trỏ API mới vào index seal trước authority.
- **Thứ tự migrate:** `0002`–`0006`. Approval ghi trước `0006` phải được owner ký lại rồi chạy lại `approve-seal`.
- **Rehearsal bắt buộc trước cutover:**
  1. Rebuild bằng **index ID mới** có version. Không tái sử dụng ID của index pre-authority.
  2. Xác minh API phục vụ đúng index mới:
     - `index_ref` trả về khớp `<index_id>@<identity>`;
     - trong `rag.seal_approvals` có bản ghi dạng 0006 cho chính index đó, ghi bởi role approver;
     - `content_digest` khớp.
  3. Kiểm cấu hình trỏ nhầm: biến index của API, publication approval và cấu hình Web phải cùng nêu index mới. Một cấu hình còn trỏ index cũ phải bị phát hiện trong rehearsal, không được để lọt qua.
  4. Deployment Web/API theo cặp và rollback: xác minh cặp mới hoạt động với contract provenance hiện hành, rồi rehearsal rollback về cặp cũ (hoặc forward recovery) mà không trộn Web mới với API cũ.
- **Ghi chú của Codex về quyền revoke:** role ELT không có `USAGE` trên sequence `approval_revocations_revocation_id_seq`, nên không tự ghi revocation qua CLI. Lỗi này có từ baseline, không phải regression của `0005`/`0006`. OPS-01 cần xác định principal thực sự chạy thao tác revoke.
- Vòng này **không** triển khai OPS-01 và không sửa GCP, IAM hay `scripts/gcp/`.

## Vòng 5: so khớp chính xác object key (`5506d65`)

Codex vòng 4 kết luận `CHANGES_REQUIRED` với đúng một điểm của F1-D (Medium):
- `0006` chỉ so **đuôi** của `raw_uri` với key đã ký: `right(raw_uri, len + 1) = '/' || input_ref`.
- Với GCS, object key là **toàn bộ** đường dẫn sau tên bucket. Vì vậy một key có thêm tiền tố trong cùng bucket vẫn qua được kiểm tra.

Các kiểm soát khác đã được nghiệm thu và giữ nguyên. Vòng này chỉ sửa điểm này.

### Nguyên nhân

- **Hai bên lưu cùng một key:** authority lưu `input_ref` đúng như allowlist đã ký (grammar `OBJECT_KEY`). Job lưu `raw_uri = store.uri(raw_key)`: với GCS là `gs://<bucket>/<key>`, với local là file URI của `<thư mục store>/<key>`.
- **DB không xác định được key:** DB không biết store root, nên `0006` không tách được key ra khỏi URI mà chỉ so hậu tố.
- **Kẽ hở:** mọi URI kết thúc bằng `/<key đã ký>` đều được chấp nhận, gồm thêm thư mục, segment rỗng hay segment percent-encoded đứng trước key.
- **Ai khai thác được:** role ELT được UPDATE row document trước khi seal, nên ghi được một `raw_uri` như vậy.

### Tái hiện trên `349acb9` và kết quả trên `5506d65`

**Kịch bản** (`test_repro_r5.py`, role runtime thật, PostgreSQL 17):
1. Authority ghi một approval ký hợp lệ.
2. Role ELT đổi `raw_uri` của một member.
3. Role ELT tự gọi `rag.seal_index` với run đã build index.

Tôi đã tái hiện được trực tiếp, không cần suy luận từ SQL.

| `raw_uri` mới (key đã duyệt `raw/dev-synthetic-phase7/SYN-DOC-REGULATION.html`) | `349acb9` | `5506d65` |
|---|---|---|
| Không đổi (đối chứng) | SEALED, reader `ANSWER` | SEALED, reader `ANSWER` |
| `<root>/evil/<key>` | **SEALED**, ledger giữ URI giả, reader `ANSWER` | `SL403 DENY_APPROVAL_SCOPE`, `BUILDING`, 0 member, không digest |
| `<root>//<key>` (segment rỗng) | **SEALED** | `DENY_APPROVAL_SCOPE` |
| `<root>/%2E%2E/<key>` | **SEALED** | `DENY_APPROVAL_SCOPE` |
| `gs://sl-raw/<key>` (store khác store của manifest) | **SEALED** | `DENY_APPROVAL_SCOPE` |
| `gs://sl-raw/archive/<key>` | **SEALED** | `DENY_APPROVAL_SCOPE` |
| `gs://sl-raw/a/b/c/<key>` | **SEALED** | `DENY_APPROVAL_SCOPE` |
| `<root>/raw/other/<basename>` | `DENY_APPROVAL_SCOPE` | `DENY_APPROVAL_SCOPE` |
| `<root>/…/SYN-DOC-REGULATION-html` (gần giống) | `DENY_APPROVAL_SCOPE` | `DENY_APPROVAL_SCOPE` |

Như Codex đã ghi, reader không dùng `raw_uri` để lấy bytes nguồn. Vì vậy lỗi này làm ledger SEALED gắn sai locator đã ký, nhưng không làm reader trả bytes khác.

### Contract object key

| Thành phần | Contract |
|---|---|
| Object key | `input_ref` đã ký của tài liệu (và `manifest_key` đã ký của manifest). Gồm các segment `[A-Za-z0-9][A-Za-z0-9._-]*` nối bằng `/`, tối đa 400 ký tự. So sánh từng byte, không decode, không chuẩn hóa. Grammar không có ký tự nào bị store encode, nên mỗi key chỉ ứng với một object. |
| Authority | Chỉ ghi tài liệu qua `allowlist.check`: `input_ref` khớp grammar, bằng đúng entry đã ký và nằm trong namespace. Mới thêm: `check_run` từ chối `manifest_key` sai grammar. Hàm này dùng chung cho authority và job. |
| ELT | `raw_key` của manifest có cùng grammar và phải bằng `input_ref` đã ký. Job lưu `raw_uri = store.uri(raw_key)` và `manifest_uri = store.uri(manifest_key)`, đều từ cùng raw store. |
| Location | `<store root>/<key>`. GCS: `gs://<bucket>/<key>`; tên bucket không chứa `/`, nên toàn bộ phần sau bucket là key. Local: file URI của thư mục store rồi đến key; root có thể chứa ký tự đã percent-encode, giữ nguyên đúng chuỗi mà store sinh ra. |
| Store root | Cấu hình deployment (bucket hoặc thư mục), nằm ngoài contract đã ký như đã thống nhất. DB lấy root từ run được truyền cho seal: `manifest_uri` của run, bỏ đi `'/' || manifest_key` đã ký. Run phải có `manifest_sha256` bằng digest đã ký, và root phải đúng dạng `gs://<bucket>` hoặc một URI `file:///`. Nếu không thỏa, không có root. |
| PostgreSQL | Với mỗi member, `raw_uri = root || '/' || key đã duyệt`, so bằng nhau chính xác. Key phải đúng grammar và nằm trong namespace. Sai bất kỳ điều nào là `DENY_APPROVAL_SCOPE`. Kiểm tra chạy trong transaction của seal, sau các khóa sẵn có: document của member đã bị khóa `FOR UPDATE`. |

### Thay đổi source

- **`src/sarag/storage/migrations/0007_exact_object_key.sql`** (mới; `0001`–`0006` không sửa):
  - `rag.is_object_key` và `rag.store_root` là hai hàm SQL `IMMUTABLE` dùng regex với collation `C`.
  - `rag.approval_covers_members(a, members, root)` giữ nguyên các so sánh của `0006`, chỉ thay điều kiện hậu tố bằng phép so bằng chính xác.
  - `rag.seal_index` lấy root từ `p_run`; các bước khác không đổi.
  - Hàm 2 tham số cũ của `0006` bị drop.
  - Cả ba hàm mới đều không phải SECURITY DEFINER và đã thu `EXECUTE` khỏi `PUBLIC`.
- **`src/sarag/jobs/admission.py`:** `check_run` yêu cầu `manifest_key` đúng grammar `OBJECT_KEY`.
- **Test:**
  - Các lời gọi seal trực tiếp giờ truyền một run. Trước đây chúng truyền `NULL`; đường Python (`commit_index`) vốn luôn truyền run.
  - Danh sách migration được cập nhật.
  - Thêm hai test mới, xem bảng dưới.

**Hành vi thay đổi có chủ đích:**
- Seal với `p_run` là NULL, hoặc với một run không đọc manifest đã ký, sẽ không có root. Tập member không rỗng khi đó nhận `DENY_APPROVAL_SCOPE`. Index không có member vẫn seal được như baseline.
- Member nằm ở store khác store của manifest cũng bị từ chối.

### Acceptance test

| Yêu cầu của brief | Test (`tests/test_phase9c_focused.py`, role runtime thật, đường seal thật) |
|---|---|
| Key khớp hoàn toàn | Cả hai test: vị trí đúng thì seal, reader trả `ANSWER`. Kiểm thêm `raw_uri = root/key` cho mọi member trong ledger |
| Cùng basename khác thư mục; thêm prefix cùng suffix; chuỗi gần giống; nhiều cấp thư mục | `test_the_seal_compares_the_whole_object_key_with_the_approved_key`: 16 biến thể, gồm thêm thư mục, nhiều thư mục, segment rỗng, segment `%2E%2E`, cùng basename, bỏ thư mục đầu, gần giống, `/` ở cuối, `%2F`, đổi hoa thường, ký tự Unicode trông giống, root viết ở dạng decode, store khác, URI tương đối, URI rỗng, chuỗi không phải URI. Mỗi biến thể đều cho `DENY_APPROVAL_SCOPE` và `("BUILDING", None, None, 0)` |
| URI thiếu hoặc sai cấu trúc; Unicode và percent-encoding | Store local có thư mục `kho Đồ án %41 #1`: store encode root đúng một lần (`%C4%90`, `%2541`, `%23`) và vẫn seal. Root viết ở dạng decode thì bị từ chối, vì không chuẩn hóa |
| Không tin key do caller khai | Không có run; run của manifest khác; run có manifest không nằm ở key đã ký; run có manifest nằm dưới một prefix; run ngoài store. Tất cả đều `DENY_APPROVAL_SCOPE` |
| Adapter GCS | `test_a_gcs_store_seals_exactly_the_approved_object_keys` dùng `GcsBlobStore` thật với client mock, key sâu (`raw/dev-synthetic-phase7/x/y-2/…`). Bị từ chối: thêm thư mục trong cùng bucket, segment rỗng, key ngắn hơn, bucket khác, tên bucket viết hoa, và cả khi ELT tự ghi run có manifest dưới prefix (`gs://<bucket>/archive` không phải store root). Key đúng thì seal và được phục vụ |
| Test phát hiện được lỗi | Chạy hai test mới với source `349acb9`: cả hai fail ở biến thể thêm prefix (`SEALED` thay vì `DENY_APPROVAL_SCOPE`) |
| Các kiểm soát khác giữ nguyên | Toàn bộ test vòng 1–4 vẫn đạt: authority, binding, record, revocation, expiry sau chờ khóa, concurrency, rollback, bootstrap, upgrade, F2 |

### Hồi quy vòng 5

| Kiểm tra | Kết quả |
|---|---|
| Python `pytest` (PostgreSQL tạm; bỏ qua hai file gold chưa track) | **615 passed**, 0 skipped; focused **43** (thêm 2) |
| 11 case sanitized trên PostgreSQL với hai role thật | 11/11, kết quả **giống hệt** `349acb9`: ca hợp lệ seal 1 member, 10 ca từ chối không có member, 0 lần đọc RAW |
| ruff, ruff format, mypy, repo hygiene, `git diff --check` | Sạch: 115 file đã format; mypy 81 file; 504 file tracked, 0 vấn đề |
| Web `npm test`, `npm run test:e2e`, `tsc`, build | **238/238**, **63/63**, sạch, sạch (Web không đổi) |
| SQL và model call | `ask` 3,6 → 3,6; `answer` 5 → 5; có history 5 → 5; 1 provider call mỗi lần `answer` ở cả hai tree |
| Parity (5 câu cố định) | Digest `27ec3aa7…a07` giống hệt trên `349acb9` và `5506d65` |
| `seal_index` (5 member, 3 cặp xen kẽ, p50) | 5,73 / 4,50 / 3,95 → 5,46 / 4,19 / 4,38 ms; không thấy chênh lệch đáng kể |
| Độ trễ local (3 vòng xen kẽ, p50) | `ask` 6,29 / 6,49 / 6,49 → 6,52 / 5,92 / 5,92 ms; `answer` 9,74 / 8,49 / 11,13 → 10,04 / 9,96 / 10,82 ms; ELT 429 / 339 / 330 → 338 / 344 / 351 ms |
| gitleaks (patch `9a25251..5506d65`, `--redact`) | 0 phát hiện |

### OPS-01 bổ sung từ vòng 5 (chưa triển khai)

- **Thứ tự migrate:** `0002`–`0007`. Migration `0007` không đổi bảng hay quyền, và không cần ký lại approval dạng `0006`.
- **Rehearsal:** xác minh `manifest_uri` của run build là `<raw store>/<manifest_key đã ký>`, và mọi `raw_uri` của index mới là `<raw store>/<input_ref>`, với raw store đúng bucket đã cấu hình.
- **Seal thủ công**, nếu có, phải truyền run đã build index.

## Vòng 6: ràng buộc ingestion run khi seal (`e50dce2`)

Codex vòng 5 kết luận `CHANGES_REQUIRED`. Exact object key đã đạt kiểm thử độc lập; F2 vẫn `CLOSED`. F1-D còn hai điểm:
- Seal tra run chỉ theo `run_id` và `manifest_sha256`, không đối chiếu index, cấu hình pipeline hay trạng thái của run.
- Với tập member rỗng, seal không cần run hợp lệ nào: `NOT EXISTS` trên tập rỗng trả true, kể cả khi root là NULL.

Vòng này đối chiếu toàn bộ chuỗi contract **một lần**, rồi chỉ sửa ở ranh giới seal.

### Nguyên nhân

- **`0007` dùng run chỉ để lấy store root.** Run được tra bằng `run_id` và `manifest_sha256`. `index_id`, `pipeline_config_hash` và `status` của run không được kiểm, dù job vẫn ghi chúng.
- **Không có run hợp lệ vẫn seal được tập rỗng.** Bước so member là bước duy nhất dùng root.
- **Row run không được bảo vệ.** Role ELT có INSERT/UPDATE/DELETE trên `rag.ingestion_runs`, và không trigger nào giữ định danh của run. ELT đổi được index, cấu hình, manifest của một run, kể cả run mà ledger đã seal tham chiếu qua `index_members.added_run`. Run đã kết thúc cũng mở lại được (`FAILED` → `RUNNING`).
- **Seal không khóa run.** Writer của row run không phải chờ seal. Trên baseline, seal chỉ chờ run ở bước `INSERT` member (khóa khóa ngoại), tức là **sau** khi đã kiểm cửa sổ hiệu lực. Approval có thể hết hạn trong lúc chờ mà index vẫn được seal.

### Bảng đối chiếu contract (lập trước khi sửa)

Chuỗi: signed approval → verified approval → ingestion run → index → membership → seal.

| Bước | Trường | Nguồn tin cậy | Ai được ghi/đổi | Validation tại `5506d65` | Validation tại `e50dce2` |
|---|---|---|---|---|---|
| Signed approval (allowlist) | index, allowlist ID, epoch, manifest key + digest, `pipeline_config_hash`, corpus, namespace, parser theo MIME, danh sách tài liệu, cửa sổ hiệu lực | Chữ ký Ed25519 của owner key | Owner (ngoài hệ thống) | Authority (`approve.py`) và job (`admission.check_run`, `allowlist.check`) xác minh chữ ký, trusted key, manifest bytes, cấu hình, index | Không đổi |
| Verified approval (`rag.seal_approvals`) | `index_id`, `binding_sha256`, allowlist, epoch, cửa sổ, `binding`, `build`, `documents` | Authority sau khi xác minh | Chỉ role approver, append-only; `recorded_by` do DB đặt | Trigger insert kiểm cấu trúc (`0006`) | Không đổi. Là mốc so sánh cho run |
| Ingestion run (`rag.ingestion_runs`) | `run_id` | Job (`start_run`) | ELT: INSERT/UPDATE/DELETE | Phải tồn tại để có root, chỉ khi có member | Phải tồn tại cho **mọi** seal; khóa `FOR SHARE` trước mọi bước kiểm |
| | `index_id` | Job ghi `index_id` đã kiểm bằng `check_run` | ELT; trước đây đổi được | **Không kiểm** | `= a.index_id` (= `p_index_id`); bất biến |
| | `manifest_sha256` | Digest của manifest bytes job đã đọc | ELT; trước đây đổi được | `= binding.manifest_sha256` | Như trước; bất biến |
| | `manifest_uri` | `raw.uri(manifest_key)` | ELT; trước đây đổi được | Tách root (`0007`), chỉ có tác dụng khi có member | `= <root>/binding.manifest_key`, root hợp lệ, cho mọi seal; bất biến |
| | `pipeline_config_hash` | `config.config_hash` đã kiểm bằng `check_run` | ELT; trước đây đổi được | **Không kiểm** | `= binding.pipeline_config_hash`; bất biến |
| | `status`, `finished_at` | Job: `RUNNING` khi bắt đầu, kết thúc sau seal | ELT; trước đây mở lại được | **Không kiểm** | `RUNNING`, `finished_at` NULL; kết thúc đúng một lần; run đã kết thúc không đổi |
| | `started_at` | DB (`now()`) | ELT | Không kiểm | Bất biến (không dùng để quyết định) |
| Index (`rag.indexes`) | `index_id`, JSON binding, `binding_sha256`, chunking, model, corpus label | Job qua `rag.create_index` | ELT chỉ qua hàm SECURITY DEFINER; định danh bất biến (`0004`) | `approval_binds_index`: JSON binding và các cột bằng approval, model đã đăng ký đúng profile (`0006`) | Không đổi |
| Membership (`rag.index_members`) | `chunk_set_id`, `added_run` | Chỉ `rag.seal_index` ghi | Không role runtime nào ghi trực tiếp; đóng băng sau seal (`0003`) | Member khớp approval, vị trí chính xác (`0006`/`0007`); `added_run = p_run` chưa kiểm | Như trước; `added_run` giờ là run đã kiểm. Xóa run mà ledger tham chiếu bị từ chối |
| Seal (`rag.seal_index`) | `p_index_id`, `p_binding_sha256`, `p_members`, `p_run` | Do caller khai | ELT gọi trực tiếp hoặc qua job | Digest chỉ để chọn; giá trị thật được so với approval. Revocation và cửa sổ kiểm sau khóa | Thêm: khóa run, rồi `DENY_APPROVAL_RUN` trước `DENY_APPROVAL_SCOPE`, kể cả tập member rỗng |

Đối chiếu này không tìm thấy trường nào khác của chuỗi được dùng khi seal mà chưa có kiểm tra. Các giá trị caller khai (`p_binding_sha256`, `p_run`) chỉ dùng để tìm row, rồi so với bản ghi của authority.

### Tái hiện trên `5506d65` và kết quả trên `e50dce2`

**Kịch bản** (`test_repro_r6.py`, PostgreSQL 17, role runtime thật):
1. Authority ghi approval hợp lệ cho `ix`.
2. Job build các chunk set rồi dừng trước khi seal. Run của job khi đó là `FAILED`.
3. Role ELT tự ghi hoặc sửa row run, rồi tự gọi `rag.seal_index`.

Tôi đã tái hiện trực tiếp end-to-end, gồm cả việc reader phục vụ index đã seal sai.

| Ca (5 member, trừ khi ghi "rỗng") | `5506d65` | `e50dce2` |
|---|---|---|
| Đối chứng: run `RUNNING` đúng index, cấu hình, manifest | SEALED, reader `ANSWER` | SEALED, reader `ANSWER` |
| Đối chứng, tập member rỗng | SEALED | SEALED |
| 1. Không có run (`NULL`), rỗng | **SEALED** | `SL403 DENY_APPROVAL_RUN`, `BUILDING`, 0 member, không digest |
| 1. Không có run, có member | `DENY_APPROVAL_SCOPE` | `DENY_APPROVAL_RUN` |
| 2. Run ID không tồn tại, rỗng / có member | **SEALED** / `DENY_APPROVAL_SCOPE` | `DENY_APPROVAL_RUN` / `DENY_APPROVAL_RUN` |
| 3. Run của index khác, cùng manifest digest | **SEALED**, reader `ANSWER`, ledger trỏ run của `ix-other` | `DENY_APPROVAL_RUN` |
| 3. Như trên, rỗng | **SEALED** | `DENY_APPROVAL_RUN` |
| Run không gắn index (`index_id` NULL) | **SEALED** | `DENY_APPROVAL_RUN` |
| 4. Run của cấu hình pipeline khác (có member / rỗng) | **SEALED** / **SEALED** | `DENY_APPROVAL_RUN` / `DENY_APPROVAL_RUN` |
| 5. Run của manifest bytes khác (có member / rỗng) | `DENY_APPROVAL_SCOPE` / **SEALED** | `DENY_APPROVAL_RUN` / `DENY_APPROVAL_RUN` |
| 5. Manifest ở key khác, hoặc ngoài store (rỗng) | **SEALED** | `DENY_APPROVAL_RUN` |
| 6. ELT đổi `index_id`, `pipeline_config_hash` của run hợp lệ rồi seal | UPDATE được, **SEALED**, ledger trỏ run đã đổi | UPDATE bị từ chối (`23514`); run giữ nguyên nên seal hợp lệ |
| 6. ELT đổi run mà index đã seal tham chiếu (index, cấu hình, digest, URI, mở lại) | Cả 5 UPDATE được | Cả 5 bị từ chối (`23514`). DELETE bị từ chối ở cả hai tree |
| 6. ELT kết thúc run trong transaction mở lúc seal bắt đầu | Seal không chờ, **SEALED**; sau đó run là `FAILED` | Seal chờ run, rồi `DENY_APPROVAL_RUN` |
| 7. Run đã kết thúc: run `FAILED` của job đã dừng | **SEALED** | `DENY_APPROVAL_RUN` |
| 7. Run `SUCCEEDED` | **SEALED** | `DENY_APPROVAL_RUN` |
| 7. Mở lại run đã kết thúc (`FAILED` → `RUNNING`) | UPDATE được | `23514` |
| 8. Tập rỗng và không có run hợp lệ | Xem ca 1–5: **SEALED** | `DENY_APPROVAL_RUN` |
| 9. Approval hết hạn trong lúc seal chờ khóa run | Seal chờ ở bước `INSERT` member, **sau** khi đã kiểm cửa sổ: **SEALED** | Seal chờ khóa run **trước** mọi bước kiểm: `DENY_EXPIRED` |
| 9. Revocation commit trong lúc seal chờ | `DENY_REVOKED` | `DENY_REVOKED` |
| 10. Dùng lại run `SUCCEEDED` đã seal index `ix-a` | **SEALED** | `DENY_APPROVAL_RUN` |

Với mọi ca bị từ chối trên candidate, index vẫn `BUILDING`, không có member, không có member digest hay content digest. Reader không mở được index chưa seal. Index rỗng đã seal (ở cả hai tree) bị reader synthetic từ chối phục vụ với `INDEX_NOT_APPROVED_FOR_SERVING`.

### Thay đổi source

- **`src/sarag/storage/migrations/0008_seal_run_binding.sql`** (mới; `0001`–`0007` không sửa):
  - **Trigger `rag.ingestion_runs_lifecycle`** áp cho mọi writer, kể cả owner:
    - run mới phải `RUNNING`, chưa có `finished_at`;
    - `run_id`, `started_at`, `manifest_uri`, `manifest_sha256`, `pipeline_config_hash` và `index_id` không bao giờ đổi;
    - run kết thúc đúng một lần, sang `SUCCEEDED`, `PARTIAL` hoặc `FAILED` kèm `finished_at`;
    - run đã kết thúc không đổi gì nữa.
  - **`rag.approved_run_root(approval, run)`** (SQL, `STABLE`, không SECURITY DEFINER, đã thu `EXECUTE` khỏi `PUBLIC`): trả store root của run khi run thuộc index của approval, có manifest digest, cấu hình pipeline đã duyệt, manifest ở đúng key đã ký trong một store root hợp lệ, và đang `RUNNING`. Mọi trường hợp khác trả NULL.
  - **`rag.seal_index`:**
    - khóa run `FOR SHARE` ngay sau `lock_index_for_seal` (revocation, index, chunk set, document), trước mọi bước kiểm;
    - trong nhánh `BUILDING`, sau binding và cửa sổ hiệu lực, thêm bước `DENY_APPROVAL_RUN`, áp cho mọi tập member;
    - member được định vị dưới root của chính run đó (`0007`);
    - các bước khác giữ nguyên. Nhánh `REUSED` không đổi gì, nên vẫn không cần run.
- **`src/sarag/storage/postgres.py`:** chỉ sửa comment liệt kê mã lỗi.
- **Test:**
  - Các lần seal trực tiếp trong test giờ truyền một run mới của job (`_rerun`), giống một lần retry.
  - Trong test vòng 5, các run không hợp lệ giờ nhận `DENY_APPROVAL_RUN`. Riêng ca "manifest dưới một prefix" trên store local vẫn là `DENY_APPROVAL_SCOPE`: `<root>/archive` là một root local hợp lệ, member không nằm dưới nó (giới hạn local root đã biết).
  - Danh sách migration được cập nhật; thêm 4 test, xem bảng dưới.

**Hành vi thay đổi có chủ đích:**
- Seal cần run `RUNNING` của đúng index cho mọi tập member, kể cả tập rỗng.
- Khi job đã dừng (run của nó đã kết thúc), muốn seal phải chạy lại job. Lần chạy lại tạo run mới; nếu index đã seal với cùng tập member thì kết quả là `REUSED`.
- Row run giữ định danh và kết thúc một lần.
- Seal chờ writer đang giữ row run.

### Database enforcement và quyền

Probe catalog (`test_priv_r6.py`) sau `migrate` và `bootstrap_runtime_roles`:

| Role | `rag.ingestion_runs` | EXECUTE `seal_index` / `approved_run_root` / `store_root` | Sở hữu bảng `rag` |
|---|---|---|---|
| ELT | SELECT, INSERT, UPDATE, DELETE; không TRUNCATE, không TRIGGER | có / có / có | không |
| Approver | không quyền nào | không / không / không | không |
| Reader (API) | SELECT | không / không / không | không |
| App (Web) | không quyền nào | không / không / không | không |

- **Chủ sở hữu:** `rag.ingestion_runs` thuộc `sl_migrator`. Trigger lifecycle đang bật (`O`). Role ELT không phải owner, nên không tắt được trigger.
- **Loại hàm:** `seal_index` là SECURITY DEFINER duy nhất trong các hàm liên quan. `approved_run_root`, `store_root`, `approval_covers_members` và hàm trigger thì không.
- **Định nghĩa `seal_index` trên DB:**
  - khóa run `FOR SHARE` sau `lock_index_for_seal` và trước bước kiểm revocation;
  - `clock_timestamp()` được lấy sau khóa run;
  - `DENY_APPROVAL_RUN` đứng trước `DENY_APPROVAL_SCOPE`.
- **Transaction:** mọi bước kiểm chạy trong transaction của seal. Bước nào thất bại thì rollback toàn bộ.

### Acceptance test

| Yêu cầu của brief | Test (`tests/test_phase9c_focused.py`, role runtime thật, đường seal thật) |
|---|---|
| Ca 1–5, 7, 8, 10 | `test_every_seal_names_a_running_run_of_the_approved_build`. Mỗi ca chạy với 5 member và với tập rỗng; mỗi ca cho `DENY_APPROVAL_RUN` và `("BUILDING", None, None, 0)`. Các ca: không run; ID không tồn tại; run của index khác cùng manifest digest; run đã seal `ix-a`; run không gắn index; cấu hình khác; manifest bytes khác; manifest ở key khác; ngoài store; run `FAILED` của job đã dừng; run `SUCCEEDED` |
| Tập rỗng hợp lệ | Cùng test: index `ix-empty` có approval. Seal tập rỗng với run của `ix` thì bị từ chối; với run `RUNNING` của chính nó thì SEALED |
| Đường hợp lệ | Cùng test: run mới của job seal `ix`, reader `ANSWER`, mọi member ghi `added_run` là run đó |
| Ca 6 trước và sau seal | `test_a_run_keeps_its_identity_and_finishes_once`: 7 thay đổi định danh, trên run đã seal và trên run đang chạy, đều `23514`; run đã kết thúc không mở lại, không đổi kết quả, thời điểm hay counts; DELETE run đã seal bị từ chối; run sinh ra đã kết thúc bị từ chối; kết thúc thiếu `finished_at` bị từ chối; owner cũng bị trigger chặn |
| Ca 6 trong lúc seal, ca 9 | `test_the_seal_holds_the_run_it_names`: ELT kết thúc run trong transaction đang mở thì seal chờ rồi `DENY_APPROVAL_RUN`; DELETE run khi seal chưa commit thì chờ rồi bị từ chối; approval đóng trong lúc chờ khóa run thì `DENY_EXPIRED`. Revocation commit trong lúc seal chờ chỉ có trong probe (`DENY_REVOKED` ở cả hai tree); test tracked có sẵn kiểm revocation ghi trước khi seal |
| Retry theo lifecycle | `test_a_retry_seals_with_its_own_run_and_a_repeat_is_reused`: job dừng rồi chạy lại; lần chạy lại seal với run mới (`SUCCEEDED`), không dùng run `FAILED`; chạy thêm lần nữa thì `REUSED` |
| Exact object key | Hai test vòng 5 vẫn đạt (16 biến thể location, adapter GCS) |
| Test phát hiện được lỗi | Chạy 4 test mới với source `5506d65`: 3 test phòng thủ fail (`DENY_APPROVAL_SCOPE` thay vì `DENY_APPROVAL_RUN`; UPDATE định danh được phép; seal không chờ run). Test retry đạt trên cả hai tree, đúng vai trò hồi quy |

### Hồi quy vòng 6

| Kiểm tra | Kết quả |
|---|---|
| Python `pytest` (PostgreSQL tạm; bỏ qua hai file gold chưa track) | **619 passed**, 0 skipped; focused **47** (thêm 4) |
| 11 case sanitized trên PostgreSQL với hai role thật | 11/11, kết quả **giống hệt** `5506d65` |
| ruff, ruff format, mypy, repo hygiene, `git diff --check` | Sạch: 115 file đã format; mypy 81 file; 505 file tracked, 0 vấn đề |
| Web `npm test`, `npm run test:e2e`, `tsc`, build | **238/238**, **63/63**, sạch, sạch (Web không đổi) |
| SQL và model call | `ask` 3,6 → 3,6; `answer` 5 → 5; có history 5 → 5; 1 provider call mỗi lần `answer` ở cả hai tree |
| Parity (5 câu cố định) | Digest `27ec3aa7…a07` giống hệt trên `5506d65` và `e50dce2` |
| `seal_index` (5 member, 3 cặp xen kẽ, p50) | 4,90 / 5,07 / 5,15 → 5,02 / 5,94 / 4,53 ms (median 5,07 → 5,02); không thấy chênh lệch đáng kể |
| Độ trễ local (3 vòng xen kẽ, p50) | `ask` 5,79 / 5,43 / 5,39 → 6,52 / 5,50 / 5,53 ms; `answer` 8,80 / 8,43 / 7,35 → 9,11 / 8,57 / 7,49 ms; ELT 340 / 338 / 357 → 328 / 367 / 309 ms |
| gitleaks (patch `22737ff..e50dce2`, `--redact`) | 0 phát hiện |

Các kiểm soát Codex đã xác nhận được giữ nguyên: authority độc lập, binding authoritative, exact object key, membership và content digest bất biến, phân quyền DB, F2, parity, số câu SQL, số provider call.

### OPS-01 bổ sung từ vòng 6 (chưa triển khai)

- **Thứ tự migrate:** `0002`–`0008`. `0008` chỉ thêm trigger và hàm, không đổi dữ liệu hay quyền; approval dạng `0006` không cần ký lại.
- **Run cũ:** trigger chỉ áp cho thay đổi từ sau khi migrate. Run `RUNNING` còn sót lại từ job bị ngắt nên được đánh dấu `FAILED` trước cutover, để không seal nào dùng nhầm chúng.
- **Seal thủ công**, nếu có, phải truyền một run `RUNNING` của chính index, đúng manifest và cấu hình đã duyệt. Với job đã dừng, cách đúng là chạy lại job.
- **Rehearsal:** kiểm run build ở trạng thái `RUNNING` khi seal và `SUCCEEDED` sau đó; mọi member ghi `added_run` là run đó.
- **Store root local:** giới hạn đã biết, vẫn thuộc OPS-01. Rehearsal vẫn phải kiểm `manifest_uri` và mọi `raw_uri` nằm dưới raw store đã cấu hình.

## Đóng Phase 9C (local, accepted with limitations)

07/12/2026. Kết luận của independent review vòng 6 (Codex), lấy từ mục "Vòng 6 — Independent rereview ingestion run binding" trong `SCHOLARLENS_PHASE9C_FOCUSED_CODEX_REVIEW.md`:

| Hạng mục | Kết luận |
|---|---|
| Local codebase | **`PASS_WITH_LIMITATIONS`** |
| F1-D | **`CLOSED`** |
| F2 | **`CLOSED`** (từ vòng 3, vẫn giữ qua vòng 4–6) |
| Real corpus integration | **`BLOCKED`** |
| Deployment | **`BLOCKED`** |

- **Baseline code local được chấp nhận:** `e50dce2` (`e50dce2a727238264709f01ae4d14320ada18127`). Tài liệu tự kiểm của vòng 6 là `1fd4a05`.
- **Kiểm lúc freeze:** sau `e50dce2` chỉ có commit tài liệu (`git diff e50dce2 HEAD` trên `src`, `tests`, `web`, `scripts`, `pyproject.toml` rỗng); `git fsck` của repository không lỗi. Checksum của bundle full và 10 bundle tăng dần trong backup đều khớp.
- Lượt freeze không sửa source, không thêm remediation, refactor hay tối ưu.

### Evidence độc lập và evidence kế thừa

| Loại | Nội dung | Vị trí trong báo cáo Codex |
|---|---|---|
| **Độc lập.** Codex tự chạy trên worktree sạch `e50dce2`, PostgreSQL local, role runtime thật | Python **619/619**, 0 skip; focused **47/47**; sanitized PostgreSQL **11/11**; Web unit **238/238**; E2E **63/63**, 0 skip; typecheck, production build, HUST metadata gate | Regression và hiệu năng |
| Độc lập | Harness ingestion run **23/23** items trên candidate; **24/24** kết quả khớp archive candidate (`check-archive.py`, bỏ UUID, giữ trạng thái, mã lỗi, digest, `added_run`, kết quả reader) | Baseline và candidate evidence |
| Độc lập | **19** lần seal bị từ chối đều giữ `BUILDING`, 0 membership, member digest và content digest NULL | Baseline và candidate evidence |
| Độc lập | Probe `pg_blocking_pids`: finisher bị seal chặn, giao dịch khác vẫn thấy `BUILDING`, sau rollback reader trả `INDEX_NOT_SEALED` | Baseline và candidate evidence |
| Độc lập | Catalog quyền của các role; nâng DB thật từ `0007` lên `0008` giữ row cũ, bootstrap lại hai lần, migrate idempotent | Quyền DB và upgrade |
| Độc lập | Retrieval parity không đổi giữa hai tree; SQL `ask` 3,6 → 3,6, `answer` có/không history 5 → 5; 1 provider mock call mỗi `answer`; seal p50 (median) 4,60 → 4,88 ms, đo local, không phải SLO | Regression và hiệu năng |
| Độc lập | Ruff, Ruff format, mypy, hygiene, `git diff --check`, Gitleaks trên patch | Regression và hiệu năng |
| **Kế thừa.** Codex không chạy lại | Các kết quả seal sai trên baseline `5506d65`: lấy từ `r6-baseline.jsonl` trong archive của người thực hiện, Codex đối chiếu với migration `0007`. Đối chứng hợp lệ và benchmark baseline thì Codex tự chạy | Phạm vi và phương pháp |
| **Tự kiểm** của người thực hiện | Toàn bộ mục "Vòng 6" ở trên: 23 probe trên hai tree, quyền, hồi quy, độ trễ | Archive `phase9c-runbinding-e50dce2` |

Digest parity của Codex (`d60a6d12…`) khác digest của người thực hiện (`27ec3aa7…`) vì mỗi bên dùng capture path riêng; mỗi bên đều thấy digest giống nhau giữa hai tree.

### Gate còn mở (không đóng trong lượt freeze)

| Gate | Trạng thái | Phải đóng trước |
|---|---|---|
| F3: giới hạn outbound theo từng đường gọi | Mở | Kích hoạt đường outbound tương ứng (ask có cap, deadline Python generation, quota remote embedding theo approval) |
| F4: hạn thực thi BFF/API/provider, retention replay | Mở | Live generation |
| F5: policy check sát outbound; **transformation verification** (text chunk và vector đúng với bytes nguồn, parser và embedder thực sự chạy đúng profile) | Mở. Riêng quyết định seal sau khi chờ khóa đã xử lý trong F1 | Ingestion thật. Transformation verification thuộc F5/INT-01 |
| F6 / OPS-01 | Mở | Cutover |
| INT-01 | `BLOCKED`, workstream dataset | Merge tích hợp corpus |
| SEC9C-22 | `BLOCKED`, chờ owner | Corpus thật, OAuth thật, model thật, cloud |

### OPS-01 hợp nhất (trước cutover; chưa triển khai)

Gộp từ các mục OPS-01 của vòng 3–6, checkpoint remediation và residual của Codex vòng 6:

1. **Migration** `0002`–`0008` theo thứ tự, chạy cùng `sarag-job bootstrap-roles` (bắt buộc từ `0004`).
2. **Role bootstrap và authority duyệt độc lập:** role approver và bước `sarag-job approve-seal` trước ELT. Script GCP hiện chưa có role và bước này.
3. **Credential approver riêng:** `SARAG_APPROVER_DATABASE_URL` và `SARAG_APPROVER_TRUSTED_KEYS` quản lý tách khỏi secret ELT. Approval phải còn hiệu lực; approval ghi trước `0006` phải ký lại.
4. **Stale `RUNNING` runs:** chỉ đánh dấu `FAILED` sau khi xác nhận không còn job nào chạy. Retry dùng run mới. Seal thủ công, nếu có, chỉ với run `RUNNING` của đúng index.
5. **Xác minh configured store:** `manifest_uri` và mọi `raw_uri` của index mới nằm dưới raw store đã cấu hình (giới hạn store root local).
6. **Rebuild bằng index ID mới có version** (F6): index seal theo `0002`, index `LEGACY` và index seal trước `0005` không được dùng; chỉ đưa traffic khi index mới đã `SEALED`.
7. **Xác minh danh tính index đang phục vụ:** API trỏ đúng index mới (`SARAG_RAG_INDEX_ID`, `SARAG_RAG_PIPELINE`), publication approval dạng `<index>@<identity>`, kiểm cấu hình trỏ nhầm sang index cũ.
8. **Deploy Web/API theo cặp**, gồm `SARAG_RAG_GENERATION_LABEL` khớp `SARAG_GENERATION_PROVIDER`.
9. **Rehearsal rollback hoặc forward recovery** đủ Web/API/DB: rollback image không đảo DDL và dữ liệu sau migration, nên cần snapshot/schema tương thích hoặc phương án forward recovery.

Kế thừa từ remediation (`ce1984b`), vẫn thuộc cutover: role và secret replay (`SARAG_REPLAY_DATABASE_URL`), allowlist v2 do owner ký.

## Rủi ro còn lại

**F1:**
- Trước khi seal, role ELT vẫn là ranh giới tin cậy của người build: nó tạo nội dung và chọn binding. Bước kiểm khi seal bảo đảm tính nhất quán nội tại, không chứng minh nội dung đúng với bytes nguồn.
- **Vòng 3:**
  - Chữ ký và cửa sổ hiệu lực được authority độc lập xác minh, và DB kiểm lại cửa sổ khi seal. Credential ELT không còn seal được nếu thiếu approval.
  - Ai giữ credential approver cộng với một allowlist hợp lệ thì có thể duyệt. Ranh giới tin cậy là owner key, credential approver và owner DB, nên phải quản lý secret approver tách khỏi ELT.
  - DB không tự xác minh chữ ký Ed25519 mà tin bản ghi do authority ghi; đây là lựa chọn có chủ đích, để không thêm crypto vào PostgreSQL.
  - Một approval còn hiệu lực cho phép seal lại cùng index/binding sau khi job thất bại. Đây là hành vi mong muốn (retry).
- **Vòng 4:**
  - Approval giờ ràng buộc dữ liệu được seal: binding, cấu hình, embedding profile, parser, chunking, và mỗi row document (digest, edition, MIME, key, title, URL, metadata). Role ELT không còn đổi được các trường này mà vẫn seal.
  - Vẫn thuộc trust boundary của builder (F5): text chunk và vector có đúng với bytes nguồn hay không, cùng việc parser và embedder thực sự chạy đúng profile đã khai. DB kiểm được profile đã khai, không kiểm được phép tính.
  - Index seal trước `0005` vẫn được phục vụ nếu API trỏ tới nó. Đây là yêu cầu OPS-01 (index ID mới), không phải lỗi của DB.
- **Vòng 5 (object key):**
  - Với GCS, key được so toàn bộ theo cấu trúc: tên bucket không chứa `/`, nên không thể đưa thêm prefix vào key, kể cả khi role ELT tự ghi run. Bucket là cấu hình deployment, nằm ngoài contract ký; member phải nằm cùng bucket với manifest của run.
  - Với store local, ranh giới giữa root và key **không** suy ra được từ URI. Root lấy từ `manifest_uri` của run, và row đó do chính role ELT ghi. Nếu ELT ghi cả run lẫn document dưới một thư mục con (`<root>/x/<manifest_key>` và `<root>/x/<key>`), DB coi `<root>/x` là một store root khác và chấp nhận. Trường hợp này tương đương với việc chọn một bucket khác: thư mục store là cấu hình. Store local chỉ dùng cho test và máy cá nhân, không phải đích triển khai.
  - Phần còn lại như Codex đã ghi: reader không đọc nguồn qua `raw_uri`; bytes nguồn được job kiểm digest khi đọc (C3).
- **Vòng 6 (ingestion run):**
  - Row run do role ELT ghi. DB so giá trị của run với approval và giữ định danh run bất biến, nhưng không chứng minh được rằng ELT thật sự đã chạy run đó với cấu hình đã khai. Tác dụng thật của cấu hình vẫn được kiểm ở index và member: chunking, strategy, parser, profile embedding. Đây là trust boundary của builder (F5).
  - Run `RUNNING` còn sót từ một job bị ngắt vẫn là build đã duyệt của chính index đó (cùng index, manifest, cấu hình), nên một lần seal sau của index đó dùng được nó. Nó không dùng được cho index khác hay cấu hình khác. OPS-01 nên đánh dấu các run này `FAILED` trước cutover.
  - Index rỗng đã seal không có row member nào, nên ledger không ghi run của nó. Seal vẫn đòi run hợp lệ; run đó chỉ còn trong `rag.ingestion_runs` (theo `index_id`).
  - Sau khi seal, ELT vẫn kết thúc run với kết quả bất kỳ (`SUCCEEDED`, `PARTIAL` hoặc `FAILED`). Kết quả này là báo cáo của job; định danh của run không đổi.
  - Nhánh `REUSED` không cần run, vì không thay đổi gì.
  - Run và index seal trước `0008` không được kiểm lại hồi tố; OPS-01 vẫn yêu cầu index ID mới.
  - Với store local, run có manifest nằm dưới một prefix vẫn là run hợp lệ, với một root khác (giới hạn local root của vòng 5). Member không nằm dưới root đó thì bị từ chối ở bước location.
- Superuser, migrator hoặc chủ bảng có thể vượt trigger. Reader cold phát hiện qua digest; reader **warm** thì không cho tới lần mở lại.
- Thứ tự khóa (index → chunk set → document) giống nhau ở mọi đường seal. Writer giữ document rồi mới chạm chunk set (ELT ghi lại một document trong lúc một ELT khác seal) có thể deadlock với seal. PostgreSQL hủy một bên: không có trạng thái nửa vời và seal thất bại an toàn, nhưng cần chạy lại.
- Index đã seal theo 0002 không có digest nên bị giữ lại, phải build lại (thuộc F6). Migration `0004` cần chạy cùng `bootstrap_runtime_roles` khi cutover.

**F2:**
- Dữ liệu provider hoặc người dùng đã nhận thì không thu hồi được.
- Thu hồi xảy ra sau khi API đã trả response nhưng trước khi lưu: bản ghi vẫn được lưu, và bị ẩn ở lần đọc sau. Thu hồi sau lần đọc thread không làm thay đổi nội dung đang hiển thị.
- Việc ẩn khi mở thread phụ thuộc API có sẵn hay không: mất API, hoặc vượt 8 batch, thì ẩn các câu trả lời RAG liên quan.
- Câu trả lời RAG lưu ở dạng `75c63e3` (`deps` là mảng không gắn index; chỉ có trong dữ liệu local) hoặc trước F2 sẽ bị ẩn. Sau cutover sang index khác, mọi câu trả lời cũ bị ẩn và không được đưa lại vào prompt.
- Ở deployment RAG, history do trình duyệt của khách gửi không còn mang câu trả lời. Với direct provider, history của khách là văn bản do chính khách gửi, nằm ngoài ranh giới tin cậy của BFF.
- Chính sách hiển thị và lưu giữ (ẩn, không xoá; bỏ câu trả lời RAG khỏi prompt của direct provider) chờ owner nghiệm thu.

**Gate khác, không đổi:**
- F3: trước khi kích hoạt đường outbound tương ứng.
- F4: trước live generation.
- F5: trước ingestion thật; chỉ phần quyết định seal sau khi chờ khóa đã được xử lý.
- F6/OPS-01: trước cutover; cần index ID mới có version, vì cả index 0002 lẫn LEGACY đều không được phục vụ.
- INT-01: profile derivative thật và 28 lỗi gold pilot thuộc workstream dataset.
- SEC9C-22, OAuth thật, model thật, cloud.

## Evidence

**Vòng 6:** `D:\VSC\ScholarLens-Archive\phase9c-runbinding-e50dce2\`.

| File | Nội dung |
|---|---|
| `test_repro_r6.py`, `run6.ps1`, `r6-baseline.jsonl`, `r6-candidate.jsonl` | Tái hiện ràng buộc ingestion run trên `5506d65` và kết quả trên `e50dce2` (23 probe) |
| `test_priv_r6.py`, `priv-r6-candidate.jsonl` | Quyền của các role runtime, trigger, hàm và định nghĩa `seal_index` trên DB |
| `test_sanitized_pg.py`, `runpg.ps1`, `sanitized-pg-r6-{baseline,candidate}.jsonl` | 11 case sanitized trên PostgreSQL với hai role thật |
| `test_seal_timing6.py`, `seal6-*.jsonl` | Thời gian `seal_index` (3 cặp xen kẽ) |
| `perf_r6.ps1`, `perf.py`, `parity.py`, `perf-r6-*.json` | Số câu SQL, provider call, độ trễ, `approve-seal`, parity |
| `pt.ps1`, `web_all_r6.ps1`, `web_all_r6.log` | Lệnh chạy suite Python và Web |
| `gitleaks-r6.json` | gitleaks trên patch |

**Vòng 5:** `D:\VSC\ScholarLens-Archive\phase9c-objectkey-5506d65\`.

| File | Nội dung |
|---|---|
| `test_repro_r5.py`, `run5.ps1`, `r5-baseline.jsonl`, `r5-candidate.jsonl` | Tái hiện exact object key trên `349acb9` và kết quả trên `5506d65` |
| `test_sanitized_pg.py`, `runpg.ps1`, `sanitized-pg-r5-{baseline,candidate}.jsonl` | 11 case sanitized trên PostgreSQL với hai role thật |
| `test_seal_timing.py`, `seal5-*.jsonl` | Thời gian `seal_index` (3 cặp xen kẽ) |
| `perf_r5.ps1`, `perf.py`, `parity.py`, `perf-r5-*.json` | Số câu SQL, provider call, độ trễ, `approve-seal`, parity |
| `gitleaks-r5.json` | gitleaks trên patch |

**Vòng 4:** `D:\VSC\ScholarLens-Archive\phase9c-binding-349acb9\`.

| File | Nội dung |
|---|---|
| `test_repro_r4.py`, `run4.ps1`, `r4-baseline.jsonl`, `r4-candidate.jsonl` | Tái hiện F1-D trên `2dd8b0b` và kết quả trên `349acb9` |
| `test_sanitized_pg.py`, `runpg.ps1`, `sanitized-pg-{baseline,candidate}.jsonl` | 11 case sanitized trên PostgreSQL với hai role thật |
| `test_seal_timing.py`, `seal*-*.jsonl`, `test_scope_scale.py`, `scope-scale4.jsonl` | Thời gian `seal_index`; quy mô kiểm scope |
| `perf_r4.ps1`, `perf.py`, `parity.py`, `perf-r4-*.json` | Số câu SQL, provider call, độ trễ (3 vòng xen kẽ), `approve-seal`, parity |
| `gitleaks-r4.json` | gitleaks trên patch |

**Vòng 3:** `D:\VSC\ScholarLens-Archive\phase9c-authority-2dd8b0b\`.

| File | Nội dung |
|---|---|
| `test_repro_r3.py`, `probe_f2c.mjs`, `run3.sh`, `r3-baseline.jsonl`, `r3-candidate.jsonl` | Tái hiện F1-A (authority) và F2-C trên `2681071`, kết quả trên `2dd8b0b` |
| `perf.py`, `parity.py`, `perf-r3-*.json` | Số câu SQL, độ trễ (3 vòng xen kẽ), thời gian `approve-seal`, parity |
| `gitleaks-r3.json` | gitleaks trên patch |

**Vòng 2:** `D:\VSC\ScholarLens-Archive\phase9c-remaining-2681071\`.

| File | Nội dung |
|---|---|
| `test_repro_r2.py`, `run.sh`, `baseline.jsonl`, `candidate.jsonl` | Tái hiện các probe FAIL của Codex trên `75c63e3` và kết quả trên `2681071` |
| `perf.py`, `perf-r2-*.json`, `perf-rep-*.json` | Số câu SQL (có và không history), độ trễ, 3 vòng xen kẽ |
| `parity.py` | Script parity (dùng lại từ vòng 1) |
| `gitleaks-r2.json` | gitleaks trên patch |

**Vòng 1:** `D:\VSC\ScholarLens-Archive\phase9c-focused-75c63e3\`.

| File | Nội dung |
|---|---|
| `repro-baseline-ce1984b.json`, `repro-candidate.json`, `repro_f1_f2.py` | Tái hiện F1/F2 trước và sau |
| `perf-focus-*.json` | Hiệu năng trước/sau |
| `parity.py` | Script parity |
| `gitleaks-focused.json` | Kết quả gitleaks |
