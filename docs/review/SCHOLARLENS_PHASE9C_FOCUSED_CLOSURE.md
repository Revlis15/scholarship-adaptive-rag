# ScholarLens — Phase 9C Focused Closure (F1, F2)

**Trạng thái:** `PHASE9C_LOCAL_BLOCKERS_FIXED_PENDING_REREVIEW` · 03/12/2026 (vòng 2)

| Mục | Giá trị |
|---|---|
| Nhánh | `deploy/gcp-dev-v1.2` (local, chưa push) |
| Vòng 1 | Đầu vào `ce1984b` + `SCHOLARLENS_PHASE9C_CODEX_REREVIEW.md`; code **`75c63e3`**, tài liệu `40321ad` |
| Focused review vòng 1 | `CHANGES_REQUIRED`: `docs/review/SCHOLARLENS_PHASE9C_FOCUSED_CODEX_REVIEW.md` (F1-A, F2-A, F2-B), checklist tab `87_Phase9C_Focused_Closure` |
| Vòng 2 (remaining F1/F2) | Code **`2681071`**; tài liệu ở commit ngay sau. Xem mục [Vòng 2](#vòng-2-remaining-f1f2-closure-2681071) |
| Phạm vi cần re-review | **`75c63e3..2681071`** (vòng 1 đã được review: `ce1984b..75c63e3`) |

Lượt này chỉ sửa hai blocker local F1 và F2. Các gate F3, F4, F5, F6 và INT-01 giữ nguyên trạng thái và **không** được đánh dấu là đạt. Ngoại lệ duy nhất là một điểm F5 nằm trong phần khóa của F1, xem bên dưới.

Đây là kết quả người thực hiện tự kiểm, chưa phải review độc lập.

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

## Rủi ro còn lại

**F1:**
- Trước khi seal, role ELT vẫn là ranh giới tin cậy của người build: nó tạo nội dung và chọn binding. Bước kiểm khi seal bảo đảm tính nhất quán nội tại, không chứng minh nội dung đúng với bytes nguồn.
- Chữ ký và cửa sổ hiệu lực của allowlist chỉ được kiểm ở job. Gọi thẳng `rag.seal_index` bằng credential ELT thì bỏ qua đúng bước này; DB vẫn áp khóa, revocation, binding và kiểm nội dung. Quyền phục vụ vẫn do API kiểm.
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
