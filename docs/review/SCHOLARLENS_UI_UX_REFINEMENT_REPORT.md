# ScholarLens · Phase 9B.3: khảo sát và cải thiện UI/UX (vòng 1 và vòng 2, chờ owner nghiệm thu)

25/11/2026 · commit `3eee18b` (UI) và `0a12ec1` (hiển thị link sâu).

## 1. Phương pháp

- **Đối tượng khảo sát:** build synthetic local (`DEV-SYNTHETIC-1`, manifest synthetic OWNER_APPROVED), Chat chạy `CHAT_PROVIDER=rag` qua FastAPI và PostgreSQL local. Không dùng dữ liệu HUST và không gọi LLM thật.
- **Công cụ:** `web/tests/ui-survey.mjs` (puppeteer và axe-core, cài ngoài dự án theo quy ước của `r3.browser.mjs`).
- **Phạm vi:** 9 trạng thái × 6 viewport (360, 390, 768, 1024, 1440, 1920 px) = 54 lần chụp.
  - Trạng thái: Khám phá (guest), Khám phá rỗng, Chi tiết, Chat rỗng, Chat có ANSWER, Chat ABSTAIN, Chat lỗi 429, Khám phá và Chat khi đã đăng nhập.
- **Chỉ số mỗi lần chụp:**
  - tràn ngang;
  - target dưới 24 px (WCAG 2.5.8);
  - target dưới 44 px trên màn cảm ứng;
  - **focus bị che hoàn toàn** (WCAG 2.4.11 AA: focus từng control trong `<main>`, đo xem có nằm trọn dưới ô nhập, thanh điều hướng dưới hay thanh trên không);
  - axe (WCAG 2.0/2.1/2.2 A, AA);
  - lỗi trang.

  Với viewport dưới 768 px, script chụp thêm khung nhìn thật ở cuối trang, vì ảnh `fullPage` vẽ phần tử `fixed` ở sai vị trí.
- **Kết quả đầy đủ:**
  - 222 file trong `D:\VSC\ScholarLens-Archive\phase9b-ui-survey\`;
  - bộ gọn trong `docs/review/phase9b_ui_evidence/` (3 cặp ảnh before/after, JSON khảo sát).

## 2. Kết quả trước khi sửa

Bố cục tốt: 0 tràn ngang, 0 target dưới 24 px, 0 vi phạm axe, 0 lỗi trang ở cả 54 lần chụp. Các vấn đề tìm được khi xem ảnh và đo thêm:

| # | Vấn đề | Mức độ |
|---|---|---|
| P1 | Ở chế độ RAG, dòng hướng dẫn của ô nhập và mục Quyền riêng tư trong Trợ giúp ghi *"Câu hỏi được gửi tới Google Gemini"*, sai với luồng thật (máy chủ ScholarLens; mã chương trình không được gửi đi) | **Cao**: thông tin quyền riêng tư không đúng |
| P2 | Nguồn trích dẫn hiện chuỗi locator thô (`/html[1]/body[1]/p[6], HTML …`), tới 14 vị trí mỗi nguồn và chiếm nửa màn hình mobile | Trung bình: metadata kỹ thuật lộ ra người dùng |
| P3 | 19 trường hợp **focus bị che hoàn toàn** ở mobile và Chat: thanh điều hướng dưới, ô nhập dính đáy và thanh trên che control đang được focus (link Khám phá, Chi tiết, nút trích dẫn, nút Thử lại) | Trung bình: lỗi WCAG 2.4.11 AA có sẵn từ trước |
| P4 | Nhãn trạng thái nguồn trộn tiếng Việt ("Có trong nguồn") với mã (`NOT_FOUND`, `PARTIAL`, `MISSING`…) | Thấp |
| P5 | Mở link sâu (`#/explore`, `#/detail`) làm màn Chat mặc định nháy lên rồi bị thay; CLS 0,0825 | Trung bình: xử lý ở Phase 9B.4 |

## 3. Thay đổi (vòng 1)

