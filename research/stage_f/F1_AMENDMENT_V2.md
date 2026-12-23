# F1: bổ sung V2, khóa trước mọi output · 23/12/2026

Owner duyệt F1, trần 0,90 USD, và yêu cầu đo độ trễ công bằng. `F1_PROTOCOL.md` giữ nguyên, trừ các mục sau.

| Mục | V1 | V2 |
|---|---|---|
| Thứ tự trên VM | sinh rồi đo | **parity và độ trễ trước, sinh sau**. Parity lệch thì không sinh |
| Độ trễ | Adaptive 73 câu, luôn rerank 10 câu | **G024, G024R, Adaptive trên cùng 73 câu**, tuần tự, xoay vòng thứ tự theo câu; bỏ 3 lượt khởi động; median, p95, n |
| Cổng parity | 5 đoạn dense, cosine ≤ 1e-4, tuyến, 5 đoạn R30 | như cũ, **thêm** hash prompt sau đóng gói của từng nhánh. Dung sai không đổi |
| Báo cáo thêm, không phải cổng | – | thứ tự đủ 50 đoạn dense và 30 đoạn rerank, chênh lệch điểm lớn nhất |
| Hết giờ khi đang đo | – | giữ 20 phút cho phần sinh; độ trễ chỉ tính trên câu đo đủ cả ba cấu hình. Parity chưa đủ 73 câu thì ghi là chưa hoàn tất |

Ngưỡng dùng khi đo là ngưỡng ngoài fold của F0 (26/73 câu rerank), chỉ để kiểm parity và độ trễ. Không phải ngưỡng cuối của F1.

Hạn mức: dừng mềm 72 phút, xóa cứng 75 phút. Tối đa khoảng 0,87 USD theo giá niêm yết.

Quy tắc quyết định, tín hiệu, fold, ngân sách rerank, cách chấm và thống kê: không đổi.
