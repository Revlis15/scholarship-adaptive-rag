# RP1 · Điểm duyệt Stage D/E trước thực thi

Đề xuất, chưa phê duyệt, chưa chạy. Nguồn tương đối từ evaluation là ../../00_ROADMAP_A-G.md, ../../02_STAGE_B_SYNTHESIS.md, ../../preprocessing/PREPROCESSING_PHASE1_RESULTS.md, ../../../claude_gcp_standardization_20261209/{09_GENERATION_AND_JUDGE_PLAN.md,12_EXPERIMENT_MATRIX_V2.csv}, ../00, ../02, ../06, ../07, ../execution_cpu/{10,11,12}, sol_de/STAGE_D_E_ACCELERATED_EXECUTION_PLAN.md và claude_sonnet/STAGE_DE_METHODOLOGY_NOTES.md. Phần dưới xử lý các điểm còn mở của hai ghi chú cũ. Không coi hàng PROPOSED là lệnh chạy.

## C00 và cách đếm

C00 P00 gồm năm passage E004M dense k=5 theo thứ tự, không có trần evidence 4.096 đã freeze. Không sửa bundle ec629771… hoặc thêm passage. Qwen3 tokenizer.json aeb13307… tại b968826d… trùng pin A–D. token_budget.py kiểm 73 prompt đã render giống nhau ở A–D, tổng 137.608 token chính xác theo profile. Mọi thay đổi checkpoint phải kiểm lại tokenizer và template.

| Thành phần | Nhỏ nhất | Trung bình | Lớn nhất |
|---|---:|---:|---:|
| System riêng |267|267|267|
| Câu hỏi riêng |13|25,89|46|
| Câu hỏi có thẻ |19|31,89|52|
| Prompt không có evidence, gồm template, system, câu hỏi |303|315,89|336|
| Text passage rời theo profile cũ |769|1.484,04|2.122|
| Evidence đã render, gồm thẻ, escape và phân cách |849|1.569,15|2.206|
| Prompt đầy đủ |1.165|1.885,04|2.523|

Đề xuất dùng trần **4.096 token evidence đã render** chung. Với tokenizer pinned, add_special_tokens=False, đếm prompt đầy đủ trừ prompt cùng template chỉ có câu hỏi và system. Không cộng các phần đã đếm lồng nhau. Cửa sổ 8.192, output 512, thinking off, còn tối thiểu 3.248. Kể cả mức 6.000 của G021 và cap 800 của G028 vẫn phải kiểm lại từng prompt trước khi chạy. Nếu đổi template, đo lại overhead.

C00 giữ nguyên byte. C01 R30 và C11 TOK512+R30 lấy tiền tố dài nhất của top-5 theo ranking gốc còn vừa trần. Dừng trước passage vượt trần, không cắt giữa passage, bỏ qua rồi lấy passage sau, đệm, hoặc tự bổ sung tài liệu. Ghi số token, k thực dùng, ID bị loại, thiếu evidence và finish reason. Nếu không vừa một passage, dừng kiểm tra khả năng thực thi trước freeze. Với evidence thiếu về nội dung, giữ câu và áp dụng abstention như protocol. Cùng trần không đảm bảo cùng độ dài thực. Báo phân bố độ dài mỗi cấu hình và số lần trần có tác dụng. Phân tích phụ tùy duyệt có thể dùng trần theo từng câu bằng chi phí render C00(q) cho cả ba, không thay thế so sánh chính.

V2.1 và validator V2 chỉ hỗ trợ E1–E5. Không thể chấm k=8/10 nguyên trạng. Giữ C00 k=8/10, C01 k=8 và các k C11 lớn hơn 5 ở danh sách cần amendment, test và hiệu chuẩn lại nếu chủ sở hữu yêu cầu chấm. C01 k=3 là phân tích phụ khả thi. Không cắt nhãn hoặc gộp passage để né giới hạn.

## Cache và ma trận

Ba rankings đã kiểm SHA với Stage B, 73 qid duy nhất mỗi file. Dùng chunk_top10 của evidence/main (C00), rerank.chunk_top10 của br2/evidence/d30_main và br6/evidence/c11_main (C01, C11). Hai R30 đều 30 cặp/câu, đủ 10 kết quả, không đổi giới hạn reranker. B-R5/B-R6 cùng 293 chunk, chunk_ids_sha256 c39cc8be…, chunking_hash d582fb62…. Chưa xác nhận bản text TOK512 cho packing. Phải đối chiếu byte, membership, thứ tự, split, version và provenance trước khi dùng. Không cần truy hồi/rerank mới cho ba ranking đó nếu khớp, tiết kiệm hai lượt 2.190 cặp R30. Nếu không khớp, dừng xin duyệt riêng. B-R6 có hạn chế truncation reranker 59%. P02 là nhánh riêng, lợi ích tập trung ở một tài liệu và giảm đa dạng, không thay P00.

