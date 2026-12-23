# Stage G: báo cáo đánh giá cuối · 24/12/2026

`PROVISIONAL_NOT_HUMAN_VALIDATED` · 66 câu held-out (Validation 30, Test 36) · corpus học bổng HUST

> Phân tích gộp đã định trước, nhưng được thực hiện với **một sai lệch giao thức** ở cổng lặp của Validation (`PROTOCOL_DEVIATIONS_V2.md`, D1). Nghiên cứu này không tuân thủ hoàn toàn giao thức ban đầu.

## 1. Kết luận

**Không giả thuyết nào được xác lập.** Adaptive có tín hiệu tốt hơn G024 ở cả hai judge, nhưng không đạt điều kiện đã khóa.

| Giả thuyết | Chênh GAS Sonnet [CI95] | p gốc → Holm | Luna (trung vị) [CI95] | Kết luận |
|---|---|---|---|---|
| **H1** Adaptive hơn G024 | +0,068 [+0,011; +0,134] | 0,043 → **0,086** | +0,071 [+0,008; +0,141] | **Chưa đủ bằng chứng** |
| **H2** G024 hơn C00 | −0,004 [−0,044; +0,043] | 0,908 → 0,908 | 0,000 [−0,049; +0,046] | **Chưa đủ bằng chứng**; ước lượng gần 0 |
| **H3** Adaptive không kém G024R quá 0,05 | −0,003, cận dưới một phía **−0,071** | – | −0,001 | **Chưa xác lập**: cận dưới thấp hơn −0,05 |

- **H1:** CI theo câu không chứa 0, nhưng p sau hiệu chỉnh lớn hơn 0,05. Theo quy tắc đã khóa thì không được nói Adaptive tốt hơn. Khi tính theo cụm nguồn, CI là [−0,009; +0,165], chứa 0.
- **H2:** lợi thế +0,043 của G024 trên Dev **không lặp lại**. G024 vẫn là "Best Fixed" theo quy tắc chọn trên Dev, nhưng dữ liệu held-out không cho thấy nó hơn C00.
- **H3:** vế giảm rerank đạt (13/66 câu so với 66/66); vế không kém về chất lượng chưa đạt.
- "Chưa đủ bằng chứng" không có nghĩa là các cấu hình tương đương.

## 2. So sánh bốn cấu hình

GAS trung bình, Sonnet / Luna trung vị:

| Cấu hình | Validation | Test | Gộp |
|---|---:|---:|---:|
| C00 | 0,464 / 0,422 | 0,389 / 0,345 | 0,423 / 0,380 |
| G024, Best Fixed | 0,467 / 0,411 | 0,380 / 0,354 | 0,419 / 0,380 |
| G024R, luôn rerank | 0,592 / 0,494 | 0,407 / 0,416 | 0,491 / 0,452 |
| Adaptive | 0,600 / 0,544 | 0,394 / 0,373 | 0,487 / 0,451 |

Chênh lệch theo Sonnet [CI95]; Dev lấy từ F1 và Stage E, không gộp:

| | Dev | Validation | Test | Gộp held-out |
|---|---|---|---|---|
| Adaptive − G024 | +0,022 [−0,038; +0,082] | +0,133 [+0,017; +0,267] | **+0,013 [−0,006; +0,039]** | +0,068 [+0,011; +0,134] |
| G024 − C00 | +0,043 [+0,001; +0,092] | +0,003 [−0,064; +0,092] | −0,009 [−0,056; +0,039] | −0,004 [−0,044; +0,043] |
| Adaptive − G024R | +0,047 [−0,015; +0,112] | +0,008 [−0,117; +0,144] | −0,013 [−0,119; +0,089] | −0,003 [−0,085; +0,079] |
| G024R − G024 | −0,025 [−0,112; +0,063] | +0,125 [−0,067; +0,306] | +0,026 [−0,079; +0,132] | +0,071 [−0,029; +0,175] |

