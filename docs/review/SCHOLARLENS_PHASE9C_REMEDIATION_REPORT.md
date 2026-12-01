# ScholarLens: Phase 9C Final Remediation

**Trạng thái:** `PHASE9C_REMEDIATED_PENDING_INDEPENDENT_REREVIEW` · 02/12/2026

## Tóm tắt

| Mục | Giá trị |
|---|---|
| Nhánh | `deploy/gcp-dev-v1.2` (local, chưa push) |
| Đầu vào | Candidate `c64193f`, tài liệu `9746c2f` |
| Kết luận review độc lập | `CHANGES_REQUIRED`: `docs/review/SCHOLARLENS_PHASE9C_CODEX_REVIEW.md` và tab `85_Phase9C_Codex_Closure` |
| Commit code sửa lỗi | `bc57e84`, `5520112`, `ce1984b` |
| Tài liệu | Commit kế tiếp sau `ce1984b` |
| Phạm vi cần re-review | `c64193f..ce1984b` |

Lượt này đóng C1–C7 và RLS-01 bằng thay đổi mã và test hồi quy. OPT-01 và OPT-02 được làm cùng C4 và C5. QA-01 được đo theo module. Đây là kết quả do người thực hiện tự kiểm, **chưa phải review độc lập**. Đây cũng không phải chứng nhận OWASP. Test mock không chứng minh được khả năng chống prompt injection của model thật.

**Giới hạn đã giữ đúng:**
- Không push, không CI/CD, không deploy, không sửa IAM.
- Không gọi LLM thật, không dùng embedding từ xa, không chạy ELT trên corpus thật hay đánh giá retrieval.
- Không đụng Golden, Ground Truth, QREL, RAW hay snapshot.
- Không đọc credential.
- Không sửa và không commit các file chưa track của phiên khác: `src/sarag/adapters/gold*.py`, `src/sarag/jobs/gold_pilot.py`, `tests/test_gold_*.py`, `tests/fixtures/`, `scripts/verify_gold_adapter.py`.

## Findings và cách đóng

