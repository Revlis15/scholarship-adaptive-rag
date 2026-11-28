# ScholarLens · Phase 9B: release review

> **Bản ghi lịch sử (self-review của `0ba3d59`).** Các finding đã được xử lý ở `96e340d..b33e422`, xem `SCHOLARLENS_PHASE9B_CLOSURE.md`. Review độc lập chưa chạy: xem `CODEX_PHASE9B_INDEPENDENT_REVIEW_HANDOFF.md`.

28/11/2026 · Phạm vi `b5107bf..0ba3d59` · branch `deploy/gcp-dev-v1.2`

**Kết luận: `PASS_WITH_LIMITATIONS`**
- Không có blocker về secret, privacy, packaging hay publication isolation.
- Có 2 phát hiện mức Trung bình (nên sửa trước bản Submission chính thức) và 4 phát hiện mức Thấp.
- Có các gate không xác minh được (mục 5).

> **Giới hạn quan trọng về tính độc lập.** Lượt review này do chính agent đã triển khai Phase 9B thực hiện (cùng phiên làm việc, cùng mô hình). Brief yêu cầu "reviewer độc lập, không phải agent đã triển khai", nhưng điều này không thể đảm bảo ở đây. Review được làm theo đúng phạm vi, không dựa vào số liệu đã báo cáo mà chạy lại mọi kiểm tra, và có thêm probe riêng. Dù vậy, **gate "independent review" vẫn chưa được đáp ứng**. Cần Codex hoặc một người review khác chạy lại gói `SCHOLARLENS_PHASE9B_REVIEW_PACKAGE.md`, có thể dùng báo cáo này làm đầu vào.

## 1. Xác minh đầu vào

| Mục | Kết quả |
|---|---|
| Worktree | `D:\VSC\Đồ án 2026\ScholarLens-Dev` |
| Branch, HEAD | `deploy/gcp-dev-v1.2` @ `0ba3d593dede2873659e0d036606ce2b764fad4c`, working tree sạch trước khi review |
| Base | `b5107bf` là tổ tiên của `0ba3d59`; 12 commit trong phạm vi |
| Worktree khác | `scholarship-adaptive-rag` @ `3161ac9`, `scholarship-adaptive-rag-r3` @ `59cc2af` (D1, không đụng tới; không đọc `web/.env.local`) |
| Build dùng để kiểm UI | Build synthetic dựng lại từ `web/` của `0ba3d59` (`git diff 0ba3d59 -- web` rỗng), Chat RAG qua FastAPI và PostgreSQL local, LLM test double |

## 2. Phát hiện

Thang mức độ: **Blocker** (chặn bản phát hành), **Trung bình** (nên sửa trước bản Submission chính thức), **Thấp**, **Ghi nhận**.

### F-01 · Trung bình · Câu chữ phạm vi chương trình (owner đề xuất)

- **File:**
  - `web/app/r3/Chat.tsx:281` (nhãn "Phạm vi"), `:283` ("· chỉ để chỉ nơi đọc"), `:251` (dòng phạm vi của lượt), `:292` ("Chương trình đang hỏi"), `:192` (CLARIFY nhắc "Chương trình đang hỏi");
  - `web/lib/r3/model.ts:143` (`scopeNote` cho RAG), `:328` (`promptHint`);
  - `web/app/r3/Learner.tsx:279` (trang Chi tiết).