**Phần lớn lợi ích của Adaptive đến từ Validation.** Trên Test, chênh lệch chỉ là +0,013 (Sonnet) và +0,019 (Luna).

Luna theo từng tập, Adaptive − G024: Validation +0,133 [0,000; +0,283]; Test +0,019 [0,000; +0,051].

### Chỉ số phụ, Sonnet, gộp 66 câu

| | C00 | G024 | G024R | Adaptive |
|---|---:|---:|---:|---:|
| Từ chối sai (59 câu trả lời được) | 8 | 9 | **3** | 8 |
| Trả lời câu không có đáp án (7 câu) | 3 | 3 | 4 | 3 |
| Ý không có căn cứ / tổng số ý | 19/129 | 21/125 | 16/121 | 15/119 |
| Ý trái với nguồn | 7 | 7 | 3 | 3 |
| Trích dẫn hỗ trợ đúng | 82,7 % | 80,6 % | 83,2 % | 87,0 % |

Các số này chỉ mô tả, không kiểm định.

## 3. Đánh đổi chất lượng và hiệu năng

Đo trực tiếp từ câu hỏi đến khi có prompt, trên VM CPU 8 vCPU, tuần tự:

| | Rerank | Trung bình | Trung vị | p95 |
|---|---:|---:|---:|---:|
| **Validation** (30 câu): G024 | 0 % | 0,12 s | 0,13 s | 0,13 s |
| G024R | 100 % | 15,73 s | 15,76 s | 16,88 s |
| Adaptive | 23,3 % | 3,78 s | 0,13 s | **16,39 s** |
| **Test** (36 câu): G024 | 0 % | 0,13 s | 0,13 s | 0,14 s |
| G024R | 100 % | 15,87 s | 16,01 s | 16,76 s |
| Adaptive | 16,7 % | 2,71 s | 0,13 s | **15,95 s** |
| **Gộp** (66 câu): G024 | 0 % | 0,13 s | 0,13 s | 0,14 s |
| G024R | 100 % | 15,81 s | 15,88 s | 16,76 s |
| Adaptive | 19,7 % | 3,20 s | 0,13 s | **15,95 s** |

- Adaptive giảm thời gian trung bình so với luôn rerank, nhưng **p95 gần như không giảm**: câu nào được rerank vẫn chờ khoảng 16 giây.
- Adaptive **tốn hơn** G024: trung bình 3,20 s so với 0,13 s.
- Đây không phải độ trễ end-to-end: chưa gồm thời gian sinh câu trả lời, và số đo trên CPU không suy ra cho GPU.

**Nên dùng cấu hình nào?** Dữ liệu này không chọn ra được một cấu hình thắng. Nếu ưu tiên đơn giản và nhanh, C00 hoặc G024 là đủ, vì không có bằng chứng G024 hơn C00. Adaptive là hướng đáng kiểm tiếp với mẫu lớn hơn, chưa phải kết quả để triển khai.

## 4. Phân tích độ nhạy

| Phân tích | H1 | H2 | H3 |
|---|---|---|---|
| Chính thức (Luna trung vị ba lượt) | chưa | chưa | chưa |
| Luna chỉ lượt đầu | chưa | chưa | chưa |
| Luna trung bình ba lượt | chưa | chưa | chưa |
| Bỏ 4 câu có nguồn dùng chung (còn 62) | chưa, Holm 0,086 | chưa | chưa |
| CI theo 48 cụm nguồn | chứa 0 | chứa 0 | cận dưới −0,069 |

Kết luận không đổi ở phân tích nào.

**Quan sát sau khi mở nhãn, không phải kiểm định:** ở 13 câu được chọn rerank, GAS Sonnet tăng trung bình 0,345; ở 53 câu còn lại, luôn rerank chỉ đổi +0,004 (9 câu tăng, 8 câu giảm). Điều này hợp với ý tưởng rerank có chọn lọc, nhưng chỉ dựa trên 13 câu.

