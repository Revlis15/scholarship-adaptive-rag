# ScholarLens — Phase 9C Focused Closure (F1, F2)

**Trạng thái:** `PHASE9C_LOCAL_BLOCKERS_FIXED_PENDING_REREVIEW` · 03/12/2026

| Mục | Giá trị |
|---|---|
| Nhánh | `deploy/gcp-dev-v1.2` (local, chưa push) |
| Đầu vào | Candidate `ce1984b`, tài liệu `901be45` |
| Kết luận re-review | `CHANGES_REQUIRED`: `docs/review/SCHOLARLENS_PHASE9C_CODEX_REREVIEW.md`, checklist tab `87_Phase9C_Focused_Closure` |
| Commit code | **`75c63e3`** |
| Tài liệu | Commit ngay sau `75c63e3` |
| Phạm vi cần re-review | `ce1984b..75c63e3` |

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

## Rủi ro còn lại

**F1:**
- Trước khi seal, role ELT vẫn là ranh giới tin cậy của người build: nó tạo nội dung. Bước kiểm khi seal bảo đảm tính nhất quán nội tại, không chứng minh nội dung đúng với bytes nguồn.
- Superuser, migrator hoặc chủ bảng có thể vượt trigger. Reader cold phát hiện điều này qua digest; reader **warm** thì không cho tới lần mở lại.
- Index đã seal theo 0002 không có digest nên bị giữ lại, phải build lại (thuộc F6).

**F2:**
- Dữ liệu provider hoặc người dùng đã nhận thì không thu hồi được.
- Thu hồi xảy ra sau khi API đã trả response nhưng trước khi lưu: bản ghi vẫn được lưu, và bị ẩn ở lần đọc sau.
- Thu hồi sau lần đọc thread không làm thay đổi nội dung đang hiển thị.
- Việc ẩn khi mở thread phụ thuộc API có sẵn hay không (mất API thì ẩn mọi câu trả lời RAG).
- Chính sách hiển thị và lưu giữ chờ owner.

**Gate khác, không đổi:**
- F3: trước khi kích hoạt đường outbound tương ứng.
- F4: trước live generation.
- F5: trước ingestion thật; chỉ phần quyết định seal sau khi chờ khóa đã được xử lý.
- F6/OPS-01: trước cutover; cần index ID mới có version, vì cả index 0002 lẫn LEGACY đều không được phục vụ.
- INT-01: profile derivative thật và 28 lỗi gold pilot thuộc workstream dataset.
- SEC9C-22, OAuth thật, model thật, cloud.

## Evidence

Thư mục: `D:\VSC\ScholarLens-Archive\phase9c-focused-75c63e3\`.

| File | Nội dung |
|---|---|
| `repro-baseline-ce1984b.json`, `repro-candidate.json`, `repro_f1_f2.py` | Tái hiện F1/F2 trước và sau |
| `perf-focus-*.json` | Hiệu năng trước/sau |
| `parity.py` | Script parity |
| `gitleaks-focused.json` | Kết quả gitleaks |
