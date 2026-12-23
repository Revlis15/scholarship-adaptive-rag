# Bảng truy vết nghiên cứu, bản cuối · 24/12/2026

PROVISIONAL_NOT_HUMAN_VALIDATED. Dòng 1–9 dựa trên 73 câu Dev; dòng 10–13 trên 66 câu held-out.

| # | Câu hỏi | Thí nghiệm | Bằng chứng | Kết luận được phép | Không được kết luận |
|---|---|---|---|---|---|
| 1 | Embedding nào truy hồi tốt? | Stage A | `gcp_stage_a_20261209` | BGE-M3 hơn E5: ΔnDCG@10 +0,175 [0,096; 0,256] | Qwen3 hơn hoặc bằng BGE-M3 |
| 2 | BM25, hybrid có hơn dense? | E001L, E002R, E021H, B-R4 | `02_STAGE_B_SYNTHESIS.md` | Hybrid 0,5/0,5 kém dense; không trọng số nào đã thử hơn dense | Hybrid luôn kém |
| 3 | Rerank có ích cho truy hồi? | B-R1, B-R2, B-R6 | `02_STAGE_B_SYNTHESIS.md` | Recall@5 tăng trên Dev, tốn nhiều thời gian CPU | nDCG tăng chắc chắn |
| 4 | Generator nào? | Stage C | `STAGE_C_RESEARCH_FREEZE.sha256` | A kém B; giữ B | B, C, D, E tương đương |
| 5 | Context khác có hơn? | Stage D | `STAGE_D_RESEARCH_FREEZE.sha256` | Chưa xác lập C01, C11 hơn C00 | Ba context tương đương |
| 6 | Chọn cấu hình cố định | Stage E | `STAGE_E_RESEARCH_FREEZE.sha256` | G024 được chọn theo quy tắc; E5, hybrid kém C00 | G024 chắc chắn hơn C00 |
| 7 | Rerank có chọn lọc, phát lại | F0 | `stage_f/F0_REPORT.md` | Chưa xác lập | Có hiệu quả |
| 8 | Định tuyến theo từ khóa | A002 | `stage_f/a002/A002_REPORT.md` | Không có bằng chứng lợi ích | Vô ích ở corpus khác |
| 9 | Adaptive trên Dev | F1 | `stage_f/F1_REPORT.md` | Đủ điều kiện vào held-out | Tốt hơn G024 |
| 10 | **H1:** Adaptive hơn Best Fixed? | V001 + T900 | `stage_g/FINAL_EVALUATION_REPORT.md` | Chưa đủ bằng chứng: +0,068, Holm p 0,086; hai judge cùng dấu | Adaptive tốt hơn G024; hai cấu hình tương đương |
| 11 | **H2:** G024 hơn C00? | V001 + T900 | như trên | Chưa đủ bằng chứng; lợi thế Dev không lặp lại (−0,004) | G024 bằng hoặc kém C00 |
| 12 | **H3:** Adaptive không kém luôn rerank? | V001 + T900 | như trên | Chưa xác lập; rerank chỉ 13/66 câu | Không kém; tương đương |
| 13 | Độ trễ | V001 + T900 | `LATENCY_POOLED.json` | Truy hồi đến prompt: trung bình 3,20 s so với 15,81 s; p95 gần như không giảm | Giảm độ trễ end-to-end; rẻ hơn G024 |

Bản cũ `STAGE_G_TRACEABILITY.md` giữ nguyên vì đã nằm trong bản khóa Validation.
