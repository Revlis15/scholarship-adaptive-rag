# A002: kết quả phát lại offline · 23/12/2026

PROVISIONAL_NOT_HUMAN_VALIDATED · thăm dò · 0 USD · giao thức khóa trước khi chạy (`SHA256SUMS_A002_FREEZE.txt`)

**Kết luận:** không có bằng chứng tín hiệu từ khóa giúp chọn câu nên dùng BM25 hoặc hybrid. **A002 không vào ứng viên Adaptive.**

| Phân tích | Câu chuyển nhánh | ΔGAS so với luôn C00, Sonnet [CI95] | Sol [CI95] | Tăng / giảm |
|---|---:|---|---|---|
| **Chính:** định danh → hybrid (G003) | 6/73 | −0,0103 [−0,0308; 0] | −0,0103 [−0,0308; 0] | 0 / 1 |
| Phụ: định danh → BM25 (G002) | 13/73 | −0,0205 [−0,0616; +0,0171] | −0,0205 [−0,0582; +0,0137] | 1 / 4 (Sol 1 / 5) |
| Mô tả: `overlap5` → hybrid hoặc BM25 | 0/73 | 0 | 0 | – |

- Ở 4/5 fold, quy tắc học được là không bao giờ chuyển nhánh.
- Recall tài liệu trong 5 đoạn đầu: C00 0,799; hybrid 0,662; chính sách 0,772.
- Trần oracle (dùng nhãn, chỉ mô tả) là 0,526 so với 0,463 của C00. Tức là có câu hybrid tốt hơn, nhưng tín hiệu này không nhận ra chúng.

**Kiểm lại độc lập** (`recheck_a002.py`, không dùng mã router): 73 tuyến, chênh lệch và CI khớp; không fold nào có ngưỡng khác cho lợi ích train cao hơn.

**Điểm chưa rõ trong giao thức.** Câu "có chữ số hoặc viết hoa toàn bộ, từ 2 ký tự" đọc được hai cách. Mã đã khóa chỉ áp "từ 2 ký tự" cho từ viết hoa. Cách đọc còn lại, tính sau khi có kết quả: 9 câu chuyển nhánh, −0,0205 (Sonnet) và −0,0171 (Sol). Kết luận không đổi.

**Không kết luận** hybrid hay BM25 vô ích với corpus khác, và không kết luận về độ trễ.