| ID | Đã sửa | Bằng chứng (mã) | Test |
|---|---|---|---|
| **C1** High | Synthetic được xác định theo **bytes** fixture đã track (registry trong mã), không theo tên, nhãn hay prefix. Index mang binding gồm corpus, class, namespace, manifest key/SHA-256, `config_hash`, parser và allowlist (ID, epoch, digest các entry). Index ở trạng thái `BUILDING`, rồi được `SEALED` cùng digest member set trong một transaction. Trigger PostgreSQL chặn sửa identity, member và trạng thái. Index tạo trước migration là `LEGACY`: không được phục vụ, append hay tự duyệt. Publication approval phải nêu `<index_id>@<identity>`, với `identity = sha256(binding_sha256:member_digest)`. | `jobs/synthetic_registry.py:21`, `jobs/admission.py:352`, `storage/postgres.py:54,535,573`, `migrations/0002…sql:53,58`, `app/pg_rag.py:206` | `test_registry_is_exactly_the_tracked_fixture_bytes`, `test_a_synthetic_looking_label_or_namespace_proves_nothing`, `test_two_corpora_with_the_same_build_never_share_an_index`, `test_legacy_indexes_are_held_not_served_or_appended`, `test_sanitized_import_round_trip_and_exact_publication_approval` (4 dạng approval sai bị từ chối), `test_index_must_match_the_pipeline_…` (5 lệnh sửa bị DB chặn) |
| **C6** Medium | Allowlist `sarag-elt-allowlist-v2` có thêm `corpus_class` và `binding` (manifest key/SHA-256, pipeline `config_hash`, index). Lỗi binding trả `DENY_APPROVAL_BINDING` trước khi ghi bất kỳ trạng thái nào. Khóa trùng ID hoặc một khóa công khai đứng dưới hai ID đều bị từ chối. `ApprovalPolicy` đọc lại hạn và bảng thu hồi append-only (`rag.approval_revocations`) trước mỗi lần đọc tài liệu và **trong** transaction commit, khi bảng thu hồi đang bị `LOCK … SHARE`. Floor epoch chỉ tăng. Lỗi đọc policy dẫn tới `DENY_POLICY_UNAVAILABLE` (fail closed). Bị thu hồi thì dừng ngay và đưa index vào `QUARANTINED`; hết hạn thì dừng, không commit. Lệnh `sarag-job revoke`. Cùng phê duyệt được ký lại với cửa sổ mới thì tiếp tục đúng index đó (`REUSED`). | `jobs/admission.py:78,164,203,263,286`, `jobs/elt.py:299,571`, `storage/postgres.py:573`, `jobs/cli.py` | `test_trusted_keys_refuse_duplicates_and_aliases`, `test_allowlist_v1_and_wrong_run_binding_are_refused`, `test_expiry_during_a_job_stops_before_the_next_read` (fake clock), `test_unreadable_policy_fails_closed_before_any_read`, `test_revocation_during_a_job_stops_and_quarantines[mid-job / after-last-read-before-commit]`, `test_revocations_are_append_only_and_raise_the_floor` |
| **C3** High | Importer sanitized JSON `synthetic-json-v1`: schema đóng và strict, giới hạn kích thước. Kiểm lineage (`document_id`, `edition` trong payload phải đúng tài liệu được duyệt) và locator block/cell gồm page, bbox, unit, table, row, column; bbox phải hữu hạn, không âm, đơn điệu. Locator gốc được lưu nguyên trong `rag.chunks.source_locators`, còn citation dùng `TypedLocator`. `run_elt` chia stage: admission → fetch/validate → materialize → commit. Đọc có giới hạn (`read_bounded`, GCS ghim theo generation). Kiểm digest, MIME và lineage trên bytes **vừa đọc**, trước mọi cache. Artifact parse chỉ được dùng lại khi SHA-256 của nó khớp bản ghi (`ARTIFACT_INTEGRITY`). Chunk set gắn theo document và edition. Dòng tài liệu chỉ được ghi sau validation. Không có RAW fallback (`DENY_NO_FALLBACK`). Lỗi parse tất định thành QA `PARSE_FAILED`. | `adapters/parsers/sanitized_json.py:115,150`, `jobs/elt.py:207,464,482,511`, `adapters/blobstore.py:72`, `pipeline/chunkers.py` | **11/11** `test_acceptance_case_through_the_sanitized_adapter[…]` (bộ case của handoff, SHA-256 `b6ed1f25…` khớp `SHA256SUMS.txt`), `test_warm_cache_never_hides_drifted_bytes`, `test_tampered_parse_artifact_is_never_reused`, `test_same_bytes_under_another_source_are_refused`, `test_same_html_bytes_for_two_documents_get_their_own_chunks`, `test_lineage_and_schema_failures_are_reported`, `test_oversize_input_is_refused_before_it_is_read`, round trip locator trong PostgreSQL |
| **C2** High | Bảng `replay.assertions` dùng chung và bền vững (PK `jti`, `rid` UNIQUE). Consume là một `INSERT … ON CONFLICT DO NOTHING RETURNING`, chạy **sau** khi kiểm chữ ký, mode và digest body, **trước** retrieval. Không giữ transaction qua lời gọi LLM. Role riêng tối thiểu (`SARAG_REPLAY_ROLE`: INSERT/SELECT/DELETE trên đúng bảng này), nên kết nối RAG vẫn read-only. BFF ký claim `bdy` = SHA-256 của đúng bytes body. API trả `DISPATCH_PAYLOAD_MISMATCH` hoặc `DISPATCH_REPLAYED` (409), BFF map về `PROVIDER_AUTH` (từ chối trước khi sinh, tính phí tối thiểu, settle một lần). Store không truy cập được thì trả 503 trước retrieval. Thiếu `SARAG_REPLAY_DATABASE_URL` thì endpoint sinh không khởi động. | `app/replay.py:70,110`, `app/http.py:340,377,399`, `app/auth.py`, `web/lib/chat/rag-provider.mjs:100`, `web/lib/assertion.mjs` | `test_shared_replay_store_across_instances_restart_and_concurrency` (2 instance, restart, 12 luồng cùng `rid`/`jti` → đúng 1 lần), `test_payload_must_match_the_signed_digest…`, `test_failure_after_consumption_never_allows_a_second_generation`, `test_replay_store_failure_and_expiry_fail_closed`, `test_replay_role_can_only_record_consumptions`, `test_generation_endpoint_needs_a_shared_replay_store`; web: chữ ký `bdy` |
| **C4** High | Có 4 điểm quyết định, mỗi điểm là một câu SQL. (1) Mỗi request đọc policy generation, trạng thái index và thu hồi approval; generation đổi thì dựng lại BM25, title (chỉ trong index) và DF. Trigger tăng generation khi admission đổi, trạng thái index đổi hoặc có thu hồi. (2) Context được hydrate theo batch qua membership và admission (OPT-01). (3) Trước dispatch: kiểm lại cả pack, bỏ bằng chứng đã bị thu hồi; không còn bằng chứng thì ABSTAIN và không gọi model. (4) Trước response: nếu bằng chứng được trích đã bị thu hồi thì ẩn câu trả lời và citation (`SOURCE_REVOKED`), usage vẫn được báo để settle. Lượt history của tài khoản mang `sources` (doc ID đã trích) bị loại khỏi prompt khi nguồn không còn ADMITTED. | `app/pg_rag.py:247,337,353,365`, `storage/postgres.py:723,737,780,800`, `migrations/0002…sql:103`, `web/app/api/chat/route.ts` | Barrier: `test_revocation_after_retrieval_means_no_provider_call` (0 lời gọi provider), `test_partial_revocation_removes_only_that_evidence…`, `test_revocation_during_the_provider_call_suppresses…`, `test_revocation_before_the_extractive_response`, `test_history_of_a_revoked_source_never_returns_to_a_prompt`, `test_titles_are_scoped_and_a_quarantined_index_stops_serving`, `test_context_is_hydrated_in_one_statement` |
| **C5** Medium | Một chính sách egress chung cho Python (`adapters/egress.py`) và BFF (`web/lib/server/egress.mjs`): allowlist đích (Gemini, OpenAI qua https; origin API đã cấu hình; loopback chỉ cho test), không theo redirect, giới hạn kích thước response, deadline, lỗi có kiểu. **Gemini direct dùng adapter REST tối thiểu**; SDK `@google/genai` đã gỡ, vì SDK fetch theo mặc định (theo redirect, đọc toàn bộ body). OpenAI, RAG API và helper metadata token cũng đi qua `egressFetch`. Embedding từ xa cần phê duyệt `remote_embedding` **được ký trong allowlist** của đúng lượt (model, đích, task, data class, ngân sách text/ký tự), kiểm **trước** mỗi batch; thiếu phê duyệt thì `DENY_REMOTE_EMBEDDING` và 0 văn bản được gửi. | `adapters/egress.py:54`, `pipeline/embedding.py:111`, `jobs/elt.py:207,409`, `web/lib/server/egress.mjs:28,50`, `web/lib/chat/provider.mjs:84`, `web/lib/server/gcp-id-token.mjs:40` | `test_egress_destinations_are_allowlisted`, `test_remote_embedding_needs_a_signed_approval_and_budget`, `test_synthetic_runs_cannot_carry_an_internal_data_class`; web: redirect → sink 0 request, oversize, timeout, base không phải loopback → 0 fetch, OpenAI, metadata token |
| **OPT-02** | `ProviderError` và `PROVIDER_CODES` chuyển sang `lib/chat/provider-error.mjs` (registry re-export). Vòng import provider → rag-provider → provider đã hết. | `web/lib/chat/provider-error.mjs:10` | `OPT-02: no import cycle among app/ and lib/` (đồ thị tĩnh của toàn bộ `app/` và `lib/`) |
| **C7** Medium | Provenance theo từng provider (`lib/chat/provenance.mjs`). Route trả đúng nhãn của provider thật. Client chỉ nhận câu trả lời khi provider đã biết và nhãn **khớp chính xác**. History mở lại lấy theo provider đã lưu; provider không rõ hiển thị "Chưa rõ nguồn tạo", không bao giờ mặc định là Gemini. Câu trả lời synthetic có trial badge (`<details>`), không ghi tên nhà cung cấp. Gemini và OpenAI được ghi đúng tên. Survey tính kết quả theo JSON. | `web/lib/chat/provenance.mjs:11`, `web/app/api/chat/route.ts:183`, `web/app/r3/controller.ts:356`, `web/app/r3/Chat.tsx:169`, `web/tests/ui-survey.mjs:248` | `C7: provenance labels are exact…`, `C7: the view takes provenance from the provider…`; **UI survey 76/76** |
| **RLS-01** | `-IncludeHustSnapshot` chỉ được nhận khi gate publication chế độ deploy chạy trên chính bytes của candidate (`check-r3-metadata.mjs` với tín hiệu deploy: `OWNER_APPROVED` cho đúng digest, kèm gate admission R3). Thêm `scripts/release/check_package.py`: inventory dương, chỉ chấp nhận binary đã khai báo (PDF/ZIP fixture, font). Cấm đường dẫn Golden/GT/QREL/benchmark/dataset/corpus/raw/review và file secret. Quét đường dẫn nội bộ, Gmail, credential, số điện thoại. Lockfile chỉ được resolve từ registry npm và PyPI. `INVENTORY.json` tất định. | `scripts/release/make-submission.ps1:60`, `scripts/release/check_package.py:93` | `tests/test_release_gate.py` (19 ca phủ định + ca sạch tất định + thứ tự gate) |

