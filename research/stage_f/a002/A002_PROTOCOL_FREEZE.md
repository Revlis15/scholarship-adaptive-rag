# A002: định tuyến từ khóa/hybrid, giao thức khóa trước khi phát lại · 23/12/2026

`SL26-RP1-A002-REPLAY-V1` · PROVISIONAL_NOT_HUMAN_VALIDATED · 0 USD, không sinh, không chấm mới

**Tình trạng thông tin lúc khóa.** GAS trung bình, theo loại câu và chênh lệch của C00, G002, G003 ở Stage E đã được xem. Chưa ai xem quan hệ giữa tín hiệu dưới đây và điểm từng câu. Vì vậy A002 là **thăm dò**, không phải xác nhận.

| Mục | Giá trị khóa |
|---|---|
| Câu hỏi | Tín hiệu từ khóa không nhãn có chọn được câu nên dùng nhánh hybrid thay vì dense? |
| Nhánh mặc định | C00: dense BGE-M3 |
| Nhánh thay thế, chính | G003: hybrid RRF. Theo matrix V2, đối chứng của A002 là fixed dense và fixed hybrid |
| Nhánh thay thế, phụ | G002: BM25 |
| Tín hiệu chính | `neg_identifier_share` = −(tỷ lệ từ trong câu hỏi có chữ số hoặc viết hoa toàn bộ, từ 2 ký tự). Thấp (nhiều định danh) thì sang nhánh thay thế |
| Tín hiệu phụ, chỉ mô tả | `overlap5` = tỷ lệ trùng giữa 5 đoạn đầu BM25 và dense. Cần chạy cả hai chỉ mục |
| Ngưỡng | phân vị trên tập train, tỷ lệ 0; 0,1; …; 1,0. Không trần ngân sách: BM25 và RRF không cần model neural thêm |
| Fold, mục tiêu, hòa | như F0: 5 fold seed 1103, GAS Sonnet trên 4 fold train, hòa thì ít chuyển nhánh hơn |
| Đối chứng | luôn C00; luôn nhánh thay thế; ngẫu nhiên cùng số lượt mỗi fold, 10.000 lần |
| Thống kê | bootstrap ghép cặp 10.000, seed 1103, percentile, có điều kiện trên tuyến đã học. Không hiệu chỉnh đa so sánh |
| Báo cáo thêm | số câu chuyển nhánh có điểm tăng/giảm (route error); recall tài liệu trong 5 đoạn đầu; trần oracle chọn đúng nhánh từng câu, chỉ mô tả vì dùng nhãn |

**Tương thích dữ liệu** (script tự kiểm, sai thì dừng): C00, G002, G003 cùng 73 câu, cùng generator, prompt, k = 5, trần 4.096, cùng đợt chấm Stage E ở cả hai judge. Khác nhau duy nhất ở truy hồi.

**Quy tắc đưa vào ứng viên Adaptive:** chỉ khi phân tích chính có cận dưới CI95 Sonnet so với luôn C00 > 0 và CI95 Sol không hoàn toàn dưới 0. Không đạt thì loại A002 khỏi ứng viên. Kết quả phụ không được thay phân tích chính.

**Không kết luận:** tương đương, non-inferiority, giảm độ trễ, hiệu quả end-to-end.
