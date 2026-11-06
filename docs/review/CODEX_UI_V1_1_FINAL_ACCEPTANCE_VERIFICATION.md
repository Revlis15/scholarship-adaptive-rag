# ScholarLens UI/UX v1.1 — Final acceptance verification

Ngày: 06/11/2026. Reviewer: Codex, độc lập với tác giả triển khai Claude Code.

**Verdict: PASS_WITH_LIMITATIONS. F-01 đến F-08 đều FIXED.** Hai va chạm bổ sung về “phải nộp hồ sơ” và documents/process cũng đã được xác minh sửa đúng. Không phát hiện P1/P2 mới hoặc hồi quy security/data gate trong phạm vi nghiệm thu.

**Đủ điều kiện chuyển đúng candidate dưới đây sang owner review trước commit**, với các giới hạn được ghi ở mục 7. Đây là kết luận nghiệm thu kỹ thuật **local UI/UX v1.1**, không phải owner approval, quyền commit, quyền phát hành hoặc xác nhận production readiness. Reviewer không stage/commit/push/merge/deploy và không sửa application source/test tác giả.

## 1. Source identity, gồm file untracked bắt buộc

| Thuộc tính | Kết quả tự xác minh |
|---|---|
| Worktree | `D:\VSC\Đồ án 2026\scholarship-adaptive-rag-r3` |
| Branch | `feat/staging-app` |
| HEAD | `9363329dce44dca148ad8ec430beab23854e9109` |
| SHA-256 `git diff --binary` | `aaa5fc58f728526319f30d58f9cd7f76d4249e082447ac335e42528ecb29713d` — **khớp** |
| File untracked cần thiết | `web/tests/classifier-audit-cases.mjs` |
| SHA-256 file untracked | `0f9d195c4276ce6f2d8f279fe2b73b7bf290ec2e64ac1490cbb7af3f2b5afd02` — **khớp** |
| Status đầu lượt | 9 tracked modified; 290 untracked files tính đệ quy; staged diff rỗng |
| Tổng tracked diff so với HEAD | 1421 insertions, 210 deletions, 9 file |
| Candidate trước F-08 đã review | Diff SHA-256 `381f6270b78f9f2217fab924d8105eac248b21be8eaefbedd427c9fb0fd0d7ce` |

Identity nghiệm thu là **HEAD + tracked working diff + file test untracked có hash ở trên**. Chỉ dùng tracked diff sẽ bỏ sót dependency test bắt buộc. Các untracked còn lại chủ yếu là báo cáo/evidence/bundle lịch sử, không tự động trở thành application patch.

Đã đối chiếu đầy đủ delta so với bản sao candidate trước F-08: chỉ `model.ts`, `r3-tables.test.mjs`, `r3.browser.mjs` có delta tracked mới; thêm file matrix untracked. Sáu file CSS/App/Chat/Dialogs/Learner/controller không đổi byte. Không có delta vào API, auth, backend, metadata hoặc data/security gates. [f08-delta.diff](codex_ui_v1_1_acceptance_evidence/f08-delta.diff) và [source-identity.json](codex_ui_v1_1_acceptance_evidence/source-identity.json) lưu diff riêng, status và hash toàn bộ 299 file modified/untracked ban đầu.

Test chạy trong `%TEMP%\codex-ui-v11-final-acceptance`, không có `.env.local`, bằng production build của source hiện tại **có cả test untracked**. Hash 10 file source/test cần thiết khớp worktree. Dependency ứng dụng theo lockfile hiện có; Puppeteer/axe dùng capabilities riêng ngoài ứng dụng. Runtime: Node `22.14.0`, npm `11.18.0`, Chrome headless, axe-core `4.14.0`, Python `.venv` của worktree. Backend synthetic bind loopback với key/session/tài khoản giả của test.

Đã đọc báo cáo F-08/classifier audit, review F-07, các báo cáo corrective/review trước đó; source và test liên quan; matrix, script `audit_compare.mjs`, JSON audit và hai JSON browser F-08 trước/sau. Không nhận kết quả tác giả thay cho kiểm thử độc lập.

Phạm vi nghiệm thu giữ nguyên: **học bổng và chương trình trao đổi quốc tế dành cho sinh viên HUST**, đa quốc gia; không giới hạn UK và không thêm dữ liệu ngoài HUST.

## 2. Xác minh source F-08 và hai va chạm audit

