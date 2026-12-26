# Giả thuyết và kết luận cuối

`PROVISIONAL_NOT_HUMAN_VALIDATED` · 66 câu giữ kín · hình 12

| | Nội dung | Loại | Kết luận |
|---|---|---|---|
| **H1** | Adaptive có GAS cao hơn G024 | chính | **Chưa đủ bằng chứng** |
| **H2** | G024 có GAS cao hơn C00 | chính | **Chưa đủ bằng chứng** |
| **H3** | Adaptive không kém G024R quá 0,05 GAS và rerank ít hơn | phụ | **Chưa xác lập** |

## H1

+0,068 [+0,011; +0,134], p gốc 0,043, p Holm **0,086**. Luna cho kết quả cùng chiều: +0,071 [+0,008; +0,141].

- Điều kiện p hiệu chỉnh ≤ 0,05 không đạt. CI theo cụm nguồn chứa 0.
- Lợi ích tập trung ở Validation (+0,133). Trên Test chỉ còn +0,013 [−0,006; +0,039].
- **Được viết:** "có tín hiệu cùng chiều ở hai judge, chưa đủ bằng chứng".
- **Không được viết:** "Adaptive tốt hơn", "gần có ý nghĩa thống kê", hoặc "hai cấu hình tương đương".

## H2

−0,004 [−0,044; +0,043], p 0,908. Lợi thế +0,043 trên Dev không lặp lại. G024 vẫn được gọi là Best Fixed vì được chọn theo quy tắc trên Dev, không phải vì đã chứng minh hơn C00.

## H3

Ước lượng −0,003; cận dưới một phía −0,071, thấp hơn biên −0,05.

- Vế rerank ít hơn đạt: 13/66 câu so với 66/66.
- Vế không kém về chất lượng **chưa** đạt.

## Lịch sử giả thuyết

Giả thuyết ban đầu (G007) là "Adaptive bằng cấu hình cố định tốt nhất với chi phí thấp hơn". Sau khi Stage E chọn G024, vốn không rerank, vế chi phí không thể đúng. Ngày 23/12/2026, trước khi có output F1, giả thuyết được thay bằng H1, và ý chi phí chuyển sang H3. Không có tuyên bố nào rằng Adaptive rẻ hơn G024.
