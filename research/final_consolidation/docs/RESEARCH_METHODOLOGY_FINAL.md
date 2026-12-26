# Phương pháp nghiên cứu

`PROVISIONAL_NOT_HUMAN_VALIDATED` · hình 2 và 9

## 1. Thiết kế

Nghiên cứu đi qua bảy Stage. Mỗi Stage thay đổi một phần của hệ thống và giữ nguyên phần còn lại.

| Stage | Phần thay đổi | Kết quả chuyển tiếp |
|---|---|---|
| A | embedding, chunking, dense so với BM25 và hybrid | E004M: BGE-M3 dense, chunk 1.200 ký tự |
| B | rerank, trọng số trộn, chunk theo token, tiền xử lý | ứng viên R30 và TOK512+R30 cho Stage D |
| C | generator | G010B: Qwen3-8B BF16 |
| D | context đưa vào prompt | giữ C00: 5 đoạn dense |
| E | chính sách prompt và đối chứng truy hồi | G024, gọi là Best Fixed theo quy tắc chọn |
| F | định tuyến rerank | Adaptive, ngưỡng khóa |
| G | xác nhận trên dữ liệu giữ kín | H1, H2, H3 |

**Tách dữ liệu.** Stage A–F chỉ dùng 73 câu Dev. Validation (30) và Test (36) chỉ mở ở Stage G, sau khi khóa ngưỡng, prompt, model, mã phân tích và giả thuyết.

## 2. Cấu hình dùng ở Stage G

| Thành phần | Giá trị |
|---|---|
| Embedding | BAAI/bge-m3, revision `57aacf85…`, tối đa 512 token |
| Chunk | 1.200 ký tự, không chồng lấn, 438 chunk |
| Truy hồi | dense, 50 ứng viên, 5 đoạn vào prompt |
| Rerank (G024R, Adaptive) | bge-reranker-v2-m3 trên 30 đoạn đầu |
| Generator | Qwen/Qwen3-8B BF16, revision `b968826d…`, thinking tắt |
| Sinh | greedy, seed 20261209, tối đa 512 token, cửa sổ 8.192, evidence tối đa 4.096 token |
| Runtime | vLLM 0.34.0 trên CPU |

**Quy tắc Adaptive:** rerank khi cosine hạng 1 trừ cosine hạng 2 nhỏ hơn 0,0089153. Ngưỡng học trên 73 câu Dev với điểm Sonnet, theo cách chia fold; sau đó học lại trên toàn Dev và khóa.

## 3. Thước đo

**Truy hồi:** nDCG@10 (chính), Recall@5, MRR@10, ở cấp tài liệu.

**Trả lời: Grounded Answer Score (GAS)**, tính từng câu, từ 0 đến 1.

- Câu có đáp án: trung bình trên các ý bắt buộc. Ý đúng và có căn cứ trong context được 1, đúng một phần được 0,5, còn lại 0.
- Câu cần từ chối: 1 nếu từ chối phù hợp, 0 nếu không.
- Lỗi sinh được tính 0, không loại khỏi mẫu.

**Phụ:** faithfulness, độ đúng trích dẫn, từ chối sai, trả lời khi thiếu bằng chứng, độ dễ dùng tiếng Việt, thời gian từ câu hỏi đến prompt.

## 4. Chấm điểm

- Judge chính: Claude Sonnet, một lượt.
- Judge độc lập: Sol ở Stage C–E; Luna từ F1. Ở Stage G, điểm Luna là trung vị ba lượt.
- Mã nhánh được ẩn; mỗi câu chấm ở một phiên cách ly. Ở Stage G, mọi nhánh của 66 câu chấm trong một đợt trộn, và nhãn nhánh mở một lần sau khi khóa điểm.
- Không gộp điểm giữa các judge. Điểm Luna không so trực tiếp với điểm Sol.

## 5. Thống kê

Chi tiết ở `STATISTICAL_ANALYSIS_SUMMARY.md`. Phân tích xác nhận gộp 66 câu, dùng bootstrap ghép cặp, kiểm định đổi dấu, và Holm cho H1 và H2. Biên của H3 là 0,05, khóa trước khi mở dữ liệu. Biên này **chưa** được xác nhận là mức có ý nghĩa với người dùng.

Validation chỉ là cổng kỹ thuật: không tính GAS trước khi Test sinh xong. Nhờ vậy phân tích gộp không cần hiệu chỉnh cho nhiều lần xem điểm.

## 6. Tính toàn vẹn

Mỗi Stage có manifest SHA-256. Khi đóng nghiên cứu, toàn bộ manifest được băm lại và khớp (`RESEARCH_CLOSURE_REPORT.md`). Các sai lệch giao thức nằm ở `PROTOCOL_DEVIATION_REGISTER.md`.
