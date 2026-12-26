# F0: phát lại rerank có chọn lọc, giao thức khóa trước · 23/12/2026

`SL26-RP1-F0-REPLAY-V1` · PROVISIONAL_NOT_HUMAN_VALIDATED · 0 USD, không sinh, không chấm mới

Khóa khi chưa có điểm Stage E nào. Điểm Stage D của C00 và C01 đã được xem, nên F0 là **thăm dò**, không phải xác nhận. Chỉ chạy sau khi Best Fixed được khóa (`scripts/f0_replay.py` tự kiểm).

| Mục | Giá trị khóa |
|---|---|
| Lựa chọn mỗi câu | C00 (dense) hoặc C01 (dense + R30) |
| Tín hiệu chính | `margin12` = cosine hạng 1 − hạng 2; thấp thì rerank |
| Tín hiệu phụ, chỉ mô tả | `margin15`, `top1`, `docs5`. Không chọn tín hiệu theo kết quả |
| Ngưỡng | phân vị trên tập train, tỷ lệ 0; 0,1; …; 1,0 |
| Ngân sách rerank | tối đa 50% câu trong tập train (chính). Không giới hạn: phân tích phụ |
| Fold | 5 fold, xáo ID đã sắp xếp bằng `Random(1103)`, vị trí mod 5 |
| Mục tiêu | GAS Sonnet trung bình trên 4 fold train |
| Hòa | ít rerank hơn |
| Đánh giá | GAS out-of-fold; Sol chấm trên cùng tuyến đã học từ Sonnet |
| Đối chứng | luôn C00; luôn C01; ngẫu nhiên cùng số lượt rerank mỗi fold, 10.000 lần, seed 1103; Best Fixed nếu tương thích |
| Khoảng tin cậy | bootstrap ghép cặp 10.000, seed 1103, percentile; có điều kiện trên tuyến đã học |
| Báo cáo | GAS, CI, tỷ lệ rerank, số câu tăng/giảm, chi phí ước tính |

**Lệch đợt chấm.** Điểm chính: C00 đợt Stage C, C01 đợt Stage D, như phân tích Stage D đã khóa. Phân tích độ nhạy: C00 chấm lại ở Stage E. Nếu hai cách cho kết luận khác nhau thì ghi chưa xác lập. So với Best Fixed khác C00 chỉ để mô tả, vì C01 không được chấm trong đợt Stage E.

**Chi phí tính toán ước tính:** tỷ lệ rerank × 19,8 s mỗi câu (R30 trên CPU 8 vCPU, B-R2). Đây là số tham khảo từ host khác, không phải độ trễ đo được của Adaptive.

**Không được kết luận:** non-inferiority (chưa có biên độ duyệt trước), giảm độ trễ thực tế, hoặc Adaptive RAG đã triển khai end-to-end.
