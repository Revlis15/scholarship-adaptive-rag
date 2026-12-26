# Stage C · RP1 · 22/12/2026

**Giữ G010B theo quy tắc mặc định đã ghi trước.** Xem STAGE_C_MODEL_SELECTION.md. PROVISIONAL_NOT_HUMAN_VALIDATED.

## Dữ liệu và kiểm soát

415 generation đã khóa, gồm 365 main và 50 lần lặp generation. Không chạy lại. J000 ghi STRICT và citation valid 100% ở 365 main, không có generation failure. Hợp lệ định dạng không đảm bảo nội dung hoặc nguồn hỗ trợ. Mỗi judge có 365 main + 30 repeat, đủ 395, cùng thứ tự và tập ID. Lặp không vào mẫu chính. Nhánh A–D có 292 main, E thăm dò 73.

Claude Sonnet claude-sonnet-5-5 medium CLI 2.1.354 có 40/40 cả ba vòng, Sol gpt-6.2-sol medium CLI 0.179.0 có 39/40 cả ba. Không có critical miss, stability 1, probe nhất quán 20/20, nhận diện 20 và 19. Không lặp calibration. Kiểm tra 181 hash Claude và 36 mục manifest Sol, cùng evidence calibration. Chỉ dùng seal Sonnet đã kiểm lại qua seal_sonnet.py và adapter trong sol/seal.py. Entrypoint analysis.py lịch sử dùng Opus nên không gọi trực tiếp. Không đổi tên judge.

Sonnet dùng 17 phiên packet và một phiên phục hồi hai mục thiếu trong dev_packet_08. Kiểm tra trực tiếp 23 dòng hợp lệ giữ nguyên byte và chỉ hai ID thiếu được chấm lại đúng một lần. Bản đầu, bản thay thế và cả hai review còn nguyên. Xem preflight.txt. Sol dùng 395 phiên riêng, mỗi mục một phiên, không thử lại. Khác biệt ngữ cảnh và overhead có thể ảnh hưởng mức đồng thuận. Cấu hình đã kiểm, snapshot phục vụ không công bố. Phiên CLI và sandbox không chứng minh độc lập tuyệt đối phía máy chủ.

**Ngoại lệ sau thu thập, trước phân tích:** seal.py dừng rà soát 5 rationale trên 60 từ, gồm 4 main và 1 repeat (61–63 từ, 246–288 ký tự). Đó là vi phạm hướng dẫn prompt. Cả năm hợp lệ theo schema V2 (tối đa 600 ký tự) và index, nên không phải JUDGE_FAILURE theo 07. Áp dụng cách ghi nhận của amendment Sonnet cho đúng 5 dòng đã rà soát, chỉ chấp nhận hash, ID, số từ và packet trong length_review.json. reviewed.py kiểm thử từ chối sai model, index và nội dung lệch hash. Không sửa prompt, scorer, file seal lịch sử hay bất kỳ byte judgment nào. Dùng reviewed.py để tái kiểm, validator gốc vẫn báo review. Hai seal được đối chiếu trước unblinding. verified_395.json và verified_analysis.json xác nhận lineage và số liệu.

## GAS trên 73 câu Dev mỗi arm

Sonnet là chính. Sol là judge độc lập. CI95 percentile từng ước lượng, không hiệu chỉnh đa so sánh. Mỗi claim correct có support nhận 1, partial có support nhận 0,5, còn lại 0. Với 10 câu ABSTAIN dùng appropriate. Lấy trung bình từng câu theo 07. Dữ liệu đủ, không có lỗi judge còn lại.

|Arm|Sonnet [CI95]|Sol [CI95]|Sonnet − Sol [CI95]|Lặp token /10|
|---|---|---|---|---:|
|A|0,3379 [0,2557 đến 0,4247]|0,3139 [0,2363 đến 0,3950]|0,0240 [−0,0114 đến 0,0605]|10|
|B|0,4555 [0,3710 đến 0,5411]|0,4326 [0,3459 đến 0,5205]|0,0228 [−0,0154 đến 0,0622]|9|
|C|0,4777 [0,3916 đến 0,5639]|0,4264 [0,3419 đến 0,5137]|0,0514 [0,0126 đến 0,0925]|9|
|D|0,4848 [0,3966 đến 0,5771]|0,4814 [0,3916 đến 0,5742]|0,0034 [−0,0291 đến 0,0325]|10|
|E thăm dò|0,4543 [0,3687 đến 0,5422]|0,4275 [0,3396 đến 0,5183]|0,0268 [−0,0046 đến 0,0576]|5|

