# Tóm tắt phân tích thống kê

Trạng thái: `PROVISIONAL_NOT_HUMAN_VALIDATED` · bảng sinh từ `EXPERIMENT_RESULTS_MASTER.csv`

## 1. Cách tính

- **Đơn vị:** câu hỏi, ghép cặp giữa hai cấu hình.
- **CI95:** bootstrap ghép cặp 10.000 lần, seed 1103, phương pháp phân vị.
- **p:** kiểm định đổi dấu (sign-flip) hai phía trên các câu có điểm khác nhau. Liệt kê đủ khi có tối đa 20 câu, ngẫu nhiên 10.000 lần khi nhiều hơn.
- **Đa so sánh:** Holm cho H1 và H2. Các so sánh trên Dev **không** hiệu chỉnh, trừ họ tiền xử lý.
- **Điều kiện nói "tốt hơn" (khóa trước):** p Holm ≤ 0,05, cận dưới CI95 Sonnet > 0, và cận trên CI95 Luna ≥ 0.
- **H3:** cận dưới một phía 95 % của Sonnet phải lớn hơn −0,05, chênh lệch Luna lớn hơn −0,05, và tỷ lệ rerank dưới 100 %.
- **Judge:** Sonnet là chính. Luna dùng trung vị ba lượt, là kiểm tra độc lập. Không gộp điểm hai judge.

## 2. Phân tích xác nhận, 66 câu giữ kín

| Giả thuyết | Judge | Δ [CI95 theo câu] | CI95 theo cụm nguồn | Cận dưới một phía | p gốc | p Holm | Tăng / giảm / không đổi |
|---|---|---|---|---:|---:|---:|---|
| H1: ADAPTIVE trừ G024 | Sonnet | +0,068 [+0,011; +0,134] | [−0,008; +0,165] | +0,019 | 0,043 | 0,086 | 7 / 2 / 57 |
| H1: ADAPTIVE trừ G024 | Luna | +0,071 [+0,008; +0,141] | [−0,013; +0,175] | +0,018 | 0,047 | – | 7 / 1 / 58 |
| H2: G024 trừ C00 | Sonnet | −0,004 [−0,044; +0,043] | [−0,047; +0,047] | −0,039 | 0,908 | 0,908 | 4 / 6 / 56 |
| H2: G024 trừ C00 | Luna | 0,000 [−0,049; +0,045] | [−0,049; +0,046] | −0,041 | 1,000 | – | 6 / 6 / 54 |
| H3: ADAPTIVE trừ G024R | Sonnet | −0,003 [−0,085; +0,079] | [−0,083; +0,073] | −0,071 | 0,956 | – | 8 / 9 / 49 |
| H3: ADAPTIVE trừ G024R | Luna | −0,001 [−0,080; +0,076] | [−0,080; +0,079] | −0,065 | 1,000 | – | 5 / 6 / 55 |

p của Luna chỉ mô tả; quy tắc quyết định dùng p của Sonnet.

**Đọc kết quả**

- **H1:** CI theo câu nằm trên 0, nhưng p sau hiệu chỉnh là 0,086, và CI theo cụm nguồn chứa 0. Không đủ điều kiện để nói Adaptive tốt hơn.
- **H2:** ước lượng gần 0. Lợi thế trên Dev (+0,043) không lặp lại.
- **H3:** cận dưới −0,071 thấp hơn biên −0,05. Chưa xác lập không kém.
- Không kết quả nào chứng minh hai cấu hình tương đương.

## 3. Độ nhạy

| Phân tích | H1 | H2 | H3 |
|---|---|---|---|
| Chính thức | chưa xác lập | chưa xác lập | chưa xác lập |
| Luna chỉ lượt đầu; Luna trung bình ba lượt | không đổi | không đổi | không đổi |
| Bỏ 4 câu dùng chung nguồn POSTECH hoặc DiscoverNUS (62 câu) | +0,072 [+0,012; +0,143], Holm 0,086 | −0,008 | cận dưới −0,078 |
| Theo 48 cụm nguồn | CI chứa 0 | CI chứa 0 | cận dưới −0,069 |

## 4. Độ mạnh của thiết kế

- 66 câu, 48 cụm nguồn. Mẫu này chỉ phát hiện được chênh lệch khoảng 0,07 GAS.
- H1 dựa trên 9 câu có điểm khác nhau (7 tăng, 2 giảm). Một hai câu đổi điểm có thể đổi p.
- Trên Dev, 73 câu nối thành 15 cụm nguồn, cụm lớn nhất 17 câu. CI theo câu trên Dev vì vậy có thể hẹp hơn thực tế.
- Biến động khi sinh và khi chấm không nằm trong CI.

## 5. Quan sát sau khi mở nhãn

Ở 13 câu được chọn rerank, GAS Sonnet tăng trung bình 0,345; ở 53 câu còn lại, luôn rerank chỉ đổi +0,004. Đây là quan sát hậu nghiệm trên 13 câu, không phải kiểm định.