- **Bằng chứng:** probe `handoff.scope` = "… · chỉ để chỉ nơi đọc". `keyboard.scopeAfterEnter.note` = "Phạm vi chỉ dùng để chỉ nơi đọc…". Backend RAG nhận đúng `{query, history}` (`web/lib/chat/rag-provider.mjs:62` và phần thân request) và không lọc theo chương trình.
- **Ảnh hưởng:** câu chữ hiện tại *đúng* về mặt dữ liệu, nhưng "Phạm vi" và "Chương trình đang hỏi" vẫn gợi ý hệ thống đang lọc. Owner đã đề xuất nhãn **"Chương trình tham chiếu"** kèm câu nói rõ AI vẫn tra cứu toàn bộ dữ liệu.
- **Tái hiện:** Chi tiết → "Mở Chat về chương trình này" → dòng phạm vi; hoặc Chat → "Chọn chương trình".
- **Điều kiện đóng:**
  - Với backend `rag` và `r3`: nhãn dòng, nhãn ô chọn, dòng phạm vi của lượt, `scopeNote`, `promptHint` và câu ở trang Chi tiết dùng "Chương trình tham chiếu", kèm câu tương đương "AI vẫn tra cứu toàn bộ dữ liệu đã lập chỉ mục; chương trình chỉ dùng để chỉ nơi đọc trong nguồn HUST".
  - Câu chữ cho Gemini và synthetic giữ nguyên (hai backend này nhận ngữ cảnh chương trình).
  - Unit test kiểm câu chữ theo backend.
  - Không thêm lọc theo chương trình.

### F-02 · Trung bình · Câu chữ quyền riêng tư dựa trên nhãn hiển thị, không ràng buộc với provider thật

- **File:**
  - `web/lib/r3/model.ts:98–137` (`ragLlm`, `privacyText`, `composerSentTo`) đọc `SARAG_RAG_GENERATION_LABEL` qua `web/lib/chat/rag-provider.mjs:48`;
  - API chọn provider thật bằng `SARAG_GENERATION_PROVIDER` (`src/sarag/app/generation.py`);
  - ràng buộc duy nhất giữa hai biến là chú thích trong `web/.env.example:15–21`.
- **Bằng chứng:**
  - Cấu hình hiện tại nhất quán: local và `scripts/gcp/scholarlens-synthetic.ps1:71,85` đều đặt `test-double`.
  - Probe: Trợ giúp ghi "không có dữ liệu nào được gửi tới nhà cung cấp AI bên ngoài".
  - Không có kiểm tra lúc chạy nào so nhãn với nhãn `TEST_DOUBLE`/`LIVE_LLM` mà API trả về trong từng câu trả lời (`web/lib/chat/chat-client.mjs` chỉ đòi một trong hai nhãn).
- **Ảnh hưởng:** nếu sau này API bật Gemini/OpenAI mà web vẫn để `SARAG_RAG_GENERATION_LABEL=test-double`, giao diện sẽ khẳng định sai là dữ liệu không rời máy chủ. Đây là sai lệch quyền riêng tư tiềm ẩn. Hiện chưa xảy ra.
- **Tái hiện (cấu hình):** API chạy `SARAG_GENERATION_PROVIDER=gemini` (hoặc chỉ cần API trả nhãn `LIVE_LLM`), web chạy `SARAG_RAG_GENERATION_LABEL=test-double`. Mở Trợ giúp → Quyền riêng tư.
- **Điều kiện đóng (một trong hai cách):**
  - BFF fail-closed: một câu trả lời mang `LIVE_LLM` trong khi nhãn là `test-double` thì bị coi là lỗi cấu hình. Không hiển thị câu trả lời, ghi log, và giao diện dùng câu chữ "không rõ".
  - Hoặc câu chữ không dựa vào nhãn tự khai báo, mà dựa vào trạng thái API báo ra (ví dụ `/ready`).

  Kèm test cho trường hợp lệch cấu hình. Bắt buộc trước khi bật LLM thật cho đường RAG.

### F-03 · Thấp · "Tối đa sáu lượt trước" không khớp đơn vị thật

- **File:** `web/lib/r3/model.ts:121`, so với `web/lib/chat/rag-provider.mjs:62`.
- **Bằng chứng:** `rag-provider.mjs:62` gửi tối đa 6 *tin nhắn* (≈ 3 cặp hỏi–đáp), mỗi tin cắt ở 1.500 ký tự. Giao diện dùng "lượt" cho một cặp hỏi–đáp.
- **Ảnh hưởng:** câu chữ nói nhiều hơn thực tế (sai theo hướng an toàn), nhưng vẫn không chính xác.
- **Tái hiện:** Trợ giúp → Quyền riêng tư (backend `rag`).
- **Điều kiện đóng:** ghi "tối đa sáu tin nhắn gần nhất (ba lượt hỏi–đáp), mỗi tin tối đa 1.500 ký tự", hoặc tương đương.

