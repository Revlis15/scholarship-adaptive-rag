# Final Test T900: giao thức V3 · 24/12/2026

`SL26-RP1-STAGE-G-PROTOCOL-V3` · 36 câu · **đang đóng** · đọc cùng `VALIDATION_PROTOCOL_V3.md`

**Mở khi đủ:** Validation đạt T1–T5; hash mã, prompt, model, ngưỡng, giao thức không đổi kể từ trước Validation; owner duyệt mở riêng và ngân sách.

**Trình tự**

1. Chạy pipeline thật trên câu hỏi không nhãn, dựng prompt, sinh. Cùng mã và cấu hình với Validation.
2. Áp dụng T1–T5 cho 36 câu.
3. Khóa toàn bộ output của hai tập.
4. Chấm một đợt: mọi nhánh của 66 câu, trộn, mã ẩn danh mới, 20 câu lặp. Sonnet chính, một lượt; Luna độc lập, ba lượt, lấy trung vị GAS (mục 4a).
5. Khóa bộ điểm Sonnet và cả ba lượt Luna, rồi mở nhãn nhánh **một lần** và chạy `analyze_g3.py`.

**Phân tích xác nhận:** gộp 66 câu theo mục 3–6 của giao thức Validation.

**Báo cáo bắt buộc:** Dev, Validation, Test và gộp trong các cột riêng; GAS, CI, p gốc và p hiệu chỉnh; từ chối sai; trả lời câu không có đáp án; ý không căn cứ; độ đúng trích dẫn; tỷ lệ rerank từng tập; độ nhạy theo cụm và theo nguồn dùng chung; mọi kết quả âm.

**Không làm:** chọn lại cấu hình hay ngưỡng, chạy lại vì điểm thấp, bỏ câu sau khi xem điểm, gọi "chưa xác lập" là "tương đương".

Kết quả chỉ đại diện cho corpus học bổng HUST và bộ câu này. Nhãn PROVISIONAL giữ nguyên; human audit 30 câu trên Dev không đủ để bỏ nhãn. Audit đó cũng không kiểm Luna.
