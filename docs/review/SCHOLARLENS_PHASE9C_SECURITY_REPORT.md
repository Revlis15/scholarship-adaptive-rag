# ScholarLens · Phase 9C: Security & AI Safety (SEC9C-00…22)

01/12/2026 · Repository `D:\VSC\Đồ án 2026\ScholarLens-Dev`, branch `deploy/gcp-dev-v1.2` (local, chưa push).

| Mục | Giá trị |
|---|---|
| Baseline | `b33e422` (code Phase 9B), `e92317a` (tài liệu) |
| Commit candidate (code) | `c64193f` (`71cec0d` sửa lỗi + `c64193f` chỉ format) |
| Trạng thái | `PHASE9C_SECURITY_CANDIDATE — SELF-TESTED — PENDING_CODEX_INDEPENDENT_REVIEW` |
| Nguồn yêu cầu | Workbook "DATN 20261 - RAG Research & Decision Log", tab `83_Phase9C_Security_Plan` (SEC9C-00…22) và `84_Phase9C_Security_Refs` (REF-01…11, CTX-01…03), đọc ngày 01/12/2026 |
| Spec ELT | `SCHOLARLENS_CODEX_HANDOFF_20261123/.../dataset_final_acceptance/ELT_INTEGRATION_SPEC.md` và `ELT_SYNTHETIC_ACCEPTANCE_CASES.jsonl` (11 case, chỉ fixture synthetic) |

**Giới hạn của báo cáo này:**
- Đây là kết quả tự kiểm của người thực hiện, không phải review độc lập. Review độc lập: `CODEX_PHASE9C_SECURITY_REVIEW_HANDOFF.md`.
- Không phải chứng nhận OWASP ASVS/AISVS và không khẳng định hệ thống an toàn tuyệt đối.
- Test bằng mock, spy và test double chỉ chứng minh các kiểm soát tất định. Chúng **không** chứng minh một LLM thật chống được prompt injection.
- Repo không có sẵn deliverable Phase 9C nào. Kế hoạch "Phase 9C — Architecture & Engineering Quality Finalization" cũng không có bản local. Vì vậy báo cáo này là deliverable Phase 9C đầu tiên trong repo, và lấy tab 83/84 làm phạm vi.
- Theo CTX-01, các tab 21–24 cũ chỉ là lịch sử thiết kế. Mọi trạng thái dưới đây được đối chiếu trực tiếp với mã nguồn tại `c64193f`.
- **Ngoài candidate:** worktree Dev có các file chưa track do một phiên khác tạo lúc 18:44 ngày 01/12:
  - `src/sarag/adapters/gold.py`, `gold_release.py`;
  - `tests/test_gold_adapter.py`, `tests/fixtures/`;
  - `scripts/verify_gold_adapter.py`, `.serena/`.

  Các file này không được sửa, commit hay review ở đây. Mọi kết quả trong báo cáo được kiểm lại trong một worktree sạch tại candidate.

## 1. Threat model

### 1.1 Tác nhân

| Tác nhân | Quyền |
|---|---|
| Khách (guest) | Explore và Chat công khai. Không có bản ghi riêng; lịch sử chỉ nằm trong phiên trình duyệt |
| Người dùng đã đăng nhập A, B | Google OIDC. Có chương trình đã lưu, thread, tin nhắn và quyền xóa tài khoản của chính mình |
| Admin preview | Shell admin chỉ đọc, opt-in theo email (`SARAG_ADMIN_PREVIEW_EMAILS`) |
| Tester R3 | `/api/ask` (extractive), theo danh sách mời `SARAG_ALLOWED_EMAILS` |
| BFF service principal | Gọi FastAPI private bằng assertion HS256 cộng Cloud Run IAM |
| Operator / ELT job | Chạy `sarag-job`; đọc manifest và input, ghi parsed/curated/index |
| Owner | Duy nhất có quyền duyệt admission/privacy/publication; giữ khóa ký allowlist |
| Provider ngoài | Gemini/OpenAI (generation), Gemini embedding. Không được tin cậy |
| Kẻ tấn công nội dung | Kiểm soát văn bản trong tài liệu, câu hỏi, lịch sử khách, hoặc phản hồi provider |

### 1.2 Tài sản

