# Đóng góp của nghiên cứu

`PROVISIONAL_NOT_HUMAN_VALIDATED`

## Đóng góp

1. **Bộ dữ liệu đánh giá RAG tiếng Việt cho học bổng và trao đổi quốc tế của HUST.** 105 tài liệu, 139 câu hỏi, ý bắt buộc và phán quyết liên quan, gồm cả câu cần từ chối và câu có nguồn mâu thuẫn.
2. **So sánh có kiểm soát từng thành phần RAG** trên cùng corpus: embedding, chunking, trộn điểm, rerank, tiền xử lý, generator, context, chính sách prompt.
3. **Chính sách rerank có chọn lọc đơn giản.** Chỉ dùng chênh lệch cosine giữa hai đoạn đầu, không gọi thêm model để quyết định. Trên tập giữ kín, nó rerank 19,7 % số câu.
4. **Quy trình đánh giá có khóa trước:** ẩn nhánh, mở nhãn một lần, hai judge, sổ sai lệch, và báo cáo cả kết quả âm.

## Bằng chứng theo mức

| Mức | Kết quả |
|---|---|
| **Có bằng chứng trên Dev** (CI không chứa 0, chưa hiệu chỉnh đa so sánh) | BGE-M3 hơn E5 về nDCG@10; RRF 0,5/0,5 kém dense; rerank 50 tăng Recall@5; Qwen3-4B kém Qwen3-8B theo cả hai judge; truy hồi E5 và hybrid làm GAS giảm theo cả hai judge |
| **Đo trực tiếp trên tập giữ kín** | Adaptive rerank 13/66 câu; thời gian trung bình đến prompt 3,20 s so với 15,81 s |
| **Thăm dò, bằng chứng mỏng** | TOK512 + rerank 30; header tài liệu (lợi ích dồn vào một tài liệu); G024 trên Dev; gpt-oss-20b |
| **Kết quả âm hoặc không lặp lại** | Lợi thế G024 không lặp lại; định tuyến từ khóa A002 không có lợi; header sai làm giảm nDCG; Adaptive không giảm p95 |
| **Không đủ bằng chứng** | H1, H2, H3; generator C và D so với B; C01 và C11 so với C00; Qwen3-Embedding so với BGE-M3; BM25 trong GAS theo judge Sol |

## Không phải đóng góp của nghiên cứu

- Chưa chứng minh Adaptive tốt hơn, tương đương hay rẻ hơn cấu hình cố định.
- Chưa chứng minh giảm độ trễ end-to-end.
- Kết quả không nói gì về chất lượng của ScholarLens Public Beta.