Source chính: [model.ts](../../web/lib/r3/model.ts), [matrix](../../web/tests/classifier-audit-cases.mjs), [unit](../../web/tests/r3-tables.test.mjs), [browser G4](../../web/tests/r3.browser.mjs).

`asksDeadline` gỡ các cụm mang nghĩa giới hạn trước khi tìm từ/cụm thời gian nguyên từ. Vì vậy “hạn chế/giới hạn” không tự trở thành deadline; “hạn nộp”, “thời hạn”, “gia hạn”, “hạn cuối” vẫn nhận diện. Eligibility được bổ sung tuổi/ngành/nhóm sinh viên. Không hardcode programme hoặc cycle ID trong classifier.

Thứ tự chính hiện tại: credit → deadlines → nghĩa vụ tài chính → cụm hỏi cách nộp rõ ràng → documents → nộp nói chung → eligibility → benefits. Đây là precedence của heuristic một category, không phải khẳng định mọi câu nhiều ý có một nhãn ngữ nghĩa duy nhất.

`PAYS` đã bỏ “nộp” khỏi dấu hiệu tài chính chung: “phải nộp hồ sơ” không còn bị coi là trả tiền. “Có phải nộp học phí không?” vẫn thành obligations nhờ danh từ phí; “phải đóng” vẫn là dấu hiệu trả tiền. Cụm quy trình/cách nộp được xét trước documents, trong khi câu hỏi thành phần giấy tờ vẫn là documents.

`makeCtx`, `scopeRefs`, N-pointer renderer, contract `{query}` và metadata không đổi. Expected category của reviewer được ghi theo nội dung câu hỏi; expected source/locator lấy trực tiếp từ coverage/subcalls, **không gọi classifier để tạo đáp án kỳ vọng**.

### Các đối chứng bắt buộc đã qua UI

Tất cả câu dưới đây được gửi tại **ba chương trình/kỳ × hai viewport 1440×900 và 390×844**:

| Câu hỏi | Nhóm thực tế | Kết quả |
|---|---|---|
| Chương trình có hạn chế đối tượng tham gia không? | eligibility | PASS |
| Điều kiện tham gia có hạn chế đối với sinh viên năm nhất không? | eligibility | PASS |
| Có giới hạn độ tuổi ứng tuyển không? | eligibility | PASS |
| Sinh viên ngành nào được tham gia? | eligibility | PASS |
| Hạn nộp hồ sơ là khi nào? | deadlines | PASS |
| Thời hạn đăng ký chương trình là ngày nào? | deadlines | PASS |
| Có thể gia hạn thời gian nộp không? | deadlines | PASS |
| Hạn cuối đã kết thúc chưa? | deadlines | PASS |
| Có phải nộp hồ sơ bản cứng không? | process | PASS |
| Nộp hồ sơ ở đâu? | process | PASS |
| Quy trình nộp hồ sơ như thế nào? | process | PASS |
| Hồ sơ cần những giấy tờ gì? | documents | PASS |
| Có phải nộp học phí không? | obligations | PASS |
| Phải đóng những khoản phí nào? | obligations | PASS |

Không coi documents/process là tương đương: cả topic heading lẫn source ID/locator đều được kiểm riêng. Hai ca audit bổ sung được đóng; đặc biệt hồi quy “phải nộp hồ sơ” từ F-07 không còn dẫn tới nguồn hóa đơn/bảo hiểm.

## 3. Kiểm toán ma trận và 15 câu độc lập

`AUDIT_CASES` chứa 40 expected literal, có lý do/chủ đề va chạm ghi riêng; không tham chiếu `classifyQ` để sinh `want`. Reviewer đã đối chiếu nội dung câu và expected. Không thể chứng thực thứ tự tác giả suy nghĩ trong quá khứ từ comment, nhưng code/data hiện tại cho thấy kỳ vọng không được lấy từ output classifier.

Coverage: eligibility 11, deadlines 8, benefits 6, obligations 6, documents 3, process 4, credit 1, không chủ đề 1. Bao phủ bảy nhóm mà classifier hiện tự nhận diện và trạng thái không có topic; không tuyên bố bao phủ mọi chủ đề có thể có trong coverage metadata hoặc toàn bộ tiếng Việt.

Đã tự transpile và chạy **source thật** của Git HEAD, candidate trước F-08 và candidate hiện tại trên cùng matrix, đồng thời chạy lại `audit_compare.mjs`:

| Phiên bản | Sai trên 40 câu nguyên bản |
|---|---|
| Git HEAD | **17/40** |
| Candidate trước F-08 | **10/40** |
| Candidate hiện tại | **0/40** |