Khi làm RLS-01, test gói phủ định phát hiện thêm một lỗi trong chính lượt này. Ở bản `bc57e84`, gate HUST dùng `check_repo_hygiene.py --r3-worktree`. Gate đó chỉ kiểm quyết định admission, nên vẫn chấp nhận manifest publication đang `PENDING`. Lỗi đã sửa ở `ce1984b`, và đã chạy lại để xác nhận bị từ chối.

**Các lựa chọn thiết kế, giữ ở mức tối thiểu:**
- Dùng PostgreSQL hiện có cho revocation, policy generation và replay. Không thêm Redis, WAF, guardrail LLM, framework hay service.
- Không gộp hai đường retrieval (KEEP-01).
- Contract `/api/ask` vẫn chỉ nhận `{query}`.

## Kiểm thử (PostgreSQL/pgvector 17 tạm trên loopback)

| Kiểm tra | Kết quả |
|---|---|
| Python `pytest` (bỏ qua hai file gold chưa track) | **572 passed**, 0 failed, 0 skipped. Trong đó 46 test remediation mới và 21 test release gate |
| ruff, ruff format, mypy | Sạch (118 file đúng format; mypy 79 file) |
| `check_repo_hygiene.py` | 473 file tracked, 0 vấn đề |
| Web `npm test` | **226/226**. Gồm 12 test mới trong `tests/phase9c-remediation.test.mjs` |
| Web `npm run test:e2e` | **58/58**. Gemini fake qua adapter REST |
| `tsc --noEmit`, build HUST | Sạch. Build đạt, metadata 0 vấn đề, publication vẫn `PENDING` (not deployable) |
| UI survey (gói synthetic sạch, Chromium) | **76/76 capture**, `errors 0`, overflow 0, focus bị che 0, control bị che 0, composer ngoài viewport 0, axe 0, page error 0. Trial badge mở bằng chuột, Enter đóng, Space mở ở cả 6 viewport. Script trả exit 1 nếu JSON có bất kỳ lỗi nào |
| Gói thử ×2 từ `ce1984b` | 313 file, `SHA256SUMS.txt` giống nhau (`8439788c…ff52`), `INVENTORY.json` giống nhau. Không có HUST, RAW, GT, QREL hay `docs/review`. `-IncludeHustSnapshot` bị từ chối khi manifest còn PENDING |
| Gói sạch (pkgA) | `npm ci --offline` + build synthetic đạt; `test:fixture` 175 pass / 7 skip (không có DB); `uv sync --frozen` + pytest 535 pass / 37 skip (không có DB) |
| npm audit | 0 lỗ hổng (sau khi gỡ `@google/genai` và 38 package). Dependency Python không đổi so với `c64193f` (pip-audit 9C: 0) |
| gitleaks 8.24.3 `--redact` | Patch `c64193f..ce1984b`: 6 phát hiện. Gói: 7 phát hiện. Tất cả là false positive đã biết: biến rỗng trong `.env.example`, biến test `KEYS`, canary PII giả, tên Cloud Run, comment cách dùng trong `r3.browser.mjs` |