| ID | Thiết kế | Số điều kiện |
|---|---|---:|
| G000–004 | Closed book, E000, E001L, E002R hoặc E021H, E004M. P1. Phải khóa biến thể hybrid, xác nhận baseline closed book và quy tắc GAS khi không có evidence |5|
| G005 | P2, E004Q đã hoàn thành retrieval. Kiểm qid, P00, corpus, chunk, checkpoint, ranking, SHA. Không coi E004Q4 hay best Wave 3 chưa xác định là tương đương |1|
| G006 | P1, tổ hợp retrieval cố định B4/B5 làm neo trước G027–028, không mặc định là Best Fixed cuối cùng |1|
| G007 | P2, phụ thuộc A001–003 Stage F, hoãn qua F. Không đưa Adaptive vào lựa chọn Fixed |1|
| G020 | P3, 0 / 0,3 / 0,7 mỗi mức 3 seed theo 09. Giữ cả ba lần greedy, không giả định độc lập. Đề xuất 20261209, 20261210, 20261211, chỉ thay top-p/k ở T>0 nếu freeze thêm |9|
| G021–022 | P3, 1.500/3.000/6.000 và rank/reversed/document-grouped |6|
| G023–024 | P2, hai yêu cầu citation và hai mức abstention |4|
| G025–026 | P3, thinking on/off và Q4_K_M/Q8_0. Cần model hỗ trợ, weight và runtime riêng, không dùng lại W8A16 |4|
| G027–028 | P2/P3, grounded-v2/extract-then-answer/checklist-eligibility và cap 256/400/800 |6|

Ma trận 31 lượt × 73 = 2.263 chỉ tính 3 lượt G020. Tài liệu 09 nêu rõ mỗi mức 3 seed nên cộng 6 × 73 = 438 thành 37 × 73 = 2.701. Không chạy G007 trước F, còn 36 × 73 = 2.628 trong kịch bản đủ hàng V2. Đây là số danh nghĩa, chưa cộng biến thể RP1 ngoài V2 hoặc trừ trùng. Không có phép ánh xạ tự động từ G006 sang cả C01 và C11. Thêm 73 cho mỗi điều kiện RP1 chưa được đại diện, trừ 73 cho mỗi trùng xác minh được. Không đánh đồng cap 400 trong V2 với 512 ở C. So khớp revision, runtime, seed, decoding, toàn bộ prompt và context theo qid trước khi memoize, không đếm bản sao như mẫu mới.

**Đề xuất tối thiểu theo khối, không tự hủy hàng nào.** Đầu tiên so C00/C01/C11 tại 4.096, baseline C00. Sau khi khóa context, G021 ba mức, G023 và G024 mỗi nhóm dùng lại policy gốc và thêm một policy mới. Như vậy 3+3+1+1=8 điều kiện khác nhau nếu xác nhận policy gốc. Khi C00 tái sử dụng đủ cả 73+10 generation và judgment chính hợp lệ, còn 7 điều kiện mới. Nếu chỉ tái sử dụng generation, tính lại judgment cho toàn bộ 8. G021 có thể trùng về byte khi trần không chạm. Mỗi pha phải freeze trước và chỉ so biến đã chỉ định. Các đối chứng P1, G005, G020/022/025–028, biến thể k và P02 vẫn trong sổ kế hoạch chờ xác nhận bắt buộc hay bổ sung. Ưu tiên P1/P2/P3 không tự xác định nghĩa vụ. Không công bố hoàn thành toàn ma trận từ khối tối thiểu.

## Dự toán và lịch

Giả định lặp như C, 10 generation/điều kiện và 30 judge repeat trên mỗi tập freeze độc lập, mọi main hợp lệ. Tổng cho N điều kiện mới và W tập là 83N generation và 73N+30W mỗi judge. Trừ số J000 INVALID khỏi dispatch chứ không khỏi mẫu GAS. Quy tắc lặp và phân tầng mới phải được duyệt trước, không lấy mẫu Stage C áp vào ID mới.

