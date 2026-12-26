# Sổ sai lệch giao thức Stage G

Lập ngày 24/12/2026, **trước khi mở Final Test**. PROVISIONAL_NOT_HUMAN_VALIDATED

## D1. Cổng lặp T1 ở Validation không đạt

| | |
|---|---|
| Giao thức | V3: ≥ 9/10 câu lặp giống từng token ở từng cấu hình sinh. Test chỉ mở khi Validation đạt T1–T5 |
| Thực tế | C00 10/10. G024/G024R **8/10: FAIL** |
| Quyết định | Owner chấp nhận sai lệch ngày 24/12/2026 và cho mở Test |
| Thời điểm | **Sau** khi thấy kết quả kỹ thuật; **trước** khi chấm, tính GAS hoặc mở nhãn nhánh |
| Giữ nguyên | Kết quả FAIL; ngưỡng 9/10; mọi output Validation. Không sinh lại |
| Áp dụng ở Test | Vẫn đo cùng cách, cùng ngưỡng 9/10, ghi đạt hay không đạt, nhưng **không chặn**. Đủ câu và T2–T5 vẫn bắt buộc |
| Nguyên nhân | Chưa xác định. Gộp lô động của vLLM chỉ là giả thuyết |
| Ảnh hưởng | Mỗi câu trả lời là một lần sinh có nhiễu; CI theo câu hỏi không tách riêng nhiễu này |

Phân tích gộp vẫn là phân tích định trước, nhưng được thực hiện **với một sai lệch tại cổng lặp**. Không được mô tả là tuân thủ hoàn toàn giao thức ban đầu.

## Ghi nhận khác, không phải sai lệch của thiết kế xác nhận

| ID | Nội dung | Xử lý |
|---|---|---|
| N1 | `STAGE_F_READINESS.md` bị thêm một đoạn trạng thái sau khi khóa F0 | Khôi phục bản gốc đúng hash; giữ bản sửa ở `integrity/` |
| N2 | `analyze_g.py dev_dependence` hỏng khi đổi tên judge sang Luna | Sửa trong `analyze_g3.py`, trước khi mở Validation |
| N3 | Judge độc lập đổi Sol sang Luna trước khi mở điểm F1; Luna chấm ba lượt, khóa trước khi mở Validation | Đã ghi ở `LUNA_AMENDMENT.md` và V3 mục 4a |