## Coverage theo module (QA-01)

**Python:** line/branch, toàn suite có PG, công cụ `coverage 7.10.6` dùng tạm qua `uv run --with`.

| Module | Line | Branch |
|---|---|---|
| `jobs/admission.py` | 97.1% | 89.7% |
| `jobs/elt.py` | 94.4% | 92.6% |
| `adapters/parsers/sanitized_json.py` | 97.8% | 100% |
| `storage/postgres.py` | 93.1% | 76.6% |
| `app/pg_rag.py` | 98.1% | 94.4% |
| `app/replay.py` | 92.7% | 66.7% |
| `app/auth.py` | 98.9% | 95.5% |
| `adapters/egress.py` | 97.1% | 87.5% |
| `app/http.py` | 80.2% | 62.5% |
| `jobs/cli.py` | 56.9% | 45.5% |

Tổng `src/sarag` là 84.7% line / 74.6% branch. Con số này có tính cả các file gold chưa track không được chạy.

**Node:** `--experimental-test-coverage`, chỉ source `lib/**`, chạy `npm test`. Toàn bộ `lib`: 95.9% line / 92.8% branch.

| Module | Line | Branch |
|---|---|---|
| `egress.mjs` | 96.9% | 95.8% |
| `provider.mjs` | 98.7% | 90.3% |
| `rag-provider.mjs` | 93.6% | 91.0% |
| `provenance.mjs` | 100% | 100% |
| `chat-client.mjs` | 72.5% | 95.1% |

