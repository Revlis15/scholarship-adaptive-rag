# Tóm tắt nghiên cứu ScholarLens RAG

`PROVISIONAL_NOT_HUMAN_VALIDATED` · thí nghiệm và đánh giá cuối đã hoàn thành · 24/12/2026

## Câu hỏi

Với kho học bổng và trao đổi quốc tế cho sinh viên HUST, cấu hình RAG nào trả lời đúng và có căn cứ tốt nhất? Chỉ rerank ở những câu khó (Adaptive) có hơn cấu hình cố định không?

## Kết luận

**Chưa xác lập được Adaptive tốt hơn cấu hình cố định.** Trên 66 câu giữ kín, cả ba giả thuyết đều không đạt điều kiện đã khóa.

| Giả thuyết | Chênh GAS Sonnet [CI95] | p Holm | Kết luận |
|---|---|---:|---|
| H1: Adaptive hơn G024 | +0,068 [+0,011; +0,134] | 0,086 | chưa đủ bằng chứng |
| H2: G024 hơn C00 | −0,004 [−0,044; +0,043] | 0,908 | chưa đủ bằng chứng |
| H3: Adaptive không kém G024R quá 0,05 | −0,003, cận dưới một phía −0,071 | – | chưa xác lập |

GAS là tỷ lệ ý bắt buộc được trả lời đúng và có căn cứ trong context, từ 0 đến 1. C00 là RAG dense cơ sở. G024 là C00 với quy tắc từ chối hẹp hơn. G024R là G024 luôn rerank. Adaptive rerank khi hai đoạn đứng đầu có điểm sát nhau.

## Những gì có bằng chứng

- **Embedding quyết định nhiều nhất.** Trên Dev, BGE-M3 hơn E5-small: ΔnDCG@10 +0,175 [+0,096; +0,256]. Dùng E5 hoặc hybrid cũng làm GAS giảm khoảng 0,1.
- **Model sinh 4B kém 8B** trên Dev, theo cả hai judge: −0,118 và −0,119.
- **Rerank tăng Recall@5** trên Dev: +0,082 [+0,014; +0,151], với khoảng 20–30 giây mỗi câu trên CPU.
- **Adaptive giảm việc rerank.** Chỉ 13/66 câu giữ kín được rerank. Thời gian trung bình từ câu hỏi đến prompt là 3,20 giây so với 15,81 giây khi luôn rerank. P95 gần như không đổi (15,95 so với 16,76 giây).

Ba điểm đầu là kết quả thăm dò trên 73 câu Dev.

## Giới hạn quan trọng nhất

- Mẫu giữ kín nhỏ: 66 câu, 48 cụm nguồn. H1 dựa trên 9 câu có điểm khác nhau.
- Mọi điểm do LLM chấm. Human audit: `NOT_CONDUCTED — OWNER DECISION`.
- Cổng kiểm tra lặp ở Validation không đạt và được owner chấp nhận trước khi chấm. Nghiên cứu không tuân thủ hoàn toàn giao thức ban đầu.
- Kết quả không áp dụng cho ScholarLens Public Beta, vốn dùng generator, prompt và kho dữ liệu khác.

Chi phí cloud khoảng 13,55 USD theo giá niêm yết. Đọc tiếp: `RESEARCH_CLOSURE_REPORT.md`, `STATISTICAL_ANALYSIS_SUMMARY.md`.
