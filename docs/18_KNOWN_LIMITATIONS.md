# 18. Giới hạn đã biết

## Sản phẩm

- Chất lượng câu trả lời chưa được chấm trên bộ câu hỏi có đáp án. Bằng chứng là kiểm thử chức năng và nghiệm thu của owner.
- Dữ liệu là ảnh chụp ngày 24/12/2026. Trạng thái chương trình không tự cập nhật; cần xem thông báo chính thức trước khi nộp.
- Khám phá không hiển thị hạn nộp đã xác minh. Model không biết ngày hiện tại.
- Trích dẫn cho thấy đoạn làm căn cứ, không bảo đảm câu trả lời đúng hoàn toàn.
- Kiểm tra tiền đề dùng quy tắc, có thể bỏ sót cách nói lạ hoặc tên trường bằng tiếng Việt.
- Chuyển sang Gemini dự phòng mới được mô phỏng, chưa xảy ra thật.
- Khách dùng chung một bộ đếm 30 câu/ngày. Hạ tầng tối thiểu, không dự phòng, câu đầu chậm 40–55 giây.

Danh sách đầy đủ cùng hai thư viện có lỗ hổng đã biết: [giới hạn của sản phẩm](product_final/PRODUCT_KNOWN_LIMITATIONS.md).

## Nghiên cứu

- `PROVISIONAL_NOT_HUMAN_VALIDATED`: điểm do model ngôn ngữ chấm; không có đánh giá độc lập của người.
- 66 câu giữ kín là ít. H1 dựa trên 9 câu có điểm khác nhau. Công suất ước tính cho H3 khoảng 41 %.
- Bộ câu hỏi do tác giả xây dựng, chưa được chuyên gia xác nhận. 11 câu bị loại, 9 câu thuộc tập Test.
- Một kiểm tra lặp lại (T1) không đạt, nên nghiên cứu không hoàn toàn theo giao thức ban đầu.
- Thời gian đo dừng ở lúc có prompt.
- Tập giữ kín đã mở; không dùng lại như dữ liệu chưa thấy.

## Tái lập

- Không thể chạy lại toàn bộ phép đo từ repository này: corpus, câu hỏi, đáp án và điểm thô không công bố.
- Script thí nghiệm của Stage A–C được đưa vào Git ngày 26/12/2026, sau khi nộp; xem [nguồn gốc](../research/experiment_scripts/README.md).
- Mã parse của 79 nguồn sản phẩm đầu tiên không có trong repository.
- Ảnh container nghiên cứu cuối chưa từng được build từ mã trong Git.

## Nợ kỹ thuật

- Hai bộ truy hồi song song: `src/sarag/domain/retrieval` (sandbox) và `src/sarag/pipeline` (sản phẩm).
- Tên thư mục và biến còn dấu vết nền tảng cũ: `web/netlify/`, `web/app/r3/`, `SARAG_*`.
- Tên một số test theo đợt công việc (`phase9c`, `pfr`) thay vì theo chức năng; bảng ánh xạ ở [bản đồ mã nguồn](03_CODEBASE_MAP.md).