### F-04 · Thấp · Link sâu để trống vùng nội dung nếu bundle JavaScript không tải được

- **File:** `web/app/globals.css:295`, `web/app/layout.tsx` (`ROUTE_HINT`).
- **Bằng chứng:** probe `bundleBlocked` (chặn `/_next/static/chunks/*.js`, mở `#/explore`) cho kết quả `route=explore`, `mounted=null`, `visibility=hidden`.
- **Ảnh hưởng:** khi bundle lỗi (mạng, CDN), vùng nội dung trống thay vì hiện màn mặc định do server render. Màn đó cũng không tương tác được khi thiếu JS, nên mức ảnh hưởng thấp. Khi tắt hẳn JavaScript thì không bị ảnh hưởng (probe `noJs`: `visibility=visible`). Route lạ và route admin với khách đều hiện màn Chat sau khi mount (probe `deepLinks`).
- **Tái hiện:** chặn chunk JS, mở `/#/explore`.
- **Điều kiện đóng:** gate có giới hạn thời gian (ví dụ animation CSS đưa `visibility` về `visible` sau 2–3 giây), hoặc ghi nhận chấp nhận rủi ro.

### F-05 · Thấp · Dải thông báo xuống nhiều dòng trên mobile

- **File:** `web/app/r3/App.tsx` (khối `.strip`).
- **Bằng chứng:** cao 56 px (2 dòng) ở 390 px và 72 px (3 dòng) ở 320 px. Câu chữ đã đúng một câu như owner yêu cầu.
- **Ảnh hưởng:** chiếm thêm 1–2 dòng trên mobile.
- **Điều kiện đóng:** owner chấp nhận, hoặc rút gọn hiển thị trên mobile (ví dụ ẩn chữ "Giới thiệu" thành biểu tượng). Không bỏ câu tuyên bố độc lập.

### F-06 · Thấp · Dữ liệu định danh vận hành trong lịch sử Git và evidence của Dev

- **File:**
  - `docs/review/gcp_dev_deploy_evidence/p3_04_cloudsql_create.log:9` (địa chỉ IP công khai của Cloud SQL);
  - email tài khoản vận hành trong `docs/SCHOLARLENS_GCP_OPERATIONS_RUNBOOK.md` và 9 file `docs/review/GCP_DEV_*`/evidence;
  - số project và OAuth client ID (không phải secret) trong evidence và lịch sử script trước `6dc5cd1`.
- **Bằng chứng:**
  - Quét dòng thêm vào trong `b5107bf..0ba3d59`: 6 lần email cá nhân, 1 OAuth client ID, 1 IP công khai.
  - Không có khóa API, token, private key hay DSN kèm mật khẩu thật. Các DSN đều là placeholder `<password>`/`<local>`, hoặc `app:pw` trong test.
- **Ảnh hưởng:** repository chỉ ở local, chưa push. Gói ứng viên đã loại `docs/review` và thay email, số project. Nếu sau này push công khai, những dữ liệu này sẽ lộ.
- **Điều kiện đóng:** giữ repository private. Trước mọi lần công bố repository: scrub lịch sử, hoặc công bố từ gói ứng viên thay vì từ Git.

### Ghi nhận (không cần sửa trong Phase 9B)

