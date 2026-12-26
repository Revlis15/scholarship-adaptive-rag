# Quyết định chọn generator RP1

Giữ **G010B, Qwen3-8B BF16** làm mặc định vận hành cho bước chuẩn bị Stage D. Revision b968826d9c46dd6066d109eabc6255188de91218. Không tuyên bố B là model tốt nhất. Chưa chọn Best Fixed RAG.

Quyết định áp dụng DECISIONS.md, SHA-256 0326b64b3ff1a742786930bf0ab5fd933f31429a6f5abd89c2ad392945bf7fe8, lập trước khi chấm Sol Dev và xem điểm. Mỗi arm có đủ 73 điểm của từng judge. J000 không ghi nhận generation failure. Không chọn theo metric phụ.

- A thấp hơn B theo cả hai judge, hai CI đều âm.
- C có chênh dương theo Sonnet và âm theo Sol, cả hai CI chứa 0.
- D có trung bình cao nhất nhóm A–D theo cả hai judge. Cả hai CI của D−B chứa 0. D−C cũng chưa xác lập.
- E không đủ điều kiện từ trước do phân loại thăm dò, pilot EQ-5 thất bại và độ lặp token thấp. Điểm Sol trên E chỉ phục vụ kiểm tra bias.

Không challenger đủ bằng chứng để thay B. Khoảng chứa 0 không chứng minh tương đương. Không suy luận hiệu ứng riêng của kích thước, precision, recipe hay backend. Không gộp judge. Kết quả chỉ cho Dev P00/C00, CPU theo V3, PROVISIONAL_NOT_HUMAN_VALIDATED.