| Vấn đề | Thay đổi |
|---|---|
| P1 | `chatBackend()` xác định backend (rag, synthetic, gemini, r3). Ô nhập, Trợ giúp và Quyền riêng tư mô tả đúng luồng của từng backend. Với RAG: "gửi tới máy chủ ScholarLens… tối đa sáu lượt trước… mã chương trình không được gửi kèm" |
| P2 | Mỗi nguồn hiện tên tài liệu và "N vị trí trong tài liệu". Locator chi tiết vẫn có trong drawer trích dẫn (bấm E1, E2) |
| P3 | `scroll-padding` theo vùng bị che: mobile (thanh trên 64 px, thanh dưới 84 px) và Chat (ô nhập) |
| P4 | Nhãn tiếng Việt: Một phần, Thiếu tài liệu, Chưa thấy trong nguồn, Không áp dụng, Chưa thu thập, Tham khảo lịch sử. Chú giải trong Trợ giúp giữ mã gốc trong ngoặc để còn truy vết |
| P5 | Script inline gắn route từ hash trước lần vẽ đầu; `<main>` được ẩn cho tới khi app mount. Chi tiết trong báo cáo hiệu năng |

## 4. Kết quả sau khi sửa (cùng build, cùng dữ liệu, cùng 54 lần chụp)

| Chỉ số | Trước | Sau |
|---|---|---|
| Tràn ngang / target < 24 px / lỗi trang | 0 / 0 / 0 | 0 / 0 / 0 |
| Focus bị che hoàn toàn (2.4.11) | **19** (đo trên bản đã có P1, P2, P4 nhưng chưa có `scroll-padding`) | **0** |
| Vi phạm axe | 0 | 2 nút (`target-size`, chỉ ở 1024×768, trang Chat có câu trả lời): nút "Sao chép" và "···" nằm một phần dưới ô nhập dính đáy **khi trang đang ở đầu**. Lỗi phụ thuộc vị trí cuộn; xuất hiện vì danh sách nguồn ngắn đi khiến hai nút lên trúng vùng ô nhập. Khi focus hoặc cuộn tới, hai nút không bị che (chỉ số 2.4.11 bằng 0). Trước đó hai nút nằm dưới màn hình nên axe không gặp. Ghi nhận là **cần kiểm thủ công**; chưa sửa thêm, vì giải pháp (đổi hành vi dính đáy của ô nhập) là thay đổi thiết kế |
| Ảnh before/after | `phase9b_ui_evidence/before-*.png`, `after-*.png` | |

Regression sau khi sửa: unit web 198, typecheck, build HUST, e2e HUST 57 pass. Có 2 test mới (`chatBackend`; nhãn trạng thái không được là mã).

## 5. Phạm vi chưa làm sau vòng 1 (owner đã chọn làm cả bốn hướng; xem §7)

Khảo sát cho thấy giao diện đã nhất quán, nên vòng 1 chỉ sửa các lỗi nội dung và accessibility thật. Các hướng sau là **thay đổi thiết kế**, cần owner chọn trước, theo nguyên tắc "không thiết kế lại tùy ý":
1. **Nhãn kỹ thuật dưới câu trả lời:** dải nhãn `STAGING · SYNTHETIC_ONLY · TEST_DOUBLE · NON_BENCHMARK`. Đây là yêu cầu gắn nhãn đã được duyệt; có thể gộp thành một badge "Dữ liệu thử nghiệm" kèm chú giải.
2. **Phần chọn chương trình và kỳ tuyển trong Chat:** chiếm nhiều chiều cao ở mobile; có thể thu gọn thành một dòng có thể mở rộng.
3. **Dải "PROTOTYPE HỌC THUẬT ĐỘC LẬP":** dài 3–4 dòng ở mobile; có thể rút gọn câu chữ.
4. **Hai control dưới ô nhập ở 1024 px** (mục 4).

## 6. Nghiệm thu

- **URL local** (khi stack local đang chạy): http://127.0.0.1:3399/ (build synthetic, Chat RAG). Chưa triển khai lên GCP, theo chính sách triển khai của Phase 9B.
- **Owner cần đánh giá:** các ảnh before/after; câu chữ quyền riêng tư (P1); cách trình bày nguồn (P2); nhãn tiếng Việt (P4); và chọn các hướng trong mục 5.
- **Chưa kiểm:** trình duyệt thật trên thiết bị di động, bàn phím ảo trên mobile, trình đọc màn hình thật. Đăng nhập Google thật không áp dụng ở local.

