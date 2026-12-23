# Stage D: QA sinh · 23/12/2026

`scripts/qa_generation.py` chạy lại toàn bộ kiểm tra trên bản tải về. Đạt hết:

- Hash config, harness, image, 14 file model và input khớp pin; fingerprint tính lại đúng.
- 73 main + 10 lặp mỗi cấu hình, đúng thứ tự, không thiếu, không trùng; từng bản ghi có seal hợp lệ và khớp file gộp.
- Prompt hash và số token khớp với bước đóng gói context ở cả 146 câu; token ID khớp tokenizer đã ghim.
- J000: STRICT 146/146, không generation failure, không citation trỏ nhãn sai, không câu nào bị cắt vì hết 512 token.
- Packet mù: 146 + 30 mục, không lộ tên cấu hình, không chuỗi danh tính nào phải che. Bảng ánh xạ để ngoài packet.

Test tổng hợp trước khi chạy: 4 test Stage D (có mất VM sau 30 câu rồi khôi phục, chỉ sinh 43 câu còn thiếu), 4 test V3, 7 test harness gốc.