Chưa đo: coverage UI/TSX, clone, dead code. Không đặt ngưỡng tổng.

## Hiệu năng trước/sau

Đo trên cùng máy, cùng fixture `dev_synthetic` (7 HTML, index `dev-synthetic-phase7`), cùng PG loopback. Mỗi tree chạy 5 lượt × 200 câu `ask` (5 câu hỏi lặp lại). Script nằm trong `perf.py` ở thư mục evidence.

| Chỉ số | `c64193f` | Bản sửa | Ghi chú |
|---|---|---|---|
| SQL mỗi `ask` (trung bình 5 câu) | 6.0 | **3.6** | Policy, dense, hydrate batch, cộng recheck response khi có trích dẫn |
| SQL mỗi `answer` | 6 | 5 | Có thêm recheck dispatch và response, hydrate theo batch |
| p50 `ask` (ms), các lượt | 9.15 / 8.31 / 8.36 / 8.12 / 9.10 | 6.05 / 6.79 / 5.33 / 7.57 / 8.91 | Trung vị 8.36 → 6.79 |
| p95 `ask` (ms), trung vị | 11.41 | 8.91 | Biến động lớn (7.46–16.21) |
| p50 / p95 `answer` (ms) | 11.86 / 14.49 | 11.46 / 20.65 | p95 nhiễu, cần đo lại khi có tải thật |
| Ký tự prompt (câu cố định), số lần gọi provider | 3238, 1 | 3238, 1 | Không tăng token |
| `warm` (ms) | 29.5 | 57.0 | Có thêm kiểm member digest và provenance khi mở index |
| ELT 7 tài liệu (ms) | 395 | 361 | |

Không chạy benchmark retrieval hay đánh giá chất lượng (ngoài phạm vi).

## SEC9C-00…22 sau remediation (người thực hiện tự đánh giá, chờ xác minh độc lập)

| ID | Trạng thái | Căn cứ |
|---|---|---|
| 00 | PARTIAL | Threat model và mapping được cập nhật trong báo cáo này. ID ASVS/AISVS vẫn chỉ ở mức chương |
| 01 | VERIFIED_LOCAL | Không đổi |
| 02 | PARTIAL | OAuth thật chưa xác minh |
| 03 | VERIFIED_LOCAL | C2: consume dùng chung, claim `bdy`, fail closed |
| 04 | VERIFIED_LOCAL | C1/C3/C6, 11/11 case. Corpus thật cần profile riêng (SEC9C-22) |
| 05 | PARTIAL | Đọc có giới hạn, sniff, schema JSON có giới hạn. Giới hạn tài nguyên và decompression của parser PDF chưa có bằng chứng |
| 06 | VERIFIED_LOCAL | C1 (trước đây FAIL) |
| 07 | VERIFIED_LOCAL, có rủi ro còn lại | C4. Dữ liệu provider đã nhận thì không thu hồi được |
| 08 | VERIFIED_DETERMINISTIC | Không đổi. Model thật chưa đo |
| 09 | VERIFIED_LOCAL | C5. Transport thật tới Gemini/OpenAI chưa chạy |
| 10 | VERIFIED_DETERMINISTIC | Thêm lineage của C3 và ẩn citation theo C4 |
| 11 | PARTIAL | Không đổi |
| 12 | VERIFIED_LOCAL | Thêm ngân sách embedding từ xa và response có giới hạn |
| 13 | PARTIAL | History tài khoản được lọc khỏi prompt. History do khách gửi (R-04) và phần hiển thị history đã lưu không bị xoá theo thời gian |
| 14 | VERIFIED_DETERMINISTIC | Không đổi |
| 15 | PARTIAL | Chưa có số liệu false negative với model thật |
| 16 | PARTIAL | Gói có inventory, kiểm binary và PII. Callback và log cloud chưa xác minh |
| 17 | VERIFIED_LOCAL | Đã gỡ một SDK, audit 0. SBOM và provenance image chưa có |
| 18 | VERIFIED_LOCAL | Có thêm role replay tối thiểu |
| 19 | PARTIAL | Thu hồi và dừng giữa job đã test. Rollback, restore và alert trên cloud chưa |
| 20 | VERIFIED_LOCAL | C1/C3. ACL vật lý của bucket chưa xác minh |
| 21 | SELF_TESTED | Chờ re-review độc lập |
| 22 | BLOCKED | Gate của owner giữ nguyên |