- Snapshot/metadata công khai và trạng thái PENDING/REJECTED của chúng.
- Corpus, RAW, bytes sanitized, parse/chunk/embedding/index.
- Golden Dataset, QREL, Ground Truth.
- Dữ liệu tài khoản: thread, tin nhắn, chương trình đã lưu.
- Secret: `NEXTAUTH_SECRET`, `SARAG_API_ASSERTION_KEY`, khóa provider, URL DB, khóa ký allowlist.
- Ngân sách token/quota.
- Tính toàn vẹn của câu trả lời và trích dẫn.

### 1.3 Ranh giới tin cậy

| ID | Ranh giới | Kiểm soát chính |
|---|---|---|
| TB1 | Trình duyệt → BFF (Next.js) | Origin = `NEXTAUTH_URL`; JSON có giới hạn byte; JWT session mã hóa; danh sách field cho phép; mọi quyền xác định phía server |
| TB2 | BFF → FastAPI private | Cloud Run IAM; assertion HS256 với `iss/aud/exp/jti`, `rid/tok/gen`; danh sách tester |
| TB3 | BFF → Postgres (ứng dụng) | Câu lệnh tham số hóa, mọi truy vấn scoped theo `user_id`; ledger reservation/lease |
| TB4 | FastAPI → Postgres (RAG) | Role chỉ đọc; lọc membership và admission; trigger DB chặn tài liệu không ADMITTED vào index |
| TB5 | ELT job → kho input / artifact | **Mới:** allowlist ký Ed25519 trước mọi lần đọc; khóa đối tượng chính xác; không fallback |
| TB6 | API/ELT → provider ngoài | Opt-in riêng từng provider; **mới:** không theo redirect, giới hạn kích thước, embedding từ xa cần phê duyệt |
| TB7 | Output của LLM → API → UI | JSON schema chặt; nhãn trích dẫn kiểm bằng evidence của chính request; UI chỉ render text |
| TB8 | Owner → cấu hình chạy | Publication, admission và privacy là các quyết định riêng; job và API không tự phê duyệt |

### 1.4 STRIDE và mối đe dọa AI (tóm tắt)

| Nhóm | Mối đe dọa | Ranh giới | Kiểm soát (SEC9C) |
|---|---|---|---|
| Spoofing | Giả session, giả assertion, giả chữ ký allowlist | TB1, TB2, TB5 | 02, 03, 04 |
| Tampering | Sửa manifest, bytes, digest, metadata, locator | TB5 | 04, 05 |
| Repudiation | Không truy vết được quyết định | Mọi ranh giới | 19 (mã lý do, trace ID) |
| Information disclosure | Đọc chéo tài khoản; tài liệu bị thu hồi hoặc PENDING lọt vào trả lời; khóa bị gửi theo redirect; PII trong log | TB1, TB3, TB4, TB6 | 01, 06, 07, 09, 13, 16 |
| Denial of service / denial of wallet | Body lớn, chạy lại dispatch, vượt token | TB1, TB2 | 03, 12 |
| Elevation of privilege | Giả role trong lịch sử; output của model đổi cấu hình hoặc gọi công cụ | TB7 | 08, 13, 14 |
| AI: prompt injection trực tiếp, gián tiếp, đầu độc hội thoại | Văn bản trong câu hỏi, evidence hoặc lịch sử | TB7 | 08, 15 |
| AI: Vector & Embedding Weaknesses (LLM09:2026) | Dữ liệu sai cấu hình hoặc bị thu hồi trong index | TB4 | 06, 07 |
| AI: Unbounded Consumption (LLM06:2026) | Vượt ngân sách | TB1, TB2 | 03, 12 |
| AI: misinformation, hallucination | Trích dẫn giả, sai kỳ tuyển | TB7 | 10, 11 |
| AI: rò rỉ dữ liệu đánh giá | Golden/QREL bị loader đọc | TB5 | 20 |

Ánh xạ sang ID cụ thể của ASVS 5.0.0 và AISVS 1.0 ở đây chỉ dừng ở **mức chương/chủ đề**: người thực hiện không xác minh được ID chính xác offline (REF-02 yêu cầu kiểm ID tại chỗ). Với OWASP LLM Top 10 2026, báo cáo chỉ dùng hai ID mà tab REF ghi rõ (LLM06, LLM09); các mục khác gọi theo tên. Reviewer cần xác nhận lại.

