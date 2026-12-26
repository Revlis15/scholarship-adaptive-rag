# Stage G: bảng truy vết (đang cập nhật) · 24/12/2026

Tất cả trên 73 câu Dev, PROVISIONAL_NOT_HUMAN_VALIDATED. Dòng chưa xong để trống, không điền trước.

| Câu hỏi | Thí nghiệm | Bằng chứng | Kết luận được phép | Không được kết luận |
|---|---|---|---|---|
| Embedding nào truy hồi tốt? | Stage A: E000, E004M, E004Q | `gcp_stage_a_20261209/85_…` | BGE-M3 hơn E5: ΔnDCG@10 +0,175 [0,096; 0,256] | Qwen3 hơn hoặc bằng BGE-M3; E004Q chưa tái lập được giữa các host |
| BM25 hay hybrid có hơn dense? | E001L, E002R, E021H, B-R4 | Stage A 85; `02_STAGE_B_SYNTHESIS.md` | Hybrid 0,5/0,5 kém dense BGE-M3; không trọng số nào thử được hơn dense | Hybrid luôn kém với corpus khác |
| Rerank có ích cho truy hồi? | B-R1, B-R2, B-R6 | `02_STAGE_B_SYNTHESIS.md` | Recall@5 tăng có bằng chứng trên Dev; tốn khoảng 20–37 s/câu trên CPU | nDCG tăng chắc chắn ở R30 |
| Generator nào tốt nhất? | Stage C: G010A–E | `STAGE_C_RESEARCH_FREEZE.sha256` 77e8fec1… | A kém B; giữ B theo mặc định | B, C, D, E tương đương |
| Context tốt hơn có cho câu trả lời tốt hơn? | Stage D: C00, C01, C11 | `STAGE_D_RESEARCH_FREEZE.sha256` 514ff93b… | Chưa xác lập C01 hay C11 hơn C00 | Ba context tương đương |
| Tham số sinh và đối chứng truy hồi | Stage E: G021, G023, G024, G001–G003, G005 | `STAGE_E_RESEARCH_FREEZE.sha256` 452234bb… | G024 được chọn theo quy tắc đã khóa (ΔGAS Sonnet +0,0431 [+0,0008; +0,0916]); E5 và hybrid kém C00 ở cả hai judge, BM25 kém theo Sonnet | G024 tốt hơn C00 một cách chắc chắn (Sol không xác nhận); G021, G023, G005 tương đương C00 |
| Rerank có chọn lọc có ích? | F0 | `stage_f/F0_REPORT.md` | Chưa xác lập với tín hiệu chính | Rerank có chọn lọc hiệu quả; giảm độ trễ; `margin15` đã được xác nhận |
| Tín hiệu từ khóa có chọn được câu nên dùng BM25/hybrid? | A002 | `stage_f/a002/A002_REPORT.md` | Không có bằng chứng với tín hiệu đã thử (chính: −0,0103 ở cả hai judge) | BM25/hybrid vô ích với corpus khác |
| Adaptive có hơn Best Fixed? | F1 (G024, G024R), G007 | `stage_f/F1_REPORT.md` | Đủ điều kiện vào Validation; chưa xác lập lợi ích (Sonnet +0,022 [−0,038; +0,082], Luna +0,035 [−0,021; +0,095]) | Adaptive tốt hơn hoặc rẻ hơn G024; giảm độ trễ end-to-end; luôn rerank có lợi hay có hại |
| Kết quả có tổng quát hóa? | V001, T900 | `stage_g/VALIDATION_REPORT.md`; T900 chưa mở | V001 sinh đủ 4 nhánh × 30 câu; rerank 7/30; cổng lặp T1 không đạt ở G024/G024R (8/10) | Mọi kết luận về chất lượng: chưa chấm, chưa tính GAS |

**Khung báo cáo cuối:** (1) câu hỏi và dữ liệu; (2) giao thức, judge, cách chống thiên lệch; (3) kết quả A–F gồm cả kết quả âm; (4) Best Fixed và Adaptive; (5) Validation, Test; (6) giới hạn; (7) tách biệt với Public Beta; (8) phụ lục hash và chi phí.