Reviewer chạy đủ bốn biến thể **nguyên bản, uppercase, Unicode NFD, dấu câu/khoảng trắng** cho từng câu trên cả ba phiên bản. Candidate đạt **160/160** cho matrix. Không chỉ nhận boolean tổng hợp từ tác giả.

Ba câu `AMBIGUOUS_CASES` được chạy và ghi riêng, **không tính là PASS**:

- “Điều kiện và hạn nộp hồ sơ là gì?” → deadlines.
- “Học bổng được chi trả khi nào?” → benefits.
- “Bằng cấp có được công nhận không?” → credit.

Đây là giới hạn về chọn một topic/thời điểm chi trả/công nhận bằng và tín chỉ đã công khai, không phải bằng chứng một category duy nhất luôn đúng. Không ép expected hoặc âm thầm loại chúng khỏi báo cáo.

### 15 câu reviewer, không trùng matrix

| Câu đối chứng độc lập | Expected / thực tế |
|---|---|
| Sinh viên ngành Kỹ thuật điện có được ứng tuyển không? | eligibility |
| Sinh viên năm cuối có đủ điều kiện nhận tài trợ không? | eligibility |
| Có giới hạn tuổi đối với ứng viên HUST không? | eligibility |
| Thời gian nhận hồ sơ bắt đầu vào ngày nào? | deadlines |
| Hạn cuối của đợt tuyển đã qua chưa? | deadlines |
| Nếu xin gia hạn nộp hồ sơ thì mốc mới là ngày nào? | deadlines |
| Hỗ trợ tài chính bao gồm chi phí đi lại không? | benefits |
| Chương trình có hỗ trợ một phần học phí không? | benefits |
| Trợ cấp sinh hoạt phí được nêu trong nguồn nào? | benefits |
| Sinh viên phải đóng lệ phí xét tuyển bao nhiêu? | obligations |
| Tôi có phải tự chi trả bảo hiểm y tế không? | obligations |
| Quy trình ứng tuyển yêu cầu nộp hồ sơ theo hình thức nào? | process |
| Có thể nộp hồ sơ qua email không? | process |
| Bộ hồ sơ ứng tuyển cần những giấy tờ và chứng nhận nào? | documents |
| Các tín chỉ học tại trường đối tác có được công nhận không? | credit |

Cả 15 đúng trên bốn biến thể: **60/60**. Thêm 14 câu bắt buộc × 4 cũng đúng; tổng classifier candidate trong probe riêng **276/276**. Ma trận reviewer được lưu trước khi chạy, kiểm tự động không trùng câu tác giả; không sinh expected từ classifier. Kết luận giới hạn ở mẫu kiểm toán có chủ đích này, không yêu cầu viết lại thành NLP/LLM classifier.

Bằng chứng: [classifier-independent.json](codex_ui_v1_1_acceptance_evidence/classifier-independent.json), `reviewer-cases.json`, `audit-comparison-rerun.json`, source HEAD và trước F-08 lưu cùng evidence.

## 4. UI/N-pointers độc lập

Probe chính gửi **138 lượt qua UI** với backend synthetic thật trên loopback:

- 14 câu bắt buộc × 3 programme/cycle × 2 viewport = 84 lượt.
- 15 câu độc lập × 3 programme/cycle tại mobile = 45 lượt.
- 3 biến thể chữ hoa/NFD/dấu câu × 3 programme/cycle = 9 lượt.

Expected pointers được lấy trực tiếp từ metadata cho category mong đợi, xét cả subcalls và trạng thái coverage. Eligibility còn được so với danh sách cố định từ yêu cầu nghiệm thu. Kết quả tại cả desktop/mobile:

| Phạm vi | Eligibility | Deadlines thật | Process |
|---|---|---|---|
| Ulsan HUST-007/HUST-007 | `HUST-007 · §1` | `HUST-007 · §4`; `DOC-005 · §1 · p1`; `DOC-005 · §7 · p3` | `HUST-007 · §4`; `HUST-007 · §5` |
| Porto HUST-003/HUST-003 | `HUST-003 · §2`; `V21-002 · §3.2`; `V21-004 · §3.2` | `HUST-003 · §7`; `V21-018`, locator rỗng | `HUST-003 · §4`; `V21-002 · §4.2`; `V21-004 · §4.2` |
| Osaka HUST-009/HUST-040 | `DOC-015 · §1` | `DOC-015 · §2`; `HUST-040 · §IV` | `DOC-015 · §3` |