Chênh giữa judge ở C đáng chú ý khi đọc kết quả C−B. Không suy ra bên nào chính xác hơn. Sol trên E chỉ là chẩn đoán.

### Đối chiếu đã khai báo

Ghép theo qid, 73 cặp mỗi đối chiếu, 0 bị loại. Bootstrap 10.000 lần Random(1103), chỉ số 249 và 9749 trên mẫu đã sắp. Đã tính lại trực tiếp GAS, delta và CI từ dữ liệu hai seal.

|So sánh|Sonnet Δ [CI95]|Sol Δ [CI95]|
|---|---|---|
|A−B|−0,1176 [−0,1855 đến −0,0514]|−0,1187 [−0,1861 đến −0,0548]|
|C−B|0,0223 [−0,0223 đến 0,0685]|−0,0063 [−0,0360 đến 0,0234]|
|D−B|0,0294 [−0,0422 đến 0,1027]|0,0488 [−0,0274 đến 0,1264]|
|E−B thăm dò|−0,0011 [−0,0839 đến 0,0822]|−0,0051 [−0,0942 đến 0,0816]|
|D−C|0,0071 [−0,0668 đến 0,0803]|0,0550 [−0,0189 đến 0,1314]|

D_i là Sol trừ Sonnet. D_E trừ trung bình đều D_A đến D_D trên 73 câu chung là −0,00143 [−0,03453 đến 0,03453]. Không phát hiện bias cùng nhà cung cấp qua tương tác này, thiết kế không loại trừ bias. Spearman độ dài với GAS theo A–E là 0,156 / 0,192 / 0,097 / 0,068 / 0,132 cho Sonnet và 0,085 / 0,136 / 0,076 / 0,079 / 0,157 cho Sol.

## Đồng thuận và độ lặp

|Chiều|n|Đồng ý|κ|Lặp Sonnet|Lặp Sol|
|---|---:|---:|---:|---:|---:|
|Status 4 lớp|660|83,18%|0,754|89,09%|94,55%|
|Correct so với còn lại|660|90,30%|0,765|92,73%|96,36%|
|Abstention|365|96,16%|0,903|100%|100%|
|Context sufficiency|365|93,15%|0,881|100%|96,67%|
|Conflict handling|365|99,73%|0,974|100%|100%|
|Vietnamese usability|365|80,82%|0,585|86,67%|86,67%|

Tỷ lệ answer claim được hỗ trợ theo câu có Spearman 0,775 trên 304 cặp, 61 cặp không xác định do ít nhất một bên không tách claim. Mẫu lặp có 30 câu và 55 required claim, không mất cặp GAS. Trung bình |ΔGAS| là 0,00833 cho Sonnet, 0,01250 cho Sol, tối đa 0,25 cả hai. Tỷ lệ support lặp có rho 0,910 (24 cặp, bỏ 6) và 0,977 (25 cặp, bỏ 5).

15 ID có |ΔGAS| cao nhất được phân nhóm trong disagreement_labels.json. Nhóm mô tả sự khác biệt trong lý do đã ghi, không phán quyết lại. Toàn bộ metric thành phần, J000, CI, κ theo arm và danh sách repeat ở ../inbox/dev_sol/analysis.json. Không công bố văn bản gốc.

## Giới hạn

Gold acceptance PENDING. Mẫu 73 Dev được dùng nhiều lần, có rủi ro chọn quá khớp. Đồng thuận giữa hai LLM không xác lập độ chính xác theo người. C/D là FP8 weight-only W8A16 CPU, E MXFP4 W4A16 có EQ-5 thất bại. Checkpoint, recipe, kích thước, runtime, kiến trúc và template có thể cùng thay đổi. Không suy ra quan hệ nhân quả hay tương đương GPU. Validation và Test vẫn đóng.
