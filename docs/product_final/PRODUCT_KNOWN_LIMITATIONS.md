# Giới hạn đã biết

Áp dụng cho bản cuối `v1.0.0-beta.4`, ngày 25/12/2026. Sản phẩm đóng băng, nên các mục dưới đây là giới hạn được chấp nhận, không phải việc đang làm.

## Danh sách bảo trì

Chỉ làm khi owner mở lại sản phẩm.

| Việc | Hiện trạng | Cách xử lý |
|---|---|---|
| `ws` 8.22.1, CVE-2026-140009, mức cao | Cạn bộ nhớ do khung Ping. Có trong mã máy chủ qua `@netlify/database`, nhưng ứng dụng không mở kết nối WebSocket nào | Lên `ws` ≥ 8.23.0 |
| `semver` 7.8.5, CVE-2026-137201, trung bình | Chậm khi đọc chuỗi phạm vi phiên bản độc hại. Đi theo `next` → `sharp`; chỉ so phiên bản cố định | Lên `semver` ≥ 7.8.6 |
| Yêu cầu WebSocket từ bên ngoài trả 503 | Ứng dụng đóng kết nối, Cloud Run coi là lỗi và có thể mở thêm instance; lượt kế tiếp chậm khoảng 1 giây. Có từ beta.3. Chưa đo ảnh hưởng tới người đang hỏi cùng lúc, cũng chưa đo khi bị gửi dồn dập | Trả lời từ chối hợp lệ thay vì đóng kết nối |
| `/_next/image` ghi lỗi `EACCES` vào log | Giao diện không dùng đường này | Tắt tối ưu ảnh hoặc cấp thư mục cache |
| B14–B17 | DEFER | Xem `08_OWNER_DECISIONS.md` của đợt beta.4 |

Đánh giá hai lỗ hổng dựa trên đọc mã và thử trên máy bằng đúng image, **không** phải kiểm thử xâm nhập. Kết luận là "chưa tìm thấy đường khai thác", không phải "không thể khai thác".

## Dữ liệu

- Nhãn "đã qua hạn đăng ký" là chữ cố định, đúng tại 24/12/2026. Kỳ đang mở **không tự chuyển** thành hết hạn. SIT Asia hết hạn tại HUST ngày 22/01/2027; NCKU nhận hồ sơ đến 28/02/2027 hoặc khi đủ chỉ tiêu.
- Khám phá hiện "Chưa có hạn nộp đã xác minh" ở mọi kỳ, theo thiết kế. Hạn nộp nằm trong nguồn và Chat.
- Không khẳng định đã có mọi thông báo của HUST. 2/92 nguồn Chat chưa có liên kết chính thức đã xác minh; 20/92 chưa có ngày công bố xác minh.
- Khi rà lại ngày 24/12/2026, bốn nguồn cũ có đoạn không khớp trang hiện tại: `HLK-004`, `HLK-019`, `HLK-022`, `HUC-008`.
- Có một cặp nguồn trùng nội dung từ index trước: `H26-A-7EDE69D82B84` và `HUC-001`.
- Sáu nguồn vẫn HOLD.
- Khoảng 53 tài liệu ngoài 92 nguồn giữ tiêu đề gốc, một số viết hoa toàn bộ hoặc là "Unretrieved document".

## Hỏi đáp

- Chất lượng câu trả lời của sản phẩm chưa được chấm trên một bộ câu hỏi có đáp án. Bằng chứng hiện có là kiểm thử chức năng, tiền đề sai, smoke và UAT.
- 18/47 câu tiền đề sai chưa được kiểm về ngữ nghĩa.
- Tên trường tiếng Việt như "Trung Chính" hay "Thành Công" chưa được nhận diện là một trường khác.
- Bản dùng `gpt-6-luna` mới được kiểm trên 14 lượt gọi thật (10 ở beta.3, 4 ở beta.4). Dự phòng Gemini của bản này chỉ được kiểm bằng mô phỏng.
- Model không biết ngày hiện tại. Hỏi "bây giờ còn đăng ký được không?" thì câu trả lời có thể nói chưa xác định được, dù nêu đúng hạn. Giao diện tự ghi thêm "hạn nộp đã qua" khi so được với ngày hôm nay.
- Câu tổng hợp nhiều nguồn chưa phân biệt hẳn chương trình với phần giới thiệu. Ví dụ câu về Nhật Bản liệt kê phần giới thiệu chung của Đại học Osaka như một chương trình, cạnh hai chương trình con. Số liệu vẫn đúng nguồn.
- 2/15 lượt gọi Gemini ở bản `v1.0.0-beta.2` lỗi `PROVIDER_ERROR`; thử lại thì đạt. Người dùng cần tự gửi lại câu hỏi.

## Lịch sử hội thoại

- Khi mở lại hội thoại, trích dẫn hiện tên nguồn, không giữ đoạn trích.
- Sau rollback, câu trả lời sinh từ index mới tạm bị ẩn.

## Vận hành

- API tự tắt khi rảnh. Câu hỏi đầu tiên sau khi nghỉ chờ khoảng 40 giây (đo 19/12) đến 54 giây (đo 25/12). Khi đã khởi động, bốn câu trong lần kiểm tra ngày 25/12 mất khoảng 2 đến 5 giây; mẫu nhỏ, không phải benchmark.
- Mọi khách dùng chung một bộ đếm 30 câu mỗi ngày, vì ứng dụng không tin địa chỉ IP trên Cloud Run; giới hạn tổng 50 câu vì thế chưa chạm tới (đính chính 26/12/2026, trước ghi "mỗi địa chỉ mạng"); mỗi tài khoản có 20 câu. Hạn mức làm mới lúc 07:00 giờ Việt Nam. Buổi demo cần tính trước hạn mức này.
- Một instance API, một instance Cloud SQL cấu hình nhỏ nhất, không có dự phòng. Không bật khôi phục theo thời điểm.
- OpenAI là dịch vụ trả phí, dùng số dư nạp trước. Chạm trần 0,05 USD/ngày hoặc 1,50 USD tổng cộng, hoặc hết số dư, thì hệ thống chuyển sang Gemini Free Tier.
- Giao diện công bố cả hai nhà cung cấp nhưng không ghi rõ câu trả lời nào do Gemini dự phòng tạo ra; nhật ký API có ghi.
- Hạn mức và điều khoản của Gemini Free Tier do Google quyết định.
- Chi phí trong hồ sơ là ước tính theo giá niêm yết, chưa đối chiếu hóa đơn.

## Khả năng tiếp cận

axe tự động không báo lỗi WCAG 2.1 A/AA trên 105 màn hình. Công cụ tự động chỉ phát hiện một phần vấn đề. Claude chưa thử trình đọc màn hình, điện thoại thật và bộ gõ tiếng Việt thật; UAT của owner không ghi riêng kết quả cho các mục này.

## Còn lại trong hệ thống

- Dòng seal approval của lần dựng thất bại được giữ lại, vì bảng này chỉ cho ghi thêm. Không có index nào trong database `scholarlens` tương ứng với nó.
- Vài revision thử nghiệm không nhận traffic và các job Cloud Run của đợt triển khai vẫn còn. Chúng không chạy khi không được gọi.
- Mã và tag đã có trên GitHub từ ngày 25/12/2026. Gói bằng chứng và dữ liệu nghiên cứu giữ kín không nằm trên GitHub; owner chưa xác nhận bản sao lưu của chúng ở thiết bị khác.