Documents được kiểm độc lập: Ulsan `HUST-007 · §3` và `DOC-005 · §1 · p1`; Porto `V21-002 · §4.3`, `V21-004 · §4.3`; Osaka `DOC-015 · §3`. Dù Osaka có cùng locator cho documents/process, hai category và heading vẫn phải đúng; không dùng sự trùng locator để cho qua sai intent.

Các câu học phí/phải đóng vẫn dẫn đúng obligations. Câu hỗ trợ kinh phí/học phí giữ benefits theo F-07. Không đổi admission, trạng thái xác minh, source hay locator gốc để làm PASS; không suy diễn Osaka không học bổng thành có tài trợ. E từ API synthetic nằm riêng với N metadata HUST, có disclosure; không giả HUST excerpt hoặc xác nhận số tiền/hạn nộp hiện hành.

Proxy reviewer nằm **giữa BFF và backend** ghi nhận **138 request, tất cả chỉ có `query` và nguyên văn user**, gồm NFD/dấu câu. Không gửi programme ID, cycle ID, source scope hoặc ngầm append scope vào query. Không coi UI scope là retriever scope.

Raw probe có **300/301 assertions PASS**. Một false negative của probe riêng được giữ nguyên để kiểm toán: câu tín chỉ tại Ulsan có classifier `credit`, nhưng coverage là `NOT_FOUND`, refs rỗng; UI không hiện heading/nguồn N là đúng. Predicate cũ yêu cầu heading dù expected và actual đều `[]`. [probe-adjudication.json](codex_ui_v1_1_acceptance_evidence/probe-adjudication.json) ghi riêng lý do và raw observation; không sửa source hoặc assertion tác giả, không tính thành lỗi sản phẩm hoặc bịa N-pointer. Sau đối chiếu coverage, không còn sai lệch sản phẩm trong 138 lượt này.

Bằng chứng: [ui-acceptance.json](codex_ui_v1_1_acceptance_evidence/ui-acceptance.json), script reviewer, 18 ảnh category tại 3 phạm vi × 2 viewport × eligibility/process/documents. Đã kiểm trực quan các ảnh đại diện và đối chiếu DOM/geometry/focus trong probes.

## 5. Kết luận F-01 đến F-08 và kiểm thử tự chạy

| Finding | Trạng thái | Bằng chứng chính hiện tại |
|---|---|---|
| F-01 thuật ngữ chương trình | **FIXED** | Thẻ/Detail/Chat dùng chương trình; Osaka/NCKU giữ kind nguồn và funding unknown; probe bốn viewport |
| F-02 intent điều kiện | **FIXED** | Ulsan/NCKU, gợi ý nguyên bản và sửa draft trước gửi; điều kiện có tài trợ vẫn eligibility |
| F-03 giữ cycle | **FIXED** | HUST-040 được giữ; cycle sai/không chọn/đổi chương trình được xử lý đúng |
| F-04 first Browser Back/focus | **FIXED** | Back lần đầu tại 1440/390 giữ filter/scroll/focus; fallback khi thẻ bị bỏ lưu |
| F-05 accessible name | **FIXED** | Chrome AX names; tag `wcag21a` và scan các bề mặt mới/admin |
| F-06 hint động | **FIXED** | Đọc nội dung UI khi chọn/bỏ riêng kỳ/đổi/bỏ chương trình |
| F-07 kinh phí và phí phải đóng | **FIXED** | G3, unit tiền bạc, probe tài trợ/nghĩa vụ; `{query}`/E-N không hồi quy |
| F-08 hạn chế/giới hạn | **FIXED** | Bốn câu điều kiện + bốn deadline thật, source/locator đúng cả ba phạm vi/hai viewport |
| Audit “phải nộp hồ sơ” và documents/process | **FIXED** | Câu cách nộp không dẫn obligations/documents; thành phần hồ sơ và học phí giữ nhóm riêng |

Probe reviewer kế thừa đã được chạy lại trên candidate hiện tại: **69/69 assertions PASS**, gồm 15 scan axe và admin mobile; không chỉ dựa G2 của tác giả. CSS và UI/controller không có delta mới so với candidate F-07 đã review.

