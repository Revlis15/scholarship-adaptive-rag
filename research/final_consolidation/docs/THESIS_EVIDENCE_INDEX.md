# Chỉ mục bằng chứng cho luận văn

Đường dẫn "R/" là `research_profile_20261215/`; "A/" là `gcp_stage_a_20261209/`. Cột cuối là cách viết sai cần tránh.

| # | Nhận định dùng trong luận văn | Số liệu | Nguồn gốc | Hình | Không được viết |
|---|---|---|---|---|---|
| 1 | BGE-M3 truy hồi tốt hơn E5-small trên Dev | ΔnDCG@10 +0,175 [+0,096; +0,256] | A/85 | 4 | BGE-M3 tốt nhất cho tiếng Việt nói chung |
| 2 | Chưa phân biệt được Qwen3-Embedding với BGE-M3 | +0,012 [−0,034; +0,060] | A/85 | 4 | hai model tương đương |
| 3 | Trộn BM25 theo tỷ lệ 0,5/0,5 kém dense | −0,091 [−0,172; −0,012] | A/85 | 5 | hybrid luôn kém |
| 4 | Rerank 50 tăng Recall@5 trên Dev | +0,082 [+0,014; +0,151] | R/01_RP1_B-R1 | 5 | rerank chắc chắn tăng nDCG |
| 5 | Header tài liệu tăng nDCG, nhưng dồn vào một tài liệu | +0,080; bỏ tài liệu đó còn +0,007 | R/preprocessing | – | header có lợi nói chung |
| 6 | Qwen3-4B kém Qwen3-8B | −0,118; Sol −0,119 | R/stage_c | 6 | model lớn hơn luôn tốt hơn |
| 7 | Chưa xác lập C01 hoặc C11 hơn C00 | +0,046; +0,011, CI chứa 0 | R/stage_d | 7 | ba context như nhau |
| 8 | G024 được chọn làm Best Fixed trên Dev | +0,043 [+0,001; +0,092]; Sol không xác nhận | R/stage_e | 8 | G024 tốt hơn C00 |
| 9 | Truy hồi E5 hoặc hybrid làm GAS giảm | −0,106; −0,110 | R/stage_e | 8 | – |
| 10 | Định tuyến từ khóa không có lợi | −0,010 [−0,031; 0] | R/stage_f/a002 | – | định tuyến vô ích |
| 11 | Adaptive đủ điều kiện để kiểm tra | +0,022 [−0,038; +0,082] trên Dev | R/stage_f/F1 | 10 | có hiệu quả trên Dev |
| 12 | H1 chưa đủ bằng chứng | +0,068; Holm 0,086 | R/stage_g | 12 | tốt hơn; gần có ý nghĩa |
| 13 | H2 chưa đủ bằng chứng; lợi thế Dev không lặp lại | −0,004; p 0,908 | R/stage_g | 10, 12 | G024 bằng C00 |
| 14 | H3 chưa xác lập | cận dưới −0,071 | R/stage_g | 12 | không kém |
| 15 | Adaptive rerank ít hơn | 13/66 câu | R/stage_g | 14 | luôn khoảng 20 % ở dữ liệu khác |
| 16 | Thời gian trung bình đến prompt giảm so với luôn rerank | 3,20 so với 15,81 s | R/stage_g/LATENCY_POOLED | 13 | giảm độ trễ end-to-end; rẻ hơn G024 |
| 17 | Judge ổn định vừa phải | Sonnet 19/20; Luna ba lượt 136/168 | R/stage_g | 15 | judge đã được con người xác nhận |
| 18 | Chi phí khoảng 13,55 USD | theo giá niêm yết | các sổ chi phí | 16 | chi phí trên hóa đơn |

Bằng chứng về sản phẩm nằm ở `thesis/PRODUCT_IMPLEMENTATION_NARRATIVE.md` và gói release candidate. Không dùng nó làm bằng chứng cho kết quả nghiên cứu.
