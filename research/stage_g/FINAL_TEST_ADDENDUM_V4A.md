# Final Test: phụ lục V4a · 24/12/2026

Theo yêu cầu bổ sung của owner. Khóa trước khi sinh câu trả lời Test. PROVISIONAL_NOT_HUMAN_VALIDATED

## 1. Khối lượng chính xác

| | Dự toán cũ (V2) | **Theo V3 đã khóa** |
|---|---:|---:|
| Sinh chính | 108 | **108** = 36 câu × C00, G024, G024R; Adaptive dùng lại |
| Sinh lặp | 10 | **20** = 10 câu đầu × 2 cấu hình sinh (C00; G024/G024R) |
| Tổng lượt sinh | 118 | **128** |

Dự toán 118 (`STAGE_G_BUDGET_V2.md`) tính một cấu hình sinh. V3 mục 9 chia thành hai cấu hình vì system prompt khác nhau, và quy định "mỗi cấu hình lặp 10 câu đầu". Validation đã chạy đúng như vậy: 90 + 20 = 110 lượt. File ngân sách chưa được cập nhật theo; thiết kế lặp không đổi.

**Số lượt chấm không bị ảnh hưởng**, vì output lặp không được chấm:

| | Câu | Sonnet | Luna × 3 |
|---|---:|---:|---:|
| 66 câu × 3 nhánh | 198 | 198 | 594 |
| Câu chấm lặp (7 C00, 7 G024, 6 G024R) | 20 | 20 | 60 |
| **Tối đa** | **218** | **218** | **654** |

Nếu có câu trùng hoàn toàn (câu hỏi, đoạn trích, câu trả lời) thì chỉ chấm một lần; con số thật được ghi khi đóng gói, trước khi chấm.

## 2. Tái lập khi sinh

- Báo cáo riêng từng nhánh. Validation: C00 10/10, G024 4/5, G024R 4/5. Không dùng số gộp 18/20 để đổi kết quả T1 thành đạt.
- Giữ cả output chính và output lặp. **Chỉ output chính** vào đánh giá, không chọn bản tốt hơn.
- Gộp lô động là nguyên nhân giả định, chưa xác minh; không mở thí nghiệm để điều tra.
- Biến động khi sinh là một nguồn bất định thêm mà bootstrap theo câu hỏi chưa tách được.

## 3. Độ trễ

Báo cáo đủ trung bình, trung vị và p95 đo trực tiếp cho cả ba chế độ, không chỉ mức giảm trung bình.
