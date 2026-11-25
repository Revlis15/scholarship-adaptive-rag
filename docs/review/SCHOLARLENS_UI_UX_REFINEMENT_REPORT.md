# ScholarLens · Phase 9B.3: khảo sát và cải thiện UI/UX (vòng 1, chờ owner nghiệm thu)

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

## 5. Phạm vi chưa làm (cần owner quyết định trước khi làm tiếp)

Khảo sát cho thấy giao diện đã nhất quán, nên vòng 1 chỉ sửa các lỗi nội dung và accessibility thật. Các hướng sau là **thay đổi thiết kế**, cần owner chọn trước, theo nguyên tắc "không thiết kế lại tùy ý":
1. **Nhãn kỹ thuật dưới câu trả lời:** dải nhãn `STAGING · SYNTHETIC_ONLY · TEST_DOUBLE · NON_BENCHMARK`. Đây là yêu cầu gắn nhãn đã được duyệt; có thể gộp thành một badge "Dữ liệu thử nghiệm" kèm chú giải.
2. **Phần chọn chương trình và kỳ tuyển trong Chat:** chiếm nhiều chiều cao ở mobile; có thể thu gọn thành một dòng có thể mở rộng.
3. **Dải "PROTOTYPE HỌC THUẬT ĐỘC LẬP":** dài 3–4 dòng ở mobile; có thể rút gọn câu chữ.
4. **Hai control dưới ô nhập ở 1024 px** (mục 4).

## 6. Nghiệm thu

- **URL local** (khi stack local đang chạy): http://127.0.0.1:3399/ (build synthetic, Chat RAG). Chưa triển khai lên GCP, theo chính sách triển khai của Phase 9B.
- **Owner cần đánh giá:** các ảnh before/after; câu chữ quyền riêng tư (P1); cách trình bày nguồn (P2); nhãn tiếng Việt (P4); và chọn các hướng trong mục 5.
- **Chưa kiểm:** trình duyệt thật trên thiết bị di động, bàn phím ảo trên mobile, trình đọc màn hình thật. Đăng nhập Google thật không áp dụng ở local.