| Kịch bản | Main mới | Generation gồm lặp | Mỗi judge | CPU giờ | USD tham chiếu |
|---|---:|---:|---:|---:|---:|
| Context, tái dùng C00, W=1 |146|166|176|0,77|0,82|
| Tối thiểu, tái dùng C00, W=2 |511|581|571|2,33|2,17|
| Tối thiểu không trừ reuse, W=2 |584|664|644|2,59|2,35|
| V2 36 điều kiện trước F, W=2 |2.628|2.988|2.688|9,91|7,29|
| V2 đủ cả G007, giả sử W=3 |2.701|3.071|2.791|10,42|7,94|

Dùng B làm proxy, 799,92+140,77 s/lượt và dự phòng 900 s/đợt gồm staging/load/cleanup, VM 0,65291352 USD/h và 150 GiB × 0,11/730 USD/h, cộng 0,30 USD/đợt dự phòng storage, operations, transfer theo 11. Làm tròn. Không phải báo giá hay trần bảo đảm. Chỉ gồm CPU tương đương C, dùng cache, không embedding mới, không phí API trên thuê bao sẵn có. V2 gốc đề cập GPU, cần amendment riêng nếu dùng CPU và xác thực giá, tải, RAM (B đỉnh 30,41 GiB ở C), thời hạn tự hủy, lưu trữ và quyền trước khi chi. Không dùng dư ngân sách C. GGUF, thinking, thay model, tăng chiều dài, retry, quota chờ và lưu trữ kéo dài có thể làm sai dự toán. Chưa có giá all-in xác minh cho các nhánh này.

Tốc độ thực đo 395 Sol trong 7.569,56 s qua hai đợt hoạt động và 395 Sonnet trong 840 s. Tối thiểu 571 lượt mỗi bên mất khoảng 3,38 giờ chấm tuần tự, cộng 2,33 giờ CPU. Với 2.688 lượt mỗi bên là 15,90 giờ chấm cộng 9,91 giờ CPU, chưa tính quota, phê duyệt, đóng băng, QA và phân tích. Không giữ VM trong lúc chờ. Không bảo đảm 48 giờ.

## Stage E và điểm duyệt

Không tìm thấy tie-break định lượng riêng cho E trong roadmap, synthesis, 09 và V2. Dưới đây là đề xuất tiền nghiệm, chưa áp dụng. Chỉ Dev, chỉ fixed. Phải khóa danh sách đối chứng trước mỗi khối, đủ 73 ID, hai seal, J000, calibration và kiểm tra kỹ thuật. Áp dụng failure và GAS theo 07, không bỏ câu GAS=0, không chọn khi có thiếu dữ liệu. Sonnet chính, Sol độc lập. Chỉ thăng hạng nếu CI95 của chênh GAS chính với neo có cận dưới >0. Nếu Sol cho CI hoàn toàn âm hoặc J000 mâu thuẫn cần rà soát, ghi chưa xác lập, không thăng hạng. So từng cặp đã khai báo trước bằng 10.000 bootstrap seed 1103. Không gộp hai judge, không suy tương đương. Nếu nhiều ứng viên vượt neo thì yêu cầu dẫn đầu rõ theo GAS trong các đối chiếu đầu bảng khai báo trước. Nếu không rõ giữ neo đơn giản, không dùng chi phí thay cho bằng chứng chất lượng. Báo riêng độ lặp, lỗi kỹ thuật, token, thời gian và độ phức tạp. Chỉ phân xử các triển khai có cùng byte đầu ra bằng ít lỗi hơn, nhiều token-repeat trùng hơn, ít token hơn, thời gian batch thấp hơn rồi ít bước hơn. Nếu vẫn hòa giữ neo. Freeze một cấu hình Dev trước G, không dùng Validation/Test để chọn.

**Cần owner chốt** với G010B đã được giữ lại ở Stage C gồm runtime, ma trận tối thiểu trước hay toàn bộ đối chứng bắt buộc, mapping G006, k và trần 4.096, xử lý >5 nguồn, bộ seed và các policy cụ thể, reuse judgment hay chỉ generation, số đợt và sampling lặp, tiêu chí E và hiệu chỉnh đa so sánh, ngân sách mới và giới hạn tự hủy. Đề xuất chỉ mở khối context trước với trần riêng 1,50 USD cho B nếu xác minh được cache và giá, không tự mở khối sau. Chưa có lệnh chi tiêu nào được cấp.
