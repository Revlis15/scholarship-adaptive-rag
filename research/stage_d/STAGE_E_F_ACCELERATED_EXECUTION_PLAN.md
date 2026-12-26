# Stage E, F, G: kế hoạch thực thi rút gọn · 23/12/2026

Đề xuất, **chưa duyệt, chưa chạy**. Số lượng lấy từ `stage_e_preparation/size_stage_e.py`, dựng prompt thật từ ranking đã khóa, không sinh và không đọc điểm.

## 1. Khối lượng còn lại

Bảng cũ đã kiểm lại, số học đúng. Dạng: câu chính mới / lượt sinh gồm lặp / lượt chấm mỗi judge.

| Kịch bản | Theo bảng | Hiện trạng |
|---|---|---|
| Context | 146 / 166 / 176 | **Xong** |
| Tối thiểu, có dùng lại C00 | 511 / 581 / 571 | Còn 5 điều kiện (365 câu); thực cần 192 câu |
| Tối thiểu, không dùng lại | 584 / 664 / 644 | Không cần, C00 đã xác minh dùng lại được |
| Đầy đủ trước F | 2.628 / 2.988 / 2.688 | Thực cần khoảng 1.453 câu mới |
| Đầy đủ gồm G007 | 2.701 / 3.071 / 2.791 | G007 chờ Stage F |

Giảm được vì nhiều điều kiện tạo prompt giống hệt C00 từng byte, hoặc không thể đổi đầu ra:

- G021 mức 3.000 và 6.000: evidence C00 lớn nhất là 2.206 token, nên không câu nào khác.
- G021 mức 1.500: chỉ 46/73 câu khác.
- G022 nhóm theo tài liệu: chỉ 20/73 câu khác.
- G028 mức 256/400/800: đầu ra C00 dài nhất 213 token, không mức nào cắt. Không cần sinh; ghi "không có tác dụng trong khoảng đã thử".
- G004 chính là C00. G006 (tổ hợp truy hồi tốt nhất) hiện cũng là C00.

## 2. Từng thí nghiệm Stage E

Mọi dòng: Dev 73 câu, G010B, k=5, trần 4.096, output 512, đối chứng C00. Lặp sinh 10 câu mỗi điều kiện. Giờ gồm nạp model và lặp.

| ID | Câu hỏi | Cấu hình | Câu mới | Dùng lại | Giờ | USD | Đề xuất |
|---|---|---|---:|---|---:|---:|---|
| G021 | Ít evidence hơn có giảm chất lượng? | trần 1.500 | 46 | 27 câu C00 | 0,21 | 0,14 | **E1** |
| G023 | Bỏ bắt buộc citation có đổi độ đúng? | prompt citation tùy chọn | 73 | – | 0,31 | 0,21 | **E1** |
| G024 | Nới quy tắc từ chối có giảm từ chối nhầm? | prompt từ chối hẹp | 73 | – | 0,31 | 0,21 | **E1** |
| G001 | Dense E5 so với C00 | E000 | 73 | ranking | 0,33 | 0,22 | **E2** |
| G002 | BM25 so với C00 | E001L | 73 | ranking | 0,34 | 0,23 | **E2** |
| G003 | Hybrid RRF so với C00 | E002R | 73 | ranking | 0,34 | 0,23 | **E2** |
| G005 | Dense Qwen3 so với C00 | E004Q | 73 | ranking | 0,31 | 0,21 | **E2** |
| G000 | Không có evidence | closed-book | 73 | – | ~0,2 | ~0,15 | Chờ sửa cách chấm |
| G022 | Thứ tự evidence | đảo / nhóm tài liệu | 73 + 20 | 53 câu | 0,46 | 0,31 | Hoãn |
| G020 | Nhiệt độ 0,3 và 0,7, 3 seed | T=0 dùng C00 | 438 | – | ~1,9 | ~1,3 | Hoãn |
| G027 | Chiến lược prompt | 2 prompt mới | 146 | – | ~0,7 | ~0,5 | Hoãn |
| G025 | Thinking bật | cần output lớn hơn | 73 | – | chưa đo | chưa có | Hoãn |
| G026 | Q4_K_M, Q8_0 | cần GGUF và runtime khác | 146 | – | chưa đo | chưa có | Hoãn |
| G028 | Trần output | – | 0 | C00 | 0 | 0 | Ghi kết luận |