- **G-01:** luật dư lượng của `make-submission.ps1` chỉ bắt địa chỉ Gmail. Email cá nhân ở tên miền khác sẽ không bị chặn tự động. Quét tay gói hiện tại: chỉ còn email fixture (`@example.*`, `someone@hust.edu.vn` trong test, `a@b.example`…).
- **G-02:** trong gói, build mặc định (HUST) dừng với lỗi `ENOENT` thô, chưa có thông báo dễ hiểu. Dù vậy đây là fail-closed, và `SUBMISSION_NOTES.md` có ghi lệnh build synthetic.
- **G-03:** `RELEASE.json.tree` là tree của commit nguồn, không phải của nội dung đã biến đổi. Có thể tái lập bằng cách chạy lại script: hai lần sinh từ `0ba3d59` cho `SHA256SUMS.txt` giống hệt nhau.
- **G-04:** hồ sơ synthetic build được khi không có tín hiệu deploy (ví dụ `docker build` cho Cloud Run dev, đúng thiết kế Phase 7). Nội dung là dữ liệu hư cấu, có nhãn; không ảnh hưởng tới publication isolation của HUST.
- **G-05:** hygiene gate không kiểm *nội dung* `web/content/dev_synthetic`. Việc này do test generator trong `npm test` đảm nhận (`phase7.test.mjs`, chạy trong CI `ci.yml:118` và trong `test:fixture`).
- **G-06:** câu ở Trợ giúp "ANSWER: Có dẫn chứng từ dữ liệu tổng hợp của backend" chỉ đúng khi corpus còn synthetic. Cần cập nhật khi tích hợp corpus thật.

## 3. Kết quả theo tám nhóm kiểm tra

| # | Nhóm | Kết quả | Chi tiết |
|---|---|---|---|
| 1 | Hygiene allowlist | **PASS** | Thử 8 dạng đường dẫn lách trên `check_r3_metadata`: `//`, chữ hoa, thư mục con, `./`, `../hust_r3`, `Dev_Synthetic`, `.bak`, `data.json/x`. Cả 8 đều bị chặn. Hygiene trên Dev: 0 lỗi / 454 file. Test `@needs_hust` chạy trong Dev (10 pass) và chỉ skip khi vắng snapshot |
| 2 | Release packaging | **PASS** | Gói từ `0ba3d59`: 287 file. Không có `web/content/hust_r3`, không có `web/publication/PUBLICATION_MANIFEST.json`, không có `docs/review`, `.env*` (trừ `.env.example`), `config.local.ps1`, client JSON. Checksum 0 lệch. Hai lần sinh cho `SHA256SUMS` giống hệt (`06ca5f37…fd585`) |
| 3 | Secret và dữ liệu cá nhân | **PASS** (kèm F-06) | Quét regex (AIza, GOCSPX, sk-, ya29, private key, ghp_, xox, AKIA, JWT, `client_secret`) trên các dòng thêm vào: chỉ trùng chính mẫu regex trong script. gitleaks không cài trên máy (xem mục 5) |
| 4 | Link sâu, hydration, CSP, không JS | **PASS** (kèm F-04) | Gợi ý route đặt trước lần vẽ đầu; mọi route hiện sau khi mount; không lỗi trang. CSP `script-src 'self' 'unsafe-inline'` sẵn có (`web/next.config.mjs:15`), nên script inline không bị chặn và không cần nới CSP |
| 5 | Câu chữ quyền riêng tư | **PASS** (kèm F-02, F-03) | Đối chiếu từng câu với `rag-provider.mjs`, `generation.py`, `route.ts`: RAG không gửi chương trình; Gemini và synthetic nhận ngữ cảnh chương trình; `/api/ask` chỉ `{query}` |
| 6 | Bố cục ô nhập và accessibility | **PASS** (mô phỏng) | Khảo sát 76 lần chụp: 0 control bị che, 0 focus bị che, 0 axe, 0 tràn ngang, 0 lỗi trang. Bàn phím: badge tới được bằng Tab, Enter mở, Space đóng, outline 2 px. Nút phạm vi có `aria-expanded`/`aria-controls`, Enter mở và focus vào ô chọn. Trợ giúp mở đúng mục Quyền riêng tư, Escape trả focus. `prefers-reduced-motion` tắt animation. 320 px không tràn ngang. Thiết bị thật: NOT_VERIFIED_ON_DEVICE |
| 7 | Publication isolation | **PASS** | e2e SEC-01 (34–36, 38) đạt. Harness: `guest_no_unpublished`, `guest_no_hust_records`, `rag_pending_not_cited`, `ask_pending_not_retrieved`, `ask_rejected_not_retrieved` đạt. Gói không chứa dữ liệu HUST. Hồ sơ synthetic bị từ chối với cả 6 tín hiệu deploy |
| 8 | SEC-01/02/03, reservation và quota | **PASS** | `git diff b5107bf..0ba3d59` không chạm `web/app/api`, `web/lib/chat`, `web/lib/server`, assertion, origin, publication, `next.config.mjs`, migrations. Ở `src` chỉ xóa dead code trong `pipeline/context.py` (không còn tham chiếu). e2e SEC-02/03 (24–32) đạt, 1 skip (33, cần URL quản trị PG). Harness `rag_settled_from_usage`, `nothing_held` đạt |