| Kiểm thử | Tác giả báo cáo | Tự chạy độc lập |
|---|---|---|
| Unit | 91/91 | **91/91 PASS** |
| Typecheck | PASS | **PASS** |
| Production build + metadata gate | PASS | **PASS**, 0 problem trước/sau; 169 file build/5 needles |
| E2E | 23/23 | **23/23 PASS** |
| Browser viewport/content/interactions | 40/40 · 10/10 · 59/59 | **Khớp, PASS** |
| R3 regression/integration | 82/82 · 103/103 | **Khớp, PASS** |
| Acceptance v1.1 | 34/34 | **34/34 PASS** |
| Corrective G2/G3/G4 | 43/43 | **43/43 PASS** (30 + 7 + 6) |
| Axe trong harness | 35 trạng thái không violation | **35/35 không violation theo tags đã chọn** |
| Axe incomplete | 49 | **49 UNRESOLVED**: 14 overlap, 35 gradient |
| Backend requests harness | 243; 0 body ngoài query | **243; 0 ngoài query** |
| SSR scripts-off | 1/1 | **1/1 PASS**, không phải SSR từng hash route |
| Python | 392 passed | **392 passed** |
| Hygiene `--r3-worktree` | Khớp snapshot | **Khớp quyết định owner hiện có** |
| Classifier reviewer | — | **276/276**, riêng matrix 160/160 và 15 câu mới 60/60 |
| UI reviewer | — | **138 lượt**, raw 300/301 assertions; một lỗi predicate đã phân loại, không có product mismatch |
| Regression reviewer | — | **69/69**, 15 scan axe không violation; 14 incomplete trên tập scan riêng |

15 scan riêng có tập trạng thái khác, nên 14 incomplete ở đó **không thay thế hoặc giảm** 49 incomplete của harness đầy đủ. Các request reviewer (138 qua proxy; 9 BFF trong probe cũ) ghi riêng, không cộng vào số 243 để so với tác giả.

Lệnh chính: `npm ci --ignore-scripts --offline`, `npm test`, `npm run typecheck`, `npm run build`, `npm run test:e2e`; `node tests/r3.browser.mjs <capability-dir> http://127.0.0.1:18765 ../browser.json <r2/DESIGN.md>` trong bản sao web; `.venv/Scripts/python.exe -m pytest -q` và `scripts/check_repo_hygiene.py --r3-worktree` trong worktree. Các script reviewer `classifier-independent.mjs`, `ui-acceptance.mjs`, `legacy-verification.mjs` và `audit_compare.mjs` được chạy với source/baseline tương ứng lưu trong evidence. Không thay test của tác giả để đạt kết quả.

## 6. Security, dữ liệu, API và findings mới

**Không có P1/P2 mới trong phạm vi kiểm toán.** Hai va chạm được audit đã được sửa và tái hiện đúng sau sửa; các câu mơ hồ/đa intent không bị biến thành blocker mới.

Snapshot giữ **HUST-R3-META-2.1.4**, digest `ec2f2f99e539e01e17d207a84f8e8d0301f7cc723f10d3fe088f56d66ec962fe`. Metadata, schema, URL policy, manifest và quyết định F-01 metadata không đổi. Không mở admission/index/publish/guest gate hoặc thay corpus/Gold/QREL.

Không có delta API/auth/Origin-CSRF/CSP/backend; E2E/bundle scan/security regressions PASS. Google OAuth, invite allowlist và admin server projection giữ nguyên; các session được tạo cho test không phải bypass sản phẩm. Không phát hiện metadata/admin leak cho signed-out hoặc learner trong các ca đã chạy. Không có regression mới ở admin navigation/drawer/mobile accessible name. Không tuyên bố admin pixel-identical với R3 gốc: các thay đổi trình bày dùng chung đã được ghi trong review trước.

ANSWER, ABSTAIN, CLARIFY và API ERROR giữ semantics và fail-closed response validation; retry/provenance không hồi quy. Backend synthetic và nguồn metadata HUST vẫn là hai lớp riêng. Không xác nhận lại nội dung/hiệu lực nguồn từ website bên ngoài trong verification local này.

## 7. Limitation được giữ riêng, không chặn nghiệm thu local