## 7. Vòng 2 (26/11/2026, commit `1af7469`)

Owner chọn làm cả bốn hướng ở §5, cộng một vòng rà soát tổng thể (A5).

### 7.1 Thay đổi

| # | Thay đổi | Ghi chú kiểm chứng |
|---|---|---|
| A1 | Dải nhãn `STAGING · SYNTHETIC_ONLY · TEST_DOUBLE · NON_BENCHMARK` dưới câu trả lời và nhãn `SYNTHETIC` trên từng nguồn được gộp thành **một badge "Chế độ thử nghiệm"** cạnh trạng thái câu trả lời. Bấm, chạm hoặc Enter/Space (phần tử `<details>` gốc) mở chú giải: câu tóm tắt và từng nhãn kèm mã gốc và nghĩa tiếng Việt. Chú giải mở trong dòng chảy của câu trả lời, không che trích dẫn | Badge chỉ hiện khi câu trả lời có `SYNTHETIC_ONLY` hoặc `TEST_DOUBLE`. Bản HUST thông thường (không có hai nhãn này) không có badge. Drawer trích dẫn vẫn giữ đủ nhãn và provenance |
| A2 | Phạm vi câu hỏi thành **một dòng**: "Phạm vi · Tất cả chương trình" (mặc định) hoặc "Phạm vi · tên chương trình · kỳ tuyển", kèm nút "Chọn chương trình"/"Đổi" và "Bỏ". Mở ra mới hiện hai ô chọn | **Backend thật:** `rag-provider.mjs` chỉ gửi `{query, history}`, nên RAG **không** lọc theo chương trình. Giao diện ghi đúng điều này ("· chỉ để chỉ nơi đọc"; ghi chú khi mở; dòng phạm vi của lượt; câu ở trang Chi tiết). Chỉ Gemini và synthetic-double nhận ngữ cảnh chương trình, và giao diện chỉ nói "gửi kèm" với hai backend này. Trước đây trang Chi tiết và dòng phạm vi của lượt nói "gửi kèm mã chương trình để AI biết ngữ cảnh" cả khi backend là RAG, **sai với luồng thật** |
| A2 | Handoff từ Chi tiết sang Chat: dòng phạm vi điền sẵn chương trình và kỳ tuyển, không gửi câu hỏi | Khảo sát `detail-to-chat`: 6/6 viewport có phạm vi đúng, 0 lượt được gửi, hash `#/chat?p=…&c=…` giữ ngữ cảnh. Gợi ý cần chương trình (chế độ r3) tự mở ô chọn |
| A3 | Dải thông báo còn một dòng: "**ScholarLens** — Đồ án nghiên cứu độc lập. Không phải kênh thông tin chính thức của HUST.", kèm nhãn "Dữ liệu thử nghiệm" (chỉ ở bản synthetic) và liên kết "Giới thiệu". Phần giải thích (nguồn dữ liệu, backend Chat) chuyển vào Trợ giúp, mục **Giới thiệu** ở đầu | Màn quản trị giữ dòng snapshot riêng. Trạng thái dữ liệu chưa công bố vẫn hiện ngay trong Khám phá và Chat |
| A4 | Chat đã bắt đầu là **một khung**: header, dòng phạm vi, vùng hội thoại cuộn riêng, ô nhập ở đáy vùng nội dung. Ô nhập không còn `position: sticky` đè lên hội thoại. Trên mobile khung kết thúc phía trên thanh điều hướng dưới. Viewport `interactive-widget=resizes-content`: khi bàn phím ảo mở, khung co lại và thanh điều hướng dưới tạm ẩn (màn cảm ứng). Ở chiều cao rất thấp: ẩn bớt chú thích phụ, vùng nội dung cuộn như một khối | Hết hẳn lỗi `target-size` ở 1024×768 và các control bị che (bảng 7.2) |
| A5 | Câu chữ quyền riêng tư theo **nhãn LLM thật của đường RAG** (`SARAG_RAG_GENERATION_LABEL`): test double (không gửi ra ngoài); Gemini/OpenAI (máy chủ gửi câu hỏi, các lượt trước và đoạn trích tới nhà cung cấp); không rõ (nói "có thể gửi"). Liên kết "Quyền riêng tư" có ở mọi backend và mở thẳng mục Quyền riêng tư. Trong lúc chờ: hiện câu hỏi đang được trả lời cùng chỉ báo ba chấm (tắt chuyển động khi người dùng chọn giảm chuyển động). Placeholder ngắn hơn; mobile ẩn gợi ý phím Enter; dòng phạm vi một hàng trên mobile | Unit test mới: câu chữ theo từng nhãn; không bao giờ nói "không gửi ra ngoài" khi nhãn không rõ |