## 4. UI vòng 2 so với định hướng owner

| Định hướng owner | Kết quả |
|---|---|
| Một badge "Chế độ thử nghiệm" | Đạt. Chỉ hiện khi có `SYNTHETIC_ONLY`/`TEST_DOUBLE`; chú giải giữ đủ mã nhãn |
| Dải thông báo một dòng | Đạt về câu chữ; trên mobile xuống dòng (F-05) |
| Chi tiết → Chat không tự gửi | Đạt: 0 request `/api/chat`/`/api/ask`, 0 lượt, hash giữ `p`, `c` |
| Hội thoại cuộn riêng, ô nhập không đè | Đạt (khảo sát, mọi vị trí cuộn, 10 viewport) |
| Nhãn quyền riêng tư theo provider | Đạt với cấu hình hiện tại; F-02 cho trường hợp lệch cấu hình |
| Câu chữ chọn chương trình | **Cần sửa theo đề xuất "Chương trình tham chiếu"** (F-01) |

## 5. Gate không xác minh được

| Gate | Trạng thái | Lý do |
|---|---|---|
| Review độc lập thật sự | **NOT_SATISFIED** | Người review là agent đã triển khai |
| iOS Safari, bàn phím ảo thật, Android Chrome thật | **NOT_VERIFIED_ON_DEVICE** | Không có thiết bị. Viewport thấp mô phỏng trong Chrome headless không thay được thiết bị thật |
| Trình đọc màn hình (NVDA, VoiceOver, TalkBack) | NOT_VERIFIED | Không có môi trường |
| Đăng nhập Google thật với tài khoản thật | NOT_VERIFIED | Chỉ kiểm redirect và provider (harness `auth_google_provider`) |
| Test cần URL quản trị DB (`SARAG_TEST_RAG_ADMIN_URL`, `SARAG_TEST_PG_ADMIN_URL`) | NOT_RUN | 9 test Python và 1 e2e bị skip; review không tìm hay dùng thông tin đăng nhập DB |
| gitleaks | NOT_RUN | Công cụ không cài trên máy; đã thay bằng quét regex |
| `web/tests/r3.browser.mjs` | NOT_RUN | Bộ kiểm trình duyệt cũ, cần môi trường R3 riêng |

## 6. Submission

- Bản hiện có trong `D:\VSC\Đồ án 2026\ScholarLens-Submission\` (commit `ed3f4fb`, 291 file) còn chứa snapshot HUST và email vận hành. Trạng thái: **SUPERSEDED — DO NOT DISTRIBUTE**. Review không sửa hay xóa thư mục này.
- **Khuyến nghị:** sinh bản chính thức mới, không dùng `-IncludeHustSnapshot`, chỉ sau khi:
  1. sửa F-01 (owner đề xuất), và tốt nhất cả F-02;
  2. owner nghiệm thu UI;
  3. một reviewer độc lập khác xác nhận báo cáo này.

  Script từ chối thư mục đích không trống, nên phải đổi tên hoặc lưu trữ thư mục cũ trước.
- Chi tiết kiểm tra: `SUBMISSION_SECURITY_CHECKLIST.md`. Số liệu: `PHASE9B_REVIEW_TEST_RESULTS.json`. Evidence: `D:\VSC\ScholarLens-Archive\phase9b-review-0ba3d59\`.
