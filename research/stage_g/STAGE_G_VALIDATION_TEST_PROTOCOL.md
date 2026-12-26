# Stage G: giao thức Validation và Final Test (dự thảo) · 23/12/2026

**Đã được thay bằng `VALIDATION_PROTOCOL_V1.md`.** Giữ lại để tra cứu.

Chưa duyệt. Validation và Test **đang đóng**; tài liệu này không đọc nội dung hay kết quả của chúng.

**Điều kiện mở Validation:** Best Fixed đã khóa; chính sách Adaptive đã khóa hoặc được bỏ có ghi lý do; hash mã, prompt, model, index, judge đã khóa; owner duyệt riêng cả việc mở và ngân sách.

1. **Validation, một lần.** So C00, Best Fixed và Adaptive (nếu có). Nếu Best Fixed là C00 thì chỉ còn các cấu hình khác nhau.
2. **Không chỉnh theo Validation.** Ngưỡng, prompt, tín hiệu giữ nguyên. Nếu phải đổi, ghi thành phiên bản mới và Validation không còn độc lập.
3. **Kết quả chính:** GAS Sonnet, chênh lệch ghép cặp so với C00, bootstrap 10.000, seed 1103. Sol là judge độc lập. Các chỉ số khác là phụ.
4. **Final Test, một lần**, sau khi Validation được khóa, cùng mã và cùng phân tích. Không chọn cấu hình bằng Test.
5. **Chấm trong một đợt**, C00 trộn cùng các cấu hình khác để tránh lệch đợt.
6. **Người kiểm:** đề xuất mẫu phân tầng do người chấm để kiểm tra hai judge. Cho tới lúc đó mọi kết quả là PROVISIONAL_NOT_HUMAN_VALIDATED.

**Owner cần chốt sau:** cỡ mẫu và công suất, biên độ non-inferiority, cách xử lý đa so sánh, người chấm, ngân sách.