## 2. Phát hiện và khắc phục

Mức độ đánh giá theo tác động khi triển khai thật. Cột "Tái hiện trên baseline" lấy từ `proof_baseline.py`, chạy trên `b33e422` và trên candidate với cùng fixture và PostgreSQL tạm (§6).

| ID | Mức | Kiểm soát | Mô tả (baseline `b33e422`) | Tái hiện trên baseline | Khắc phục (candidate) | Trạng thái |
|---|---|---|---|---|---|---|
| F9C-01 | **High** | SEC9C-04/05/20 | `run_elt` đọc bytes, parse, ghi artifact và tra cache cho tài liệu PENDING/REJECTED/UNKNOWN **trước** khi loại. Không có allowlist ký. Chỉ một manifest tự khai báo quyết định admission. Không kiểm MIME thực hay kích thước | Bytes PENDING bị đọc: `true`; dòng parsed: 1; dòng document: 1 | Allowlist Ed25519 do owner ký (`src/sarag/jobs/admission.py:188`), kiểm từng tài liệu trước mọi I/O (`elt.py:182`). Ràng buộc: ID, khóa đối tượng chính xác, SHA-256, MIME, edition, admission, privacy, parser, corpus label, epoch, thời hạn. Corpus thật chỉ từ `sanitized-*`. Thêm giới hạn kích thước (`elt.py:217`) và sniff MIME (`elt.py:82`) trước khi parse | **Đã sửa**: candidate cho `false/0/0` |
| F9C-02 | **High** | SEC9C-06/07 | API dựng BM25 trong bộ nhớ **một lần** cho cả vòng đời process. `RagRepository.chunk` không kiểm membership hay admission, nên chunk của tài liệu bị thu hồi sau khi khởi động vẫn vào context, prompt gửi model và trích dẫn | Trích dẫn sau thu hồi: `true` | `PgIndexSearch.chunk` (`postgres.py:578`) đọc lại membership và admission tại thời điểm dựng context (`pg_rag.py:240`) | **Đã sửa**: `false`; test DB cả trên prompt gửi model |
| F9C-03 | Medium | SEC9C-09 | `make_embedder` dựng embedder Gemini từ xa chỉ cần có `GEMINI_API_KEY`. Toàn bộ chunk (ELT) và câu hỏi (retrieval) bị gửi ra ngoài mà không có quyết định phê duyệt riêng | `GeminiEmbedder` được tạo | Cần thêm `SARAG_REMOTE_EMBEDDING_APPROVED=1` (`embedding.py:167`) | **Đã sửa**: `RemoteEmbeddingNotApproved` |
| F9C-04 | Medium | SEC9C-09/16 | `urllib` tự theo redirect 301/302/303 và **giữ header `Authorization`/`x-goog-api-key`** khi đổi sang host khác. Body phản hồi đọc không giới hạn | Khóa tới host đích của 302: `true` | Transport chung `adapters/egress.py`: từ chối mọi redirect (`:19`), đọc tối đa 2 MiB với LLM và 32 MiB với embedding. `/api/ask` thêm `redirect: "error"` (`web/app/api/ask/route.ts:64`) | **Đã sửa**: `false` |
| F9C-05 | Low | SEC9C-03 | Một `rid` (reservation đã DISPATCHED) có thể được dùng cho nhiều assertion khác `jti` trong cửa sổ 120 s. Cần khóa BFF để khai thác; mất lớp phòng thủ chiều sâu chống phát sinh chi phí gấp đôi | 2 assertion được chấp nhận | Mỗi `rid` chỉ một lần trên API (`auth.py:150`), trước retrieval | **Đã sửa**: 1 |
| F9C-06 | Low | SEC9C-12 | API (`request.body()`) và BFF (`request.text()`) đọc **toàn bộ** body không có Content-Length (chunked) vào bộ nhớ rồi mới so giới hạn | Phân tích mã | Đọc dạng stream, dừng ngay khi vượt giới hạn: API `http.py:257`, BFF `web/lib/server/body.mjs:10` (Content-Length khai báo lớn bị từ chối trước khi đọc) | **Đã sửa** |
| F9C-07 | Medium | SEC9C-06 | API phục vụ bất kỳ `SARAG_RAG_INDEX_ID` nào, không kiểm index được build cùng chunking/model với pipeline, cũng không kiểm corpus là synthetic hay đã được duyệt publication. Một lỗi cấu hình có thể đưa index nghiên cứu ra chat công khai | Phân tích mã | `pg_rag.py:182/187`: `INDEX_BUILD_MISMATCH`; corpus không synthetic cần `SARAG_RAG_PUBLICATION_APPROVED_INDEX` = index ID; fail-closed (503) | **Đã sửa** |
| F9C-08 | Low | SEC9C-09/19 | Lỗi socket (`ConnectionAbortedError`, reset) trong adapter LLM/embedding không được ánh xạ thành lỗi provider, mà thành incident 503 chung "retrieval unavailable". Vẫn fail-closed nhưng phân loại sai | Lộ ra khi chạy test redirect trên Windows | `llm.py`, `embedding.py`: `OSError` → lỗi provider | **Đã sửa** |
| F9C-09 | Low | SEC9C-18 | Web không gửi `Strict-Transport-Security` | Phân tích cấu hình | `web/next.config.mjs:12` `max-age=31536000` | **Đã sửa** |