"Hoãn" không phải "hủy". Bỏ hẳn một nhóm cần owner quyết định.

## 3. Điểm đã giải quyết và còn vướng

- **G005:** dùng E004Q, ranking official đủ 73 câu, cùng tập đoạn. G003 dùng E002R.
- **G020:** ba seed ở nhiệt độ 0 không tạo mẫu độc lập. Chỉ cần seed ở 0,3 và 0,7.
- **G007:** phụ thuộc Stage F, không tham gia chọn Best Fixed.
- **G000:** GAS yêu cầu claim được evidence hỗ trợ, nên closed-book luôn được 0 ở câu trả lời được. Judge cũng chưa hiệu chuẩn cho trường hợp không có evidence. Cần chỉ số "đúng nội dung" riêng.
- **E1–E5:** judge chỉ nhận 5 nhãn. k=8 và k=10 cần sửa schema và hiệu chuẩn lại, không nằm trong đề xuất.
- **P02 và P00:** giữ P00. Lợi ích của P02 dồn vào một tài liệu.
- **Cùng ngân sách:** E2 đều k=5, trần 4.096, evidence trung bình 1.588–1.857 token, gần C00 (1.569). Không câu nào chạm trần.
- **Lệch đợt chấm:** Sol chấm lại C00 thấp hơn 0,075 ở mẫu 10 câu. Đề xuất chấm lại đủ 73 câu C00 cùng đợt với E và dùng bản đó làm đối chứng chính.

## 4. Prompt đề xuất cho E1

Chỉ đổi đúng câu nêu dưới, phần còn lại của grounded-v2 giữ nguyên.

- **G023:** câu "mỗi câu khẳng định trong answer phải có ít nhất một nhãn nguồn dạng [E1] của khối evidence chứa thông tin đó" thành "có thể kèm nhãn nguồn dạng [E1] của khối evidence chứa thông tin đó, không bắt buộc".
- **G024:** câu "Nếu không khối evidence nào chứa thông tin trả lời câu hỏi, đặt insufficient=true, answer=null và citations=[]" thành "Chỉ đặt insufficient=true, answer=null và citations=[] khi không khối evidence nào chứa thông tin liên quan trực tiếp đến câu hỏi; nếu có thông tin cho một phần câu hỏi thì phải trả lời phần đó".

G024 được gợi ý từ lỗi quan sát trên chính Dev (C00 từ chối nhầm 11/63), nên kết quả Dev của nó dễ lạc quan. Phải báo cáo cả số câu cần từ chối bị trả lời sai.

## 5. Quy tắc chọn Best Fixed (đề xuất, khóa trước khi sinh)

1. Đạt mọi quality gate như Stage D.
2. Cận dưới CI95 của GAS − C00 theo Sonnet lớn hơn 0.
3. Sol không cho CI hoàn toàn âm.
4. Nhiều ứng viên đạt: cấu hình điểm cao nhất phải hơn từng ứng viên còn lại với CI trên 0. Nếu không, chọn theo độ lặp, rồi ít token, rồi đơn giản hơn.
5. Không ứng viên nào đạt: giữ C00.

Chỉ chọn cấu hình đã chạy thật. Ghép truy hồi tốt nhất với prompt tốt nhất là cấu hình mới, cần chạy thêm. Bảy phép so sánh không hiệu chỉnh, nên kết quả là thăm dò cho tới Validation.

## 6. Khối lượng, thời gian, chi phí

| | E1 | E1 + E2 (đề xuất) |
|---|---:|---:|
| Câu chính mới | 192 | 484 |
| Lượt sinh gồm lặp | 222 | 554 |
| Lượt chấm mỗi judge (gồm 73 C00 chấm lại, 30 lặp) | 295 | 587 |
| VM | ~0,9 giờ | ~2,2 giờ |
| Ước tính theo giá niêm yết | ~0,63 USD | ~1,52 USD |
| Trần đề xuất | 1,00 USD | **2,30 USD** |
| Sonnet, 2 luồng | ~15 phút | ~30 phút |
| Sol, tuần tự | ~1,6 giờ | ~3,1 giờ |

