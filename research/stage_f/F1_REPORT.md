# Stage F1: G024 + rerank và Adaptive · kết quả · 23/12/2026

PROVISIONAL_NOT_HUMAN_VALIDATED · 73 câu Dev · Validation và Test chưa mở

**Kết luận: Adaptive đủ điều kiện vào Validation, nhưng chưa xác lập lợi ích.** Điểm cao hơn G024 ở cả hai judge, nhưng cả hai khoảng tin cậy đều chứa 0. Best Fixed vẫn là G024.

## GAS

| | Sonnet (chính) | Luna (độc lập) |
|---|---:|---:|
| Luôn G024 | 0,510 | 0,464 |
| Luôn G024R | 0,485 | 0,478 |
| **Adaptive, ngoài fold** | **0,532** | **0,500** |
| Ngẫu nhiên cùng tỷ lệ, trung bình [2,5 %; 97,5 %] | 0,500 [0,461; 0,538] | 0,468 [0,430; 0,507] |
| Oracle (dùng nhãn, chỉ mô tả) | 0,608 | 0,582 |

| Chênh lệch, CI95 ghép cặp | Sonnet | Luna |
|---|---:|---:|
| Adaptive − G024 | +0,022 [−0,038; +0,082] | +0,035 [−0,021; +0,095] |
| Adaptive − G024R | +0,047 [−0,015; +0,112] | +0,021 [−0,044; +0,088] |
| G024R − G024 | −0,025 [−0,112; +0,063] | +0,014 [−0,072; +0,101] |

- Adaptive khác G024 ở 20 câu; điểm Sonnet chỉ đổi ở 11 câu (7 tăng, 4 giảm).
- Hai judge trái dấu về G024R. Cấu hình cố định điểm cao nhất là G024 theo Sonnet, G024R theo Luna. Không kết luận rerank luôn có lợi hay có hại.
- Khoảng tin cậy chưa tính bất định khi học ngưỡng và phụ thuộc nguồn (73 câu, 15 cụm tài liệu).

## Ngưỡng và tỷ lệ rerank

| | Rerank |
|---|---:|
| Ngoài fold (dùng cho bảng trên) | 20/73, 27,4 % |
| Chính sách cuối, học lại trên 73 câu, `margin12` < 0,0089153 | 15/73, 20,5 % |

Bốn thứ khác nhau, không thay thế nhau:

1. **Phát lại ngoài fold:** ghép kết quả có sẵn. Đây là ước lượng ở bảng trên.
2. **Chính sách cuối:** GAS 0,532 (Sonnet) và 0,503 (Luna) trên chính dữ liệu học, nên lạc quan. Không dùng làm bằng chứng.
3. **Pipeline thật:** đã chạy BGE-M3, định tuyến và reranker trên VM với ngưỡng F0 (26/73). Ngưỡng cuối chưa chạy trên VM.
4. **Sinh trọn vẹn từ pipeline:** G024R được sinh mới từ prompt có hash trùng với pipeline thật. Câu trả lời G024 lấy lại từ Stage E. Adaptive ghép từ hai nhánh.

Tỷ lệ dưới 50 % không được bảo đảm trên dữ liệu mới.

## Parity và độ trễ

Q5 đạt: 219/219 bản ghi, cosine lệch tối đa 1,5e-7, 99/99 thứ tự R30, tuyến và hash prompt trùng.

| Truy hồi đến đóng gói prompt, 73 câu, giây | Median | p95 | Trung bình |
|---|---:|---:|---:|
| G024 | 0,123 | 0,139 | 0,123 |
| G024R | 15,375 | 16,829 | 15,392 |
| Adaptive, đo thật với ngưỡng F0, 26 câu rerank | 0,129 | 16,728 | 5,617 |
| Adaptive ngoài fold F1, 20 câu (tính từ số đo) | 0,126 | 16,224 | 4,312 |
| Adaptive ngưỡng cuối, 15 câu (tính từ số đo) | 0,124 | 16,132 | 3,274 |

Đây **không phải độ trễ end-to-end**. Phần sinh đo theo lô: 73 câu trong 854,7 giây. Adaptive chậm và tốn hơn G024; nó chỉ rẻ hơn G024R.

## Chất lượng dữ liệu

- Sinh 73 + 10 câu, 0 lỗi, 0 trích dẫn sai nhãn, lặp giống từng token 9/10.
- 166/166 câu mỗi judge. Seal Sonnet `321eed46…`, Luna `48141459…`. Luna không có lượt chấm lại.
- G024 chấm lại lệch Stage E +0,004 theo Sonnet.
- Hai judge cho cùng điểm ở 110/146 câu.
- **Luna dao động nhiều:** chấm lại cùng đầu vào chỉ trùng 14/20, lệch trung bình 0,168; Sonnet 18/20 và 0,050. Cần đọc số Luna thận trọng.
- 30 câu Sol đã chấm trước khi đổi judge được giữ riêng, không dùng.
- Bản tính lại độc lập cho cùng tuyến, cùng ngưỡng; chênh lệch lớn nhất 0,003 do cách lấy mẫu bootstrap.

## Chi phí

Khoảng 0,63 / 0,90 USD theo giá niêm yết, chưa phải hóa đơn. Judge: 0 USD API. VM, đĩa và quyền tạm đã gỡ.