## 5. Kết quả âm

1. G024 không hơn C00 trên held-out, dù thắng trên Dev.
2. Adaptive không đạt điều kiện vượt G024, và gần như không có lợi ích trên Test.
3. Chưa chứng minh được Adaptive không kém luôn rerank trong biên 0,05.
4. Adaptive không giảm p95 so với luôn rerank.
5. Từ các Stage trước: hybrid và E5 kém dense BGE-M3; định tuyến BM25/hybrid theo từ khóa (A002) không có lợi; F0 chưa xác lập với tín hiệu chính; context rút gọn ở Stage D chưa xác lập hơn C00; Generator A kém B.

## 6. Giới hạn

**Thống kê**
- Chỉ 66 câu và 48 cụm nguồn. Với mẫu này chỉ phát hiện được chênh lệch khoảng 0,07.
- H1 dựa trên 9 câu có điểm khác nhau (7 tăng, 2 giảm). Một hai câu đổi điểm có thể đổi p.
- Khoảng tin cậy và phép kiểm cho hai tín hiệu khác nhau ở H1 (CI không chứa 0, p hiệu chỉnh > 0,05). Quy tắc khóa trước đòi cả hai.

**Judge**
- Chưa có người xác nhận. Human audit 30 câu còn chờ, chỉ kiểm Sonnet và Sol ở Stage E, không kiểm Luna.
- Sonnet chấm lại trùng 19/20 câu, lệch trung bình 0,025.
- Luna: ba lượt trùng nhau ở 136/168 câu (81 %), biên độ trung bình 0,087; 15 câu bất đồng về từ chối. Trung vị ba lượt khi chấm lại trùng 19/20.
- Sonnet và Luna trùng điểm 124/168 câu (74 %), lệch trung bình 0,096. Hai judge đều là LLM nên có thể cùng thiên lệch.

**Tái lập khi sinh**

| Câu lặp giống từng token | C00 | G024 | G024R | Cổng 9/10 theo cấu hình |
|---|---:|---:|---:|---|
| Validation | 10/10 | 4/5 | 4/5 | C00 đạt; **G024/G024R không đạt (8/10)** |
| Test | 9/10 | 4/5 | 5/5 | đạt cả hai (9/10, 9/10) |

- Kết quả T1 của Validation vẫn là **FAIL**; số Test không thay đổi điều đó.
- Chỉ output chính được chấm. Output lặp được giữ lại, không dùng để thay thế.
- Gộp lô động là nguyên nhân giả định, chưa xác minh.
- Biến động khi sinh là nguồn bất định thêm mà bootstrap theo câu hỏi không tách được. CI ở trên vì vậy có thể còn hẹp.

**Phạm vi:** một corpus, một generator, một bộ câu hỏi. Không suy ra cho ScholarLens Public Beta, vốn là hệ thống riêng.

## 7. Thực thi và chi phí

| | |
|---|---|
| Sinh ở Test | 107 chính + 20 lặp; đủ 36 câu × 4 nhánh |
| Cổng bắt buộc ở Test | T1 đủ câu, T2, T3, T4, T5: đạt |
| Chấm | 188 câu: Sonnet 188, Luna 564; không lượt lỗi, không chấm lại |
| Mở nhãn | một lần, sau khi khóa cả bốn bộ điểm |
| Kiểm độc lập | điểm trung bình, trung vị, Holm và kết luận trùng khớp; CI lệch tối đa 0,003 do lấy mẫu ngẫu nhiên khác nhau |
| Chi phí GCP | Validation khoảng 0,67/0,90 USD; Test khoảng **0,61/1,00 USD**. Giá niêm yết, không phải hóa đơn |
| Dọn dẹp | không còn VM, đĩa, IP, snapshot; quyền tạm đã gỡ, policy trùng bản trước khi chạy |
