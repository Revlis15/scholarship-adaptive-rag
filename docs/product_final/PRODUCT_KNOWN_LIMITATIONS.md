# Giới hạn đã biết

Áp dụng cho bản `v1.0.0-beta.2`, ngày 24/12/2026.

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
- 2/15 lượt gọi Gemini trong đợt triển khai lỗi `PROVIDER_ERROR`; thử lại thì đạt. Người dùng cần tự gửi lại câu hỏi.

## Lịch sử hội thoại

- Khi mở lại hội thoại, trích dẫn hiện tên nguồn, không có đường dẫn bấm được.
- Sau rollback, câu trả lời sinh từ index mới tạm bị ẩn.

## Vận hành

- API tự tắt khi rảnh. Câu hỏi đầu tiên có thể chờ khoảng 40 giây (đo ngày 19/12/2026).
- Khách dùng chung 30 câu mỗi ngày, tài khoản có 20 câu mỗi ngày. Buổi demo cần tính trước hạn mức này.
- Một instance API, một instance Cloud SQL cấu hình nhỏ nhất, không có dự phòng. Không bật khôi phục theo thời điểm.
- Gemini dùng Free Tier. Hạn mức và điều khoản do Google quyết định.
- Chi phí trong hồ sơ là ước tính theo giá niêm yết, chưa đối chiếu hóa đơn.

## Còn lại trong hệ thống

- Dòng seal approval của lần dựng thất bại được giữ lại, vì bảng này chỉ cho ghi thêm. Không có index nào trong database `scholarlens` tương ứng với nó.
- Vài revision thử nghiệm không nhận traffic và các job Cloud Run của đợt triển khai vẫn còn. Chúng không chạy khi không được gọi.
- Mã và tag chỉ ở máy phát triển, chưa push. **Hỏng máy là mất bản này**, trừ image đang chạy trên cloud.