## Rủi ro còn lại và gate chưa xác minh

**Rủi ro thiết kế đã chấp nhận:**
1. **Thu hồi sau dispatch:** provider đã nhận bằng chứng thì không lấy lại được. API chỉ ẩn câu trả lời và citation. Thu hồi sau response không gỡ được câu trả lời người dùng đã thấy. History đã lưu trong tài khoản không bị xoá theo thời gian, chỉ không được đưa lại vào prompt.
2. **History của khách** do trình duyệt gửi, không có `sources` đáng tin (R-04 cũ).
3. **Replay của `/api/v1/ask` và `/meta`** vẫn kiểm `jti` theo từng process. Hai đường này chỉ đọc, dạng extractive, có rate limit, không sinh chi phí. Endpoint sinh (`/answer`) dùng store chung.
4. **Phê duyệt publication** là một giá trị cấu hình gắn với identity, không phải chữ ký mật mã. Muốn đổi nó phải có quyền cấu hình deploy.
5. **Bảng thu hồi** được role ELT ghi (chỉ có thể từ chối thêm; trigger chặn UPDATE, DELETE, TRUNCATE). Chủ bảng hoặc migrator vẫn có thể tắt trigger.
6. **Registry synthetic** là mã, tin cậy dựa vào review và test đối chiếu bytes.

**Phạm vi chưa có hoặc chưa kiểm:**
7. **Importer sanitized** chỉ hỗ trợ profile `synthetic-json-v1`. Derivative thật trong bàn giao dataset có các biến thể khác: locator dạng chuỗi, `source_id`, profile `PDF_PHYSICAL_…`. Cần một profile riêng được owner duyệt trước khi chạy ELT thật.
8. **Adapter REST Gemini** mới chỉ chạy với fake server local. Phải smoke test với Gemini thật khi owner cho phép, kèm chính sách retention và region của provider.
9. **Embedding từ xa** mới có ngân sách số văn bản và ký tự, chưa có ledger chi phí theo tiền.
10. **Coverage** của `jobs/cli.py` (đường `elt` thật) và nhánh lỗi của `app/http.py` còn thấp.

**Việc vận hành khi deploy sau này (chưa làm):**
11. Áp migration `0002`.
12. Tạo role `sl_synth_replay` cùng secret `synth-replay-password` và `synth-api-replay-database-url`.
13. Ký allowlist v2 cho synthetic.
14. **Chạy lại ELT synthetic.** Index `dev-synthetic-phase7` hiện có sẽ thành `LEGACY` và không còn được phục vụ.
15. Deploy API và web cùng nhau (claim `bdy`).

**Ảnh hưởng tới phiên khác:** `tests/test_gold_pilot.py` (chưa track, của phiên khác) có 28 ca lỗi vì allowlist v2 và API `ensure_index`/`run_elt` mới. Phiên đó cần cập nhật; tôi không sửa các file này.

**Gate chưa xác minh:**
- SEC9C-22: admission, privacy, publication thật của owner; IAM và ACL store trên GCP; chính sách provider; model thật; đánh giá với ground truth; live smoke.
- Google OAuth thật.
- iOS Safari, bàn phím ảo thật, screen reader.
- `web/tests/r3.browser.mjs` chưa chạy từ Phase 9B.

## Evidence

Thư mục: `D:\VSC\ScholarLens-Archive\phase9c-remediation-ce1984b\`, ngoài Git. Gồm:
- perf trước/sau và script;
- coverage Python và Node;
- survey (JSON, 76 ảnh);
- inventory và SHA256SUMS của gói, cùng hash của hai lần đóng gói;
- gitleaks (đã che giá trị);
- npm audit.