- Gõ tiếng Việt không dấu chưa được hỗ trợ đầy đủ ở classifier. Có thể không có N-pointer; không đồng nghĩa metadata không có thông tin. Không mở rộng hỗ trợ không dấu trong vòng này.
- Câu nhiều intent hiện chọn một category; không có multi-intent retrieval. Các câu mơ hồ không nhất thiết có một expected duy nhất. Heuristic/40 câu/15 đối chứng không chứng minh mọi cách diễn đạt tiếng Việt đều đúng.
- **49 node axe incomplete: UNRESOLVED**; chưa đo contrast từng node. Quan sát `region` best-practice từ R3 không được coi đã sửa. **Không tuyên bố WCAG compliance.**
- **AC-13: BLOCKED** do chưa có backend/model evaluation về “3 ý/ít nguồn”. Renderer fixture không chứng minh generation làm theo chỉ dẫn.
- **Thiết bị thật, OAuth thật, screen reader, native zoom 200%: NOT_RUN.** Bàn phím ảo/safe area, staging/production thật chưa được xác minh trong lượt local này.
- Lưu/lịch sử/checklist vẫn session-only. HUST metadata không phải chứng cứ backend đã truy xuất; API chỉ query. Không suy diễn tài trợ, điều kiện, hạn nộp hoặc quyền lợi từ tên chương trình.

Các giới hạn trên phù hợp ranh giới nghiệm thu local UI v1.1 được yêu cầu, cần được owner thấy rõ khi review; không yêu cầu NLP/LLM classifier mới, multi-intent retrieval hoặc đổi backend trong vòng này.

## 8. File cần đưa vào commit nếu owner cho phép

### Bắt buộc cho candidate source/test: 10 file

**Source ứng dụng (7):**

```text
web/app/globals.css
web/app/r3/App.tsx
web/app/r3/Chat.tsx
web/app/r3/Dialogs.tsx
web/app/r3/Learner.tsx
web/app/r3/controller.ts
web/lib/r3/model.ts
```

**Tests (3):**

```text
web/tests/r3-tables.test.mjs
web/tests/r3.browser.mjs
web/tests/classifier-audit-cases.mjs
```

**Không bỏ sót `classifier-audit-cases.mjs` chỉ vì đang untracked**: unit test import file này. Không có thay đổi package/dependency, API, auth, metadata hoặc backend cần đưa vào patch v1.1 hiện tại.

### Tài liệu/evidence nên chọn đưa kèm để giữ audit trail

- Báo cáo nghiệm thu này và `SCHOLARLENS_UI_V1_1_F08_AND_CLASSIFIER_AUDIT_REPORT.md`.
- Báo cáo implementation/corrective/F-07 cùng các review độc lập trước đó nếu owner muốn lưu trọn lịch sử đóng findings. Đây là audit trail, không phải application source bắt buộc.
- Matrix comparison, `f08_before_fix.json`, `f08_after_fix.json`, `classifier_audit_head_candidate_after.json`, `audit_compare.mjs` và evidence cuối trong `codex_ui_v1_1_acceptance_evidence/`: manifest, identity, preservation, kết quả test/probe; chọn ảnh cần thiết theo chính sách dung lượng repository.
- Nếu chỉ commit một tập evidence gọn, giữ ít nhất identity/hash, kết quả unit/build/E2E/browser, classifier audit, UI probe, adjudication và manifest của tập được lưu; không viết lại lịch sử FAIL thành PASS.

### Lịch sử/bundle không tự động gom vào commit UI v1.1

Các báo cáo gốc `CLAUDE_R3_*`, `CODEX_R3_*`, audit R3 cũ, `R3_*REVIEW_BUNDLE.zip`, ZIP evidence/signoff/staging và `docs/review/ui_v1_1_evidence.zip` là artifact lịch sử cần phân loại riêng. Không dùng toàn bộ untracked như danh sách file mặc định để commit. Không xóa, sửa hoặc stage các artifact này trong lượt nghiệm thu; owner quyết định lưu trữ riêng theo quy trình dự án.

## 9. Kết luận nghiệm thu

**PASS_WITH_LIMITATIONS.** F-01 đến F-08 và hai va chạm audit được xác minh FIXED; không có P1/P2 mới trong các ca rõ nghĩa đã kiểm. Các boundary API/auth/metadata/security/provenance không hồi quy. Candidate có identity ở mục 1 **đủ điều kiện chuyển owner review trước commit**, với các limitation mục 7 được công bố.

Kết luận này không cho phép tự commit hoặc phát hành. Nếu source/test hoặc snapshot thay đổi sau identity trên, cần kiểm theo delta mới; không tự áp dụng signoff này cho bytes khác. Reviewer chỉ thêm báo cáo/evidence; [preservation.json](codex_ui_v1_1_acceptance_evidence/preservation.json) và [MANIFEST.json](codex_ui_v1_1_acceptance_evidence/MANIFEST.json) ghi hash cuối lượt và việc giữ nguyên mọi file ban đầu.
