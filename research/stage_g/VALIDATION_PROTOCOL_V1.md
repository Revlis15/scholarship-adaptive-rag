# Validation V001 và Final Test T900: giao thức chờ duyệt · 23/12/2026

**Đã được thay bằng `VALIDATION_PROTOCOL_V2.md`.**

`SL26-RP1-STAGE-G-PROTOCOL-V1` · Validation và Test **đang đóng**. Cỡ mẫu lấy từ tài liệu loại trừ đã khóa; chưa đọc câu hỏi hay kết quả nào của hai tập này.

## 1. Giới hạn quyết định thiết kế

Validation có **30** câu, Test có **36** câu.

| Số câu | Nửa CI95, G024 so với C00 | Chênh lệch phát hiện được, công suất 80 % | Khả năng có ≥ 6 câu khác điểm: G024 − C00 | Khả năng có ≥ 6 câu khác điểm: rerank có chọn lọc |
|---:|---:|---:|---:|---:|
| 30 | ±0,071 | 0,101 | 45 % | 10 % |
| 36 | ±0,065 | 0,092 | 64 % | 20 % |
| 66 (gộp) | ±0,048 | 0,068 | 98 % | 74 % |

Ước lượng từ độ lệch chuẩn trên Dev (Sonnet); cột cuối lấy từ F0, chính sách so với C00. Kiểm định đổi dấu chính xác không thể đạt p ≤ 0,05 khi có dưới 6 câu khác điểm.

**Hệ quả:** hiệu ứng trên Dev là +0,043 (G024) và +0,018 (F0), nhỏ hơn mức phát hiện được. Kết quả dễ xảy ra nhất là **chưa xác lập**, kể cả khi Adaptive tốt hơn thật. Validation chủ yếu kiểm tra hệ thống chạy đúng và không kém rõ rệt.

## 2. Nhánh

C00, G024, Adaptive (nếu qua F1). **Đề xuất thêm G024R:** cần cho H2 và để biết router có hơn luôn rerank không. Tối đa 90 lượt sinh cho 30 câu, vì Adaptive dùng lại prompt giống hệt của G024 hoặc G024R.

## 3. Giả thuyết

| | So sánh | Loại |
|---|---|---|
| H1 | Adaptive > G024 | chính |
| H2 | G024 > C00 | chính |
| H3 | Adaptive không kém G024R quá biên độ, rerank ít hơn | phụ |
| – | Adaptive − C00 | mô tả |

**Đa so sánh:** Holm trên H1 và H2, mức 5 % hai phía, p từ kiểm định đổi dấu. Chỉ nói "tốt hơn" khi p hiệu chỉnh ≤ 0,05, **và** cận dưới CI95 bootstrap > 0 (Sonnet), **và** Sol không phản bác. H3 và phần còn lại không hiệu chỉnh, ghi là phụ.

## 4. Vai trò hai tập

1. **Validation, một lần:** cổng kỹ thuật và cổng an toàn. Không chỉnh ngưỡng, prompt hay tín hiệu theo kết quả.
2. **Final Test, một lần,** cùng mã, sau khi Validation khóa.
3. **Phân tích xác nhận: gộp 66 câu,** định trước, chỉ hợp lệ nếu không đổi gì giữa hai lần. Báo cáo cả kết quả riêng của từng tập. Không dừng sớm vì kết quả đẹp ở Validation.
4. Độ nhạy: bỏ các câu có nguồn dùng chung đã biết (POSTECH giữa Validation và Test; DiscoverNUS giữa Test và Dev).

## 5. Cổng

- **Trước khi mở:** F1 khóa; ngưỡng cuối khóa; parity Dev đạt; hash mã, prompt, model, index, judge khóa; ngân sách duyệt.
- **Kỹ thuật:** đủ câu; đủ điểm hai judge; không lỗi định dạng hay trích dẫn; câu lặp giống token ≥ 9/10; judge đọc đủ. Lỗi hạ tầng được chạy tiếp từ checkpoint, không chạy lại vì chất lượng.
- **An toàn:** CI95 của Adaptive − G024 nằm hẳn dưới 0 ở một judge thì loại Adaptive trước Test và ghi kết quả âm.
- **Báo cáo kèm:** từ chối sai, trả lời câu không có đáp án, ý không căn cứ, độ đúng trích dẫn, tỷ lệ rerank, độ trễ.

## 6. Biên độ non-inferiority

| Căn cứ | Giá trị |
|---|---:|
| Nhiễu khi Sonnet chấm lại (Stage E) | 0,035 |
| Đổi trọn điểm một câu trong 30 | 0,033 |
| Mức lệch cần nêu rõ, đã khóa ở giao thức Stage E | 0,05 |

**Đề xuất 0,05,** một phía 5 %, chỉ cho H3. Nhỏ hơn thì gần bằng nhiễu của phép chấm. Đây là lựa chọn phương pháp, không phải ngưỡng có ý nghĩa đã kiểm chứng với người dùng.

**Công suất thấp:** nếu Adaptive và G024R thật sự bằng nhau, xác suất chứng minh được là khoảng 24 % với 30 câu và 41 % với 66 câu; cần khoảng 205 câu để đạt 80 %. Không đạt thì ghi "chưa chứng minh", không ghi "tương đương".

## 7. Cách chạy

Hai VM ngắn cho mỗi tập. VM 1 nhận câu hỏi **không nhãn**, chạy pipeline thật và ghi tuyến, độ trễ. Máy local dựng prompt và kiểm. VM 2 sinh. Sau đó chấm một đợt trộn mọi nhánh. Cấu hình và danh sách đầu vào chưa được tạo, vì cần mở Validation.

Prompt judge đã khóa có chữ "Dev split". Giữ nguyên để cùng thước đo, và nêu trong giới hạn.