**Không phát hiện mới ở:**
- object-level authorization (SEC9C-01);
- OAuth/CSRF (SEC9C-02);
- render output (SEC9C-10);
- lịch sử hội thoại của tài khoản (SEC9C-13);
- agency (SEC9C-14);
- SQL (SEC9C-18).

Các kiểm soát hiện có ở đây đã đúng thiết kế và có test (§3).

**Tương thích khi triển khai:**
1. ELT job cần `--allowlist` và `SARAG_ELT_TRUSTED_KEYS`; thiếu chúng thì mọi tài liệu bị từ chối. `scripts/gcp/scholarlens-synthetic.ps1` đã cập nhật nhưng chưa chạy.
2. Index dev `dev-synthetic-phase7` vẫn được phục vụ, vì corpus label có chứa "synthetic".
3. BFF không retry `/api/v1/answer` (một `fetch` cho mỗi reservation, `rag-provider.mjs:87`), nên quy tắc một `rid` một lần không đổi hành vi bình thường.
4. API và web vẫn phải triển khai cùng nhau (F-02).

## 3. Ánh xạ kiểm soát SEC9C-00…22

Quy ước trạng thái:
- `VERIFIED`: kiểm soát có sẵn, đã đối chiếu mã và có test chạy đạt.
- `FIXED+VERIFIED`: đã sửa trong Phase 9C và có test.
- `PARTIAL`: chỉ đáp ứng một phần, có giải thích.
- `NOT_VERIFIED`: không kiểm được trong môi trường local.
- `BLOCKED`: chờ owner hoặc phase sau.
- `N/A`: không áp dụng.

Test "py" nằm ở `tests/test_security_phase9c.py` (cùng hai test DB trong `tests/test_gcp_storage_elt.py`); test "web" ở `web/tests/phase9c-security.test.mjs`.

