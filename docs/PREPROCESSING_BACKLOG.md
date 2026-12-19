# Preprocessing backlog (product index)

Những lỗi ingestion/preprocessing phát hiện khi chạy product, **chưa sửa**. Sửa bất kỳ mục nào cũng phải dựng lại index `sl-product-hust-strict79-bgem3-v1`, vượt phạm vi D2; theo quyết định của owner (19/12/2026, Final UAT), không dựng lại index trong giai đoạn này. Corpus, QREL, Ground Truth và research artifacts không đổi.

| ID | Phát hiện | Lỗi | Ảnh hưởng tới người dùng | Giảm thiểu đang có (không đổi index) | Hướng sửa khi dựng lại index |
|---|---|---|---|---|---|
| PP-01 | UAT 2, HUST-003 | Bước làm sạch đã dính số thứ tự mục kế tiếp vào ngày: `Ngày 20/2/2026` + `8.` thành `Ngày 20/2/20268.` | Đoạn trích hiển thị `20/2/20268`; một bộ đọc ngày thông thường bỏ sót ngày này | `citation_support._DATE` nhận diện mẫu ngày bị dính; panel hiển thị dòng "Nguồn này ghi nguyên văn: 20/02/2026" | Giữ ranh giới khối/dòng khi nối text HTML (xuống dòng giữa các mục đánh số), thêm test cho danh sách đánh số |
| PP-02 | UAT 2, HUST-003 | Chunk HTML bắt đầu bằng metadata trang (mã số dài, timestamp mili-giây, nhãn trường) trước nội dung | Đoạn trích cũ (300 ký tự đầu) không chứa câu hỗ trợ; tăng nhiễu cho retrieval và token ngữ cảnh | API chọn đoạn trích quanh dữ kiện, bỏ dòng nhiễu (`best_excerpt`); web ẩn số máy ≥ 12 chữ số (`readableExcerpt`) | Tách metadata `__NEXT_DATA__` khỏi văn bản chunk (giữ trong locator), hoặc đưa xuống cuối |
| PP-03 | UAT 1–2 | Một số tài liệu thiếu tiêu đề hiển thị trong index (`titles` trả về mã tài liệu, ví dụ `DOC-021`) | Panel nguồn hiển thị mã thay vì tên tài liệu | Web lấy tiêu đề từ catalogue đã xuất bản (`citationTitle`); không có thì ghi "Tài liệu nguồn (chưa có tiêu đề hiển thị)" | Điền `title` cho mọi tài liệu khi ingest, kiểm tra bằng gate (không tài liệu nào thiếu tiêu đề) |

Ghi chú (không phải lỗi, do độ hạt của chunk): chunk chứa bảng hạn nộp của DOC-021 (trang 12) không nêu tên trường "Minho"; tên này có ở các trang khác của tài liệu. Vì vậy API kiểm tra tên riêng trong chunk **hoặc** trong tập từ của cả tài liệu được dẫn (`_supports`, commit `7e0feee`).