**Quota là nút thắt.** 176 lượt Sol dùng khoảng 7 điểm % quota tuần. Hiện đã dùng 83%, đặt lại lúc 07:45 ngày 27/12.

- E1 cần khoảng 12 điểm, vừa đủ.
- E1 + E2 cần khoảng 23 điểm, sẽ dừng giữa chừng và chạy tiếp sau 27/12. Harness hỗ trợ chạy tiếp.
- Sonnet: khối lớn dùng khoảng 70 điểm % của một phiên 5 giờ.

## 7. Stage F: Adaptive

**Hiện trạng:** chưa có bộ định tuyến nào. Trong mã, `QueryConfig.classifier` chỉ nhận `"none"`, `PassthroughQuery` luôn trả `route: default`, reranker cũng chỉ có `"none"`. Không có logic kiểm tra đủ evidence, từ chối ở tầng truy hồi hay leo thang. Public Beta không liên quan.

**Đề xuất F0: phát lại selective reranking, 0 USD, 0 lượt chấm mới.** Đầu ra và điểm của C00 và C01 đã có cho đủ 73 câu. Một chính sách định tuyến chỉ chọn một trong hai cho từng câu, nên tính được kết quả mà không cần sinh thêm.

- Tín hiệu, tính được khi chạy thật và không dùng nhãn: chênh cosine hạng 1–2, chênh 1–5, cosine hạng 1, số tài liệu trong 5 đoạn đầu. Tín hiệu chính đề xuất: chênh 1–2.
- Ngưỡng học bằng 5-fold trong Dev; không câu nào được chấm bằng ngưỡng học từ chính nó.
- So với luôn-C00, luôn-C01 và định tuyến ngẫu nhiên cùng tỷ lệ rerank. Báo tỷ lệ rerank, GAS, CI, số câu được/mất.
- Mã `stage_f_preparation/adaptive_replay.py` đã qua test tổng hợp, chưa chạy trên dữ liệu thật.
- Thứ tự: Best Fixed khóa trước, rồi khóa protocol F0, rồi mới phát lại.

| ID | Nội dung | Phụ thuộc | Chi phí thêm |
|---|---|---|---|
| F0 | Rerank có chọn lọc, C00 ↔ C01 | Best Fixed đã khóa | 0 |
| A001 | E5 ↔ BGE-M3 | điểm G001 | 0 nếu E2 đã chạy |
| A002 | BM25 / hybrid ↔ dense | điểm G002, G003 | 0 nếu E2 đã chạy |
| A004 | Cổng đủ evidence, từ chối | A001 hoặc F0 | cần thiết kế, có thể cần sinh |
| A003, A005 | Độ sâu động, truy hồi lần hai | cần chạy mới | chưa ước lượng |
| G007 | Adaptive so với Best Fixed | chính sách thắng | 0 nếu chỉ trộn đầu ra đã có |

Đây là lý do nên chạy E2: cùng dữ liệu phục vụ cả đối chứng Stage E và định tuyến Stage F.

**Kỳ vọng thực tế:** C01 chưa được chứng minh hơn C00, nên định tuyến giữa hai bên có thể không cho lợi ích rõ. Kết quả âm vẫn báo cáo.

**Còn phải làm:** đo riêng độ trễ của reranker (batch hiện tại không cho độ trễ từng câu), định nghĩa hòa khi so với Best Fixed. "Không kém hơn" cần biên độ chốt trước; với 73 câu, CI rộng ±0,08–0,09 nên khó chứng minh.

## 8. Stage G: khung tổng hợp

Chưa có kết quả; Validation và Test vẫn đóng.

1. Bảng truy vết: câu hỏi nghiên cứu → thí nghiệm → file niêm phong → kết luận được phép.
2. Diễn biến A → F, mỗi bước ghi cấu hình giữ lại và lý do, gồm cả kết quả âm.
3. Ablation từ Best Fixed: bỏ từng thành phần, ưu tiên dữ liệu đã có.
4. Validation một lần cho Best Fixed và Adaptive đã khóa, rồi Final Test một lần.
5. Giới hạn chung: Gold chưa nghiệm thu, judge là LLM, dùng lại Dev nhiều lần, CPU, mẫu nhỏ.
6. Tách rõ cấu hình nghiên cứu khỏi Public Beta.
