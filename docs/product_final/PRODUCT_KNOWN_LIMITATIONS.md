# Giới hạn đã biết

Áp dụng cho bản `v1.0.0-beta.3`, ngày 24/12/2026.

## Dữ liệu

- Nhãn "đã qua hạn đăng ký" là chữ cố định, đúng tại 24/12/2026. Kỳ đang mở **không tự chuyển** thành hết hạn. SIT Asia hết hạn tại HUST ngày 22/01/2027; NCKU nhận hồ sơ đến 28/02/2027 hoặc khi đủ chỉ tiêu.
- Khám phá hiện "Chưa có hạn nộp đã xác minh" ở mọi kỳ, theo thiết kế. Hạn nộp nằm trong nguồn và Chat.
- Không khẳng định đã có mọi thông báo của HUST. 15/92 nguồn Chat không có URL công khai.
- Khi rà lại ngày 24/12/2026, bốn nguồn cũ có đoạn không khớp trang hiện tại: `HLK-004`, `HLK-019`, `HLK-022`, `HUC-008`.
- Có một cặp nguồn trùng nội dung từ index trước: `H26-A-7EDE69D82B84` và `HUC-001`.
- Sáu nguồn vẫn HOLD.

## Hỏi đáp

- Chất lượng câu trả lời của sản phẩm chưa được chấm trên một bộ câu hỏi có đáp án. Bằng chứng hiện có là kiểm thử chức năng, tiền đề sai, smoke và UAT.
- 18/47 câu tiền đề sai chưa được kiểm về ngữ nghĩa.
- Tên trường tiếng Việt như "Trung Chính" hay "Thành Công" chưa được nhận diện là một trường khác.
- Bản dùng `gpt-6-luna` mới được kiểm trên 10 lượt gọi thật. Dự phòng Gemini của bản này chỉ được kiểm bằng mô phỏng.
- Model không biết ngày hiện tại. Hỏi "bây giờ còn đăng ký được không?" thì câu trả lời có thể nói chưa xác định được, dù nêu đúng hạn.
- 2/15 lượt gọi Gemini ở bản `v1.0.0-beta.2` lỗi `PROVIDER_ERROR`; thử lại thì đạt. Người dùng cần tự gửi lại câu hỏi.

## Lịch sử hội thoại

- Khi mở lại hội thoại, trích dẫn hiện tên nguồn, không có đường dẫn bấm được.
- Sau rollback, câu trả lời sinh từ index mới tạm bị ẩn.

## Vận hành

- API tự tắt khi rảnh. Câu hỏi đầu tiên có thể chờ khoảng 40 giây (đo ngày 19/12/2026).
- Khách dùng chung 30 câu mỗi ngày, tài khoản có 20 câu mỗi ngày. Buổi demo cần tính trước hạn mức này.
- Một instance API, một instance Cloud SQL cấu hình nhỏ nhất, không có dự phòng. Không bật khôi phục theo thời điểm.
- OpenAI là dịch vụ trả phí, dùng số dư nạp trước. Chạm trần 0,05 USD/ngày hoặc 1,50 USD tổng cộng, hoặc hết số dư, thì hệ thống chuyển sang Gemini Free Tier.
- Giao diện công bố cả hai nhà cung cấp nhưng không ghi rõ câu trả lời nào do Gemini dự phòng tạo ra; nhật ký API có ghi.
- Hạn mức và điều khoản của Gemini Free Tier do Google quyết định.
- Chi phí trong hồ sơ là ước tính theo giá niêm yết, chưa đối chiếu hóa đơn.

## Còn lại trong hệ thống

- Dòng seal approval của lần dựng thất bại được giữ lại, vì bảng này chỉ cho ghi thêm. Không có index nào trong database `scholarlens` tương ứng với nó.
- Vài revision thử nghiệm không nhận traffic và các job Cloud Run của đợt triển khai vẫn còn. Chúng không chạy khi không được gọi.
- Mã và tag chỉ ở máy phát triển, chưa push. **Hỏng máy là mất bản này**, trừ image đang chạy trên cloud.