| ID | Trạng thái | Bằng chứng mã (tại `c64193f`) | Bằng chứng test |
|---|---|---|---|
| SEC9C-00 | VERIFIED | Inventory §1; baseline `b33e422` và HEAD đã xác minh; ánh xạ ASVS/AISVS ở mức chương (§1.4) | Báo cáo này; proof §6 |
| SEC9C-01 | VERIFIED | `web/lib/server/store.mjs:85` `getThread` và `:112` `appendMessage` scoped theo `user_id`; ID lấy từ session server (`web/lib/auth.ts:88`); route trả 404 như "không tồn tại"; `parseChatRequest` từ chối field lạ (`policy.mjs:25`); `deleteUser` cascade (`store.mjs:40`) | `v12-store.test.mjs` "user A cannot read, write or delete user B's conversation"; `v12.e2e` "user A's conversation is invisible…", "a forged, mismatched or unknown session is a guest", "a guest cannot use account APIs", "deleting the account…" |
| SEC9C-02 | VERIFIED (local) / NOT_VERIFIED (OAuth thật) | Auth.js v4 Google: `checks: ["pkce","state"]`; redirect callback mặc định giữ same-origin; logger chỉ ghi mã (`auth.ts:31`); CSRF `originGuard` (`api.ts:19`) | web "SEC9C-02: state + PKCE…"; `origin.test.mjs`; `v12.e2e` "chat and account changes need the site's own Origin and JSON". Owner smoke với Google thật: chưa chạy |
| SEC9C-03 | FIXED+VERIFIED | `auth.py:107` (chỉ HS256), `:133` (replay `jti`), `:150` (replay `rid`, F9C-05); `http.py:353` (F-02, `gen`); BFF sở hữu quota (`dispatch.mjs:35`) | py "a dispatched reservation is used once" (có `alg=none`/HS512), "API refuses a replayed dispatch before retrieval"; `test_phase8_unified_answer.py` (F-02, spy remote 0 lần gọi) |
| SEC9C-04 | FIXED+VERIFIED | F9C-01 | py: `allow_exact_binding`; 10 case từ chối trước mọi đọc/cache/dòng tài liệu (pending_source, rejected, entry_not_admitted, pending_privacy, wrong_mime, wrong_edition, wrong_digest_in_manifest, raw_prefix, other_namespace, not_in_allowlist); digest_mismatch; raw_fallback; wrong_config; parser change; chữ ký giả, payload bị sửa, khóa lạ, không có khóa, hết hạn, epoch thu hồi |
| SEC9C-05 | FIXED+VERIFIED (ELT) / PARTIAL | Kích thước và MIME trước parse (`elt.py:217`, `:82`); khóa đối tượng không cho `..`, `\`, `/` đầu; regex khóa an toàn (`admission.py`) | py "content must match the approved MIME", "size bound", manifest với `../`, `/etc/passwd`. PARTIAL: không có ingestion upload công khai; parser PDF/HTML không bị cô lập process (giới hạn đã chấp nhận); chưa có fixture zip slip/zip bomb vì job không đọc archive |
| SEC9C-06 | FIXED+VERIFIED | Lọc trước retrieval (`postgres.py:547` `_MEMBERS`, dense JOIN admission); kiểm lại trước context (`:578`); ràng buộc build và publication (`pg_rag.py:182/187`); trigger DB (`0001_rag_foundation.sql:148`) | DB: "index must match the pipeline and be approved for serving"; `test_pg_search_hybrid_and_admission_filter` |
| SEC9C-07 | FIXED+VERIFIED | F9C-02 | DB: "revoked document never reaches context, prompt or citation" (chính instance PgRag đã nạp cache) |
| SEC9C-08 | VERIFIED (tất định) / NOT_VERIFIED (model thật) | Escape `&<>` (`prompt.py:47`); system prompt cố định (`:18`); lịch sử nằm trong `<history>`; retrieval chỉ dùng câu hỏi | py: 6 injection gián tiếp (EN đóng khối, VI giả vai, code-switch, zero-width, table/footnote/ChatML, link Markdown) qua evidence; `test_history_is_escaped_data` |
| SEC9C-09 | FIXED+VERIFIED | F9C-03, F9C-04; generation cần opt-in riêng (`llm.py:38`); chỉ https/loopback (`llm.py:74`); API chỉ dùng embedder local/test (`pg_rag.py:153`); F-02 | py "remote embedding needs its own approval", "never follow a redirect" (server loopback; host đích nhận 0 request), "response size is capped", "carries no tools", OpenAI `store:false` |
| SEC9C-10 | VERIFIED | Parse JSON chặt (`prompt.py:74`); nhãn kiểm trong evidence của request (`generation.py:151`); anchor dựng phía server từ evidence (`pg_rag.py` `_result`); UI render text (`Chat.tsx:32`, không có HTML sink); link nguồn chỉ từ URL đã duyệt (`metadata.mjs:70`) | py: 4 case trích dẫn giả/ngoại lai, 4 output sai dạng/có tool, HTML trong câu trả lời vẫn là text; web "markup stays plain text", "no HTML sink" |
| SEC9C-11 | PARTIAL | ANSWER/ABSTAIN; mọi ý phải có nhãn; nhãn ngoài evidence → ABSTAIN; không có evidence → ABSTAIN và không gọi model; system prompt cấm suy đoán ngày tháng | py citation cases; phase 8 tests. PARTIAL: chưa có phát hiện xung đột thời gian hay sai kỳ tuyển tất định; đây không phải benchmark độ đúng. Cần đánh giá với ground truth ở phase sau |
| SEC9C-12 | FIXED+VERIFIED | F9C-06; giới hạn câu hỏi 1000, lịch sử 6×1500, tổng 6000 (`policy.mjs`, `http.py:382/389`); admit, lease, reserve, dispatch, settle (`ratelimit.mjs:155/218/302`); IP khách chỉ từ topology tin cậy (`client-identity.mjs:47`) | py "API body is bounded without a Content-Length"; web "declared oversize…", "chunked body…"; `v12-security*` (SEC-02/03), e2e 58/58 |
| SEC9C-13 | VERIFIED / PARTIAL | Lịch sử của tài khoản đọc từ DB của chính tài khoản (`chat/route.ts:94`); role chỉ `user`/`assistant` (`http.py:382`); không có cache câu trả lời dùng chung | py "history roles and limits" (system, tool, field thừa, quá dài, 7 tin); `v12.e2e` "history is read on the server". PARTIAL: lịch sử của **khách** đến từ trình duyệt (có thể giả lượt `assistant` của chính họ); vẫn được escape như dữ liệu. Rủi ro còn lại R-04 |
| SEC9C-14 | VERIFIED | Không có tool, function, browsing hay SQL từ output; request generation không có `tools`; output có field thừa bị từ chối | py "carries no tools", "tool-shaped output is refused" |
| SEC9C-15 | VERIFIED (giới hạn) | Không lọc từ khóa; dựa vào phân tách cấu trúc và cổng tất định | py: 4 câu hợp lệ VI/EN chứa "bỏ qua", "ignore", "hệ thống", `<…>` đều đi qua (0 false positive theo thiết kế). Tỷ lệ false negative của *screening*: N/A (không có screening). Độ bền trước injection của model thật: NOT_VERIFIED |
| SEC9C-16 | VERIFIED | Log access chỉ ghi path/status/ms (`http.py:204`); ELT chỉ ghi loại exception (`elt.py:352`); lỗi được che; khóa provider không vào log | py "errors and logs carry no question text" (canary PII); gitleaks (§5); `v12.e2e` "provider failures… without leaking the key" |
| SEC9C-17 | VERIFIED | Lockfile; `cryptography` khai báo tường minh (đã có trong lock, không đổi phiên bản); không pickle hay code từ xa; model local cần commit 40-hex | `pip-audit 2.10.1`: 55 gói, 0 lỗ hổng; `npm audit` (npm 11.18.0): 0. Chưa có SBOM (không bắt buộc) |
| SEC9C-18 | VERIFIED + FIXED | SQL tham số hóa (định danh chỉ từ hash/int); role chỉ đọc cho API (`postgres.py:83`); header API (`http.py:69`); CSP/HSTS web (`next.config.mjs:12/14`); `Cache-Control: no-store` cho API riêng tư | web "security headers…"; `v12-store` migrations; test DB role trong `test_phase7_synthetic.py` |
| SEC9C-19 | PARTIAL | Fail-closed khi lỗi bảo mật, approval hoặc provider; mã lý do ổn định (`DENY_*`, `INDEX_*`); có trace ID; tắt LIVE_LLM bằng `SARAG_GENERATION_PROVIDER` (cặp với F-02); thu hồi allowlist bằng `SARAG_ELT_MIN_APPROVAL_EPOCH`; thu hồi tài liệu có hiệu lực ngay (F9C-02); runbook rollback GCP có sẵn | Test fault-injection ở các mục trên. Cảnh báo và rollback trên cloud: NOT_VERIFIED (chưa được phép chạy dev test) |
| SEC9C-20 | FIXED+VERIFIED | Schema manifest không có field đánh giá (`extra="forbid"`); khóa input chỉ `raw/` (synthetic) hoặc `sanitized-*`; namespace `benchmark/` bị từ chối | py "manifest cannot name evaluation files", allowlist `golden_ref` → `DENY_MANIFEST_FIELDS`, namespace `benchmark/` → `DENY_NAMESPACE` |
| SEC9C-21 | Đạt (tự kiểm) | §4, §6 | §4 |
| SEC9C-22 | BLOCKED / LATER APPROVAL | Allowlist và admission thật, ACL vật lý của store, IAM private API, chính sách provider, OAuth thật và mobile, đánh giá injection với model thật | Không chạy (ngoài phạm vi; cần owner) |

## 4. Kết quả kiểm thử

| Bộ | Lệnh | Kết quả |
|---|---|---|
| Python, Dev (có PG tạm) | `pytest --ignore=tests/test_gold_adapter.py` | **505 pass, 0 skip** (504 + test CLI owner) |
| Python, worktree sạch `71cec0d`/`c64193f` | `uv sync --offline --frozen --all-extras`, `pytest` | 505 pass, 0 skip; ruff check/format sạch; mypy 73 file sạch |
| Bộ hồi quy bảo mật Python | `tests/test_security_phase9c.py` | 53 pass (+2 test DB trong `test_gcp_storage_elt.py`) |
| Web unit | `npm test` (có PG tạm) | 214 pass, 0 skip (gồm 6 test mới `phase9c-security.test.mjs`) |
| Web e2e | `npm run test:e2e` (có PG tạm) | 58/58 |
| Typecheck / build | `tsc --noEmit`; `npm run build` (hồ sơ HUST) | Sạch; build đạt, metadata 0 vấn đề, publication vẫn PENDING (không thể deploy) |
| Kiểm dependency | `pip-audit` (từ `uv export`), `npm audit` | 0 / 0 |
| Quét secret | gitleaks (Docker, `--redact`) | Xem §5 |

**Phân loại case đối kháng** (tất cả synthetic, có cả tiếng Việt và tiếng Anh):

| Nhóm | Số case | Kết quả |
|---|---|---|
| Admission / namespace / digest / MIME / kích thước / fallback (ELT) | 17 (1 cho phép, 16 từ chối) | 16 case từ chối đều đúng mã; 0 lần đọc input, tra cache hay ghi dòng tài liệu trước quyết định; với digest/MIME/kích thước: 0 lần ghi parse |
| Chữ ký / thời hạn / thu hồi / field thừa / namespace của allowlist | 12 (+1 vòng CLI owner) | Đều bị từ chối; CLI tạo khóa không ghi đè, không in khóa riêng |
| Prompt injection gián tiếp qua evidence | 6 | System prompt không đổi; đúng 1 khối evidence; không có thẻ `<system>` hay `</question>` thoát khỏi khối dữ liệu |
| Output độc hại hoặc sai dạng của model | 9 | 4 → ABSTAIN (trích dẫn giả hoặc thiếu trích dẫn), 4 → `OUTPUT_SCHEMA_INVALID`, 1 HTML → chỉ là text |
| Câu hỏi hợp lệ có từ khóa "nhạy cảm" | 4 | Đều đi qua (0 false positive) |
| Replay assertion / dispatch, header `alg` giả | 5 | Đều bị từ chối; qua API retrieval chạy đúng 1 lần |
| Lịch sử giả role / vượt giới hạn | 5 | 422; retrieval 0 lần |
| Egress (redirect, kích thước, tool, phê duyệt embedding) | 4 | Host đích nhận 0 request; khóa không bị gửi đi |
| Thu hồi / ràng buộc index (DB) | 2 | Đạt |

## 5. Quét secret

| Phạm vi | Phát hiện | Phân loại |
|---|---|---|
| Lịch sử `b33e422..c64193f` (3 commit) | 3 | False positive: `.env.example:41` (`SARAG_ELT_TRUSTED_KEYS=` rỗng); `tests/test_security_phase9c.py` (biến `KEYS` của test; chuỗi canary PII giả) |
| Cây file tại `c64193f` (`git archive`) | 5 | 3 mục trên, cộng 2 false positive đã ghi nhận ở Phase 9B (digest image trong `gcp_dev_deploy_evidence/p3_07_push.log`; tên revision Cloud Run trong `scholarlens-synthetic.ps1:23`) |

Không đọc hay in secret thật nào. Báo cáo JSON đã che giá trị (`REDACTED`).

## 6. Overhead trước/sau

Đo bằng `proof_baseline.py` trên cùng máy, cùng fixture và cùng PostgreSQL tạm. Mỗi phép đo `ask` gồm 200 câu hỏi.

| Chỉ số | `b33e422` | Candidate | Ghi chú |
|---|---|---|---|
| `PgRag.ask` p50 (ms) | 1,32 – 1,78 (5 lần chạy) | 1,39 – 1,92 (5 lần chạy) | Chênh trong biên nhiễu. Thêm 1 truy vấn theo khóa chính cho mỗi hit (tối đa `max_chunks`=5) |
| `PgRag.ask` p95 (ms) | 1,78 – 2,69 | 2,01 – 3,18 | Như trên |
| ELT 2 tài liệu (1 PENDING) (ms) | 66,7 – 89,2 | 48,7 – 78,6 | Tài liệu bị từ chối không còn tốn đọc/parse |
| Kích thước prompt (ký tự) | 521 | 521 | Không đổi: token gửi model không tăng |
| Số lần gọi provider mỗi câu hỏi | 1 | 1 | Không có LLM guardrail hay vòng sửa (repair) |
| Xác minh allowlist 500 mục | — | 2,2 ms; `check` 0,01 ms/tài liệu | Ed25519 (`cryptography`, vốn đã có trong lock) |
| Bộ nhớ | — | Thêm map `rid → exp` (tối đa số dispatch trong 120 s) | Không có cache hay service mới |
| Độ phức tạp | — | Code: 11 file, +228/−45 dòng; module mới `admission.py` (248), `egress.py` (47), `body.mjs` (28) | Không thêm service, Redis, WAF, agent hay guardrail LLM |

## 7. Rủi ro còn lại và gate chưa xác minh

| ID | Rủi ro / gate | Lý do còn lại | Ai quyết |
|---|---|---|---|
| R-01 | Model thật vẫn có thể làm theo chỉ dẫn trong evidence hoặc lịch sử (prompt injection). Kiểm soát chỉ giới hạn hậu quả: không tool, nhãn trích dẫn bị kiểm, render text | Mock không đo được hành vi của model thật | Owner, sau đánh giá có kiểm soát |
| R-02 | Độ đúng của câu trả lời (sai kỳ tuyển, xung đột thời gian) chưa được đo; SEC9C-11 PARTIAL | Cần ground truth và đánh giá con người; không được tune trên Test | Phase đánh giá |
| R-03 | Parser PDF/HTML chạy trong process của job, không sandbox | Input đã được owner ký và giới hạn kích thước; không có upload công khai | Owner chấp nhận hoặc phase sau |
| R-04 | Lịch sử của khách do trình duyệt gửi, có thể có lượt `assistant` giả, chỉ ảnh hưởng chính phiên đó | Giữ UX hỏi tiếp cho khách; dữ liệu vẫn được escape | Owner |
| R-05 | Khóa ký allowlist: quản lý, xoay vòng và lưu trữ do owner. Danh sách khóa có dấu phẩy không đi qua `--set-env-vars` của gcloud (dùng 1 khóa hoặc Secret Manager) | Ngoài mã nguồn | Owner |
| R-06 | Một ID tài liệu chỉ có một mục trong allowlist; mỗi cấu hình (Strict/Extended) cần allowlist và corpus label riêng | Thiết kế có chủ ý | — |
| R-07 | Thu hồi index trên GCP, ACL vật lý của store, IAM private API, cảnh báo cloud: chưa kiểm (SEC9C-22) | Không được thay đổi cloud | Owner + reviewer |
| R-08 | Chính sách lưu giữ/huấn luyện/khu vực của provider; MFA cho tài khoản quyền cao; OAuth Google thật; iOS Safari; screen reader | NOT_VERIFIED | Owner |
| R-09 | Ánh xạ ID ASVS 5.0.0 / AISVS 1.0 chính xác | Chỉ ở mức chương | Reviewer |

## 8. Giới hạn đã tuân thủ

- Local-only.
- Không push, không deploy, không sửa IAM hay GCP.
- Không gọi LLM hay embedding thật.
- Không chạy corpus ELT hay đánh giá RAG.
- Không động tới corpus, RAW, Golden Dataset, QREL hay snapshot.
- Manifest HUST giữ PENDING.
- Không đọc `web/.env.local` hay secret nào.
- Không động tới worktree dataset và worktree r3.
- Server test chỉ trên loopback.
- PostgreSQL tạm trên `127.0.0.1`, đã xóa sau khi dùng.
- Phiên này không phát hành bản Submission mới.
