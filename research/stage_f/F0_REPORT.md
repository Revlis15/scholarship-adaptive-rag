# F0: phát lại rerank có chọn lọc · 23/12/2026

PROVISIONAL_NOT_HUMAN_VALIDATED · thăm dò, offline, 0 USD, không sinh, không chấm mới

**Chưa xác lập rằng rerank có chọn lọc tốt hơn luôn dùng C00 hay luôn rerank (C01).** Đây là phát lại trên điểm có sẵn, không phải Adaptive RAG đã triển khai, và không đo độ trễ.

## Kết quả chính (margin12, tối đa 50% câu rerank, out-of-fold)

Rerank 26/73 câu (35,6%). Ước tính 7,1 s rerank mỗi câu, so với 19,8 s nếu luôn rerank (số tham khảo từ host khác, không phải độ trễ đo được).

| Judge | Chính sách | Luôn C00 | Luôn C01 | Δ so C00 [CI95] | Tăng / giảm | Δ so C01 [CI95] | Tăng / giảm | Ngẫu nhiên cùng số lượt [95%] | Lượt ngẫu nhiên ≥ chính sách |
|---|---:|---:|---:|---|---:|---|---:|---|---:|
| Sonnet | 0,4737 | 0,4555 | 0,5014 | +0,0183 [−0,0240; +0,0651] | 4 / 4 | −0,0276 [−0,0942; +0,0383] | 7 / 11 | 0,4477 [0,4161; 0,4800] | 6,3% |
| Sol | 0,4612 | 0,4326 | 0,4540 | +0,0285 [−0,0297; +0,0913] | 5 / 4 | +0,0072 [−0,0606; +0,0757] | 10 / 9 | 0,4170 [0,3787; 0,4563] | 1,3% |

Ngưỡng học từ GAS Sonnet của 4 fold train; Sol chỉ đánh giá trên cùng tuyến.

## Mọi phân tích đã khóa

| Phân tích | Tỷ lệ rerank | s/câu ước tính | Δ so C00, Sonnet | Δ so C00, Sol | Δ so C01, Sonnet | Δ so C01, Sol |
|---|---:|---:|---|---|---|---|
| **Chính: margin12, ngân sách 50%** | 35,6% | 7,1 | +0,0183 [−0,0240; +0,0651] | +0,0285 [−0,0297; +0,0913] | −0,0276 [−0,0942; +0,0383] | +0,0072 [−0,0606; +0,0757] |
| Độ nhạy: C00 chấm ở Stage E | 31,5% | 6,2 | +0,0103 [−0,0377; +0,0616] | +0,0285 [−0,0297; +0,0913] | −0,0282 [−0,0927; +0,0357] | +0,0109 [−0,0582; +0,0807] |
| Phụ: margin12, không giới hạn | 67,1% | 13,3 | +0,0750 [+0,0137; +0,1420] | +0,0765 [+0,0046; +0,1507] | +0,0291 [−0,0097; +0,0776] | +0,0551 [+0,0086; +0,1113] |
| Mô tả: margin15 | 46,6% | 9,2 | +0,0876 [+0,0377; +0,1447] | +0,0822 [+0,0171; +0,1507] | +0,0417 [−0,0120; +0,0987] | +0,0608 [+0,0009; +0,1239] |
| Mô tả: top1 | 30,1% | 6,0 | +0,0274 [−0,0240; +0,0822] | +0,0171 [−0,0342; +0,0719] | −0,0185 [−0,0771; +0,0414] | −0,0042 [−0,0801; +0,0723] |
| Mô tả: docs5 | 38,4% | 7,6 | +0,0000 [−0,0445; +0,0445] | −0,0103 [−0,0651; +0,0445] | −0,0459 [−0,1121; +0,0209] | −0,0316 [−0,1062; +0,0435] |

- **Lệch đợt chấm:** thay C00 Stage C bằng C00 Stage E cho cùng kết luận; 70/73 tuyến không đổi.
- `margin15` và phương án không giới hạn ngân sách có CI so với C00 trên 0 ở cả hai judge. Chúng được khóa là phân tích phụ, là các biến thể trong số nhiều lần thử không hiệu chỉnh, nên chỉ là **giả thuyết** cho lần kiểm tra sau. Không thay tín hiệu chính theo kết quả này.
- `docs5` không cho lợi ích.

## So với Best Fixed (G024)

Không so sánh suy luận: G024 dùng prompt khác và C01 không được chấm trong đợt Stage E. Chỉ để tham khảo, GAS G024 là 0,5060 (Sonnet) và 0,4489 (Sol). G024 với context C01 chưa từng chạy, nên không suy ra được tổ hợp này.

## Giới hạn

- 73 câu Dev; điểm C00 và C01 của Stage D đã được xem trước khi khóa F0.
- Khoảng tin cậy có điều kiện trên tuyến đã học, chưa tính độ bất định của bước học ngưỡng.
- Không kết luận non-inferiority, giảm độ trễ hay hiệu quả end-to-end.

## Kiểm tra

Chạy sau khi khóa Best Fixed (`stage_e/STAGE_E_RESEARCH_FREEZE.sha256`, 452234bb…). Tính lại độc lập fold, 73 tuyến và bốn khoảng tin cậy chính: khớp, sai lệch tối đa 1e-17.