### 7.2 Kiểm chứng: cùng công cụ, cùng dữ liệu; vòng 1 (`66406d1`) so với vòng 2 (`1af7469`)

`web/tests/ui-survey.mjs` được mở rộng. Ngoài các chỉ số cũ, công cụ đo **control bị che** (hit-test tâm control) ở đầu, giữa, cuối của mọi vùng cuộn và sau khi focus từng control. Thêm các trạng thái: badge mở, phạm vi mở, handoff Chi tiết → Chat, và 4 viewport thấp (360×420, 390×460, 768×600, 1024×560) mô phỏng bàn phím ảo. Tổng 76 lần chụp.

| Chỉ số | Vòng 1 | Vòng 2 |
|---|---|---|
| Control bị che (mọi vị trí cuộn và khi focus) | **49** (29 ở viewport thường, 20 ở viewport thấp) | **0** |
| Vi phạm axe | **6** (`target-size`, 2 nút × 3 trạng thái, 1024×768) | **0** |
| Focus bị che hoàn toàn (2.4.11) | 1 (360×420) | **0** |
| Ô nhập nằm ngoài màn hình | 0 | 0 |
| Tràn ngang / target < 24 px / lỗi trang | 0 / 0 / 0 | 0 / 0 / 0 |
| Chiều cao trang Chat có câu trả lời, 390 px | 1.351 px (cả trang cuộn) | 844 px (chỉ hội thoại cuộn) |

Vòng 1 có 12 lần chụp lỗi ở hai trạng thái mới (badge và nút phạm vi chưa tồn tại). Đó là chức năng mới, không phải hồi quy.

**Ảnh before/after** (`docs/review/phase9b_ui_evidence/round2/`):
- các cặp: Chat có câu trả lời 1024 và 390, Chat trống 390, Chi tiết 390, handoff Chi tiết → Chat 390, Chat ở 390×460;
- thêm ảnh badge mở và phạm vi mở;
- JSON đầy đủ: `r1-baseline.json`, `r2-final.json`;
- toàn bộ ảnh khảo sát: `D:\VSC\ScholarLens-Archive\phase9b-ui-survey-r2\`.

**Regression:**
- web: unit 200 pass; `tsc` sạch; build HUST đạt; e2e 57 pass, 1 skip;
- harness chức năng RAG local 31/31;
- pytest 434 pass, 9 skip (các test cần URL quản trị DB test);
- hygiene 0;
- đăng nhập Google trên server local vẫn chuyển thẳng tới `accounts.google.com` với PKCE S256 và `state`.

### 7.3 Owner cần nghiệm thu

- Cách gộp nhãn (badge vàng "Chế độ thử nghiệm") và nội dung chú giải.
- Dòng phạm vi, nhất là câu "· chỉ để chỉ nơi đọc" khi backend là RAG.
- Dải thông báo một dòng và mục Giới thiệu trong Trợ giúp.
- Bố cục khung Chat trên máy thật, nhất là bàn phím ảo iOS Safari (không hỗ trợ `interactive-widget`; trình duyệt tự cuộn tới ô nhập).
- Màn hình rất thấp (dưới 520 px, ví dụ bàn phím mở trên điện thoại nhỏ): nút "Lịch sử" và "+ Chat mới" tạm ẩn cho tới khi đóng bàn phím.

**Chưa kiểm:**
- thiết bị di động thật, bàn phím ảo thật, trình đọc màn hình thật;
- `web/tests/r3.browser.mjs` (bộ kiểm trình duyệt cũ): đã sửa câu chữ mong đợi nhưng không chạy lại.

**URL local:** http://127.0.0.1:3399/ khi stack local đang chạy (build synthetic, Chat RAG qua FastAPI và PostgreSQL local, LLM test double).
