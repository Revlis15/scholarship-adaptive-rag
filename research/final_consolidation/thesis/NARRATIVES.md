# Bản nháp nội dung cho luận văn

`PROVISIONAL_NOT_HUMAN_VALIDATED`. Các đoạn dưới đây là bản nháp để tác giả sửa theo văn phong của mình. Số liệu lấy từ `EXPERIMENT_RESULTS_MASTER.csv`.

## 1. Đóng góp

Luận văn xây dựng một bộ dữ liệu hỏi đáp có căn cứ về học bổng và trao đổi quốc tế cho sinh viên HUST, gồm 105 tài liệu và 139 câu hỏi. Trên bộ dữ liệu này, luận văn so sánh lần lượt các thành phần của một hệ thống RAG, rồi kiểm tra một chính sách rerank có chọn lọc trên dữ liệu giữ kín.

Đóng góp thực nghiệm gồm cả kết quả dương và âm. Trên tập phát triển, model embedding tạo ra khác biệt lớn nhất trong các yếu tố truy hồi đã thử. Trên tập giữ kín, lợi thế của cấu hình cố định được chọn không lặp lại, và lợi ích của định tuyến thích ứng chưa được xác lập.

## 2. Phương pháp

Nghiên cứu thay đổi từng thành phần theo thứ tự: truy hồi, generator, context, chính sách prompt, rồi định tuyến. Mọi lựa chọn được thực hiện trên 73 câu phát triển. Trước khi mở 66 câu giữ kín, nghiên cứu khóa cấu hình, ngưỡng, giả thuyết, kiểm định và biên không kém.

Chất lượng được đo bằng Grounded Answer Score. Thước đo này chỉ tính điểm cho một ý khi ý đó vừa đúng vừa có căn cứ trong context đã cấp. Một model ngôn ngữ chấm chính và một model khác nhà cung cấp chấm độc lập. Cả hai không biết câu trả lời thuộc cấu hình nào.

Quá trình thực hiện có một sai lệch: phép kiểm tra lặp khi sinh ở tập Validation đạt 8/10, dưới ngưỡng 9/10. Sai lệch được chấp nhận trước khi chấm điểm và được báo cáo cùng kết quả.

## 3. Kết quả

**Truy hồi.** Thay E5-small bằng BGE-M3 tăng nDCG@10 từ 0,602 lên 0,776 (chênh +0,175, CI95 [+0,096; +0,256]). Trộn BM25 với trọng số bằng nhau làm giảm nDCG@10. Rerank 50 ứng viên tăng Recall@5 thêm 0,082, nhưng CI của nDCG@10 vẫn chứa 0.

**Sinh câu trả lời.** Qwen3-4B kém Qwen3-8B khoảng 0,12 GAS theo cả hai judge. Các generator khác và hai context thay thế không cho khác biệt xác lập được. Trong Stage E, truy hồi bằng E5 hoặc hybrid làm GAS giảm khoảng 0,1; ba biến thể G021, G023 và G005 chưa cho khác biệt xác lập được.

**Tập giữ kín.** Adaptive đạt GAS 0,487, so với 0,419 của G024 và 0,491 của luôn rerank. Chênh lệch Adaptive trừ G024 là +0,068 (CI95 [+0,011; +0,134]), nhưng p sau hiệu chỉnh Holm là 0,086. Theo điều kiện đã khóa, kết quả này chưa đủ để kết luận Adaptive tốt hơn. G024 không hơn C00 (−0,004). Cận dưới một phía của Adaptive trừ luôn rerank là −0,071, thấp hơn biên −0,05.

**Thời gian.** Adaptive rerank 13 trong 66 câu. Thời gian trung bình từ câu hỏi đến prompt là 3,20 giây, so với 15,81 giây khi luôn rerank và 0,13 giây khi không rerank. Phân vị 95 gần như không giảm, vì câu được rerank vẫn chờ khoảng 16 giây.

## 4. Thảo luận

**Lợi thế trên Dev có thể không bền.** G024 được chọn với cận dưới CI chỉ hơn 0 một chút và judge thứ hai không xác nhận. Trên tập giữ kín, lợi thế này biến mất. Kết quả cho thấy giá trị của việc giữ một tập chưa dùng để chọn cấu hình.

**Tín hiệu của Adaptive cần mẫu lớn hơn.** Hai judge cho cùng chiều, nhưng lợi ích chủ yếu đến từ Validation, và chỉ 9 câu có điểm khác nhau. Ở 13 câu được rerank, GAS tăng trung bình 0,345, còn ở các câu khác luôn rerank gần như không đổi điểm. Quan sát này được thực hiện sau khi mở nhãn. Nó gợi ý một giả thuyết cho nghiên cứu sau, không phải một kết quả đã kiểm định.

**Chênh lệch giữa Dev và tập giữ kín không chỉ do khái quát hóa.** Dev có 18 câu nhiều nguồn, còn Validation không có câu nào. Thành phần câu hỏi khác nhau là một cách giải thích khác chưa loại trừ được.

## 5. Giới hạn và hướng tiếp theo

Các giới hạn chính là mẫu nhỏ, câu hỏi dùng chung nguồn, judge là LLM chưa được con người xác nhận, sinh câu trả lời không lặp lại hoàn toàn, và sai lệch giao thức đã nêu.

Hướng tiếp theo, theo thứ tự ưu tiên:

1. Tạo bộ câu hỏi giữ kín **mới** và lớn hơn, cân bằng loại câu và cụm nguồn. Bộ hiện tại đã mở nên không dùng lại được.
2. Cho người chấm một mẫu câu trả lời để ước lượng độ lệch của judge.
3. Chọn biên không kém dựa trên tác động với người dùng.
4. Đo độ trễ end-to-end trên phần cứng dự kiến triển khai.
5. Kiểm tra lại G024R trừ C00 và Adaptive như giả thuyết mới, khóa trước khi mở dữ liệu mới.
