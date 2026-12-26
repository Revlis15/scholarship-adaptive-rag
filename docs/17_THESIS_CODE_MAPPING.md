# 17. Đối chiếu quyển đồ án với mã nguồn

Đối chiếu với bản đã nộp ngày 25/12/2026. "Khớp" nghĩa là mã làm đúng điều quyển mô tả. "Có điều kiện" nghĩa là đúng, kèm lưu ý ở cột cuối.

## Chương 2: yêu cầu

| Mục | Mã | Test | Kết quả |
|---|---|---|---|
| UC01 Đăng nhập | `web/lib/auth.ts` `authOptions`, `currentViewer` | `web/tests/v12-unit.test.mjs` | Khớp |
| UC02 Khám phá (Bảng 2.4) | `web/app/r3/Learner.tsx` `Explore` | `web/tests/r3.e2e.test.mjs` | Khớp |
| UC03 Chi tiết (Bảng 2.5) | `web/app/r3/Learner.tsx` `Detail` | `web/tests/r3.e2e.test.mjs` | Khớp |
| UC04 Hỏi đáp (Bảng 2.6) | `web/app/api/chat/route.ts` `POST`; `src/sarag/app/pg_rag.py` `PgRag.answer` | `web/tests/phase8.test.mjs`, `tests/test_phase8_unified_answer.py` | Khớp |
| UC05 Kiểm tra nguồn (Bảng 2.7) | `web/app/r3/Dialogs.tsx` `Drawer` | `web/tests/d2-evidence.test.mjs` | Khớp |
| UC06 Lưu (Bảng 2.8) | `web/app/api/saved/route.ts` | `web/tests/v12-store.test.mjs` | Khớp |
| UC07 Hội thoại (Bảng 2.9) | `web/app/api/threads/route.ts`, `web/lib/server/store.mjs` | `web/tests/rag-history.e2e.test.mjs` | Khớp |
| UC08 Xóa tài khoản | `web/app/api/account/route.ts` | `web/tests/v12.e2e.test.mjs` | Khớp |

## Chương 3: nền tảng

| Mục | Mã | Kết quả |
|---|---|---|
| Dense retrieval | `src/sarag/pipeline/retrieval.py` `Retriever`; `src/sarag/storage/postgres.py` `PgIndexSearch.search_dense` | Khớp |
| BM25 | `src/sarag/pipeline/retrieval.py` `InMemoryLexicalIndex` | Khớp; sản phẩm không gọi |
| RRF (Bảng 3.2) | `src/sarag/pipeline/retrieval.py` `rrf` | Khớp; sản phẩm không gọi |
| Cross-encoder | `research/stage_a_harness/reranker.py` `CrossEncoderScorer` | Khớp; chỉ nghiên cứu |
| Rerank có chọn lọc (Hình 3.4) | `research/stage_f/adaptive/pipeline.py` `Policy` | Khớp; chỉ nghiên cứu |

## Chương 4: thiết kế và triển khai

| Mục | Mã | Kết quả |
|---|---|---|
| Hình 4.1 Kiến trúc | `web/`, `src/sarag/app/http.py`, `deploy/product/deploy_private.ps1` | Khớp |
| Hình 4.3, 4.6 Lớp chính | `PgRag`, `Retriever`, `GroundedGenerator`, `PgIndexSearch`, `FallbackLLM` | Khớp |
| Hình 4.7 Trình tự hỏi đáp | `web/lib/server/dispatch.mjs` `runReserved`; `src/sarag/app/http.py` | Khớp |
| Hình 4.8 Mở lại hội thoại | `web/lib/chat/answer-provenance.mjs` `withholdRevoked`; `src/sarag/app/history_indexes.py` | Khớp |
| Hình 4.10 ER ứng dụng | `web/netlify/database/migrations/` | Khớp |
| Hình 4.11 ER index | `src/sarag/storage/migrations/` | Khớp |
| Hình 4.12 Xử lý tài liệu | `scripts/product_corpus/`, `src/sarag/jobs/elt.py` | Có điều kiện: mã parse của 79 nguồn trước không có ở đây |
| Hình 4.13 Pipeline hỏi đáp | `src/sarag/app/pg_rag.py`, `deploy/product-api/pipeline.wave2-e004m-extended.json` | Khớp |
| Bảng 4.3 Công nghệ | `web/package.json`, `uv.lock`, `deploy/product-api/ml-cpu.lock` | Khớp |
| Bảng 4.5 Kích thước mã | Đếm tại `v1.0.0-beta.4` | Có điều kiện: tính tại beta.4; `main` có thêm mã nghiên cứu và script |
| Bảng 4.7 Kết quả test | `tests/`, `web/tests/` | Có điều kiện: 105 kiểm tra axe không nằm trong repository |
| Bảng 4.9 Cấu hình triển khai | `deploy/product/deploy_private.ps1` | Khớp |

## Chương 5: đánh giá

| Mục | Mã | Dữ liệu tổng hợp | Kết quả |
|---|---|---|---|
| Bảng 5.2 Sản phẩm và thí nghiệm | [01](01_PROJECT_OVERVIEW.md) | – | Khớp |
| Bảng 5.4 Biến thể chunk | `research/experiment_scripts/stage_a/`, `stage_b/`, `preprocessing/` | `research/final_consolidation/docs/EXPERIMENT_MATRIX_FINAL.md` | Có điều kiện: repository có chênh lệch, không có đủ giá trị tuyệt đối và số đoạn của biến thể tiền xử lý |
| Bảng 5.5 Phương pháp truy hồi | `research/experiment_scripts/stage_a/local_baseline/e000_metrics.py` | như trên | Khớp |
| Hình 5.2 Trọng số BM25 | `research/experiment_scripts/stage_b/br4_weighted_rrf.py` | như trên | Có điều kiện: báo cáo tổng hợp thiếu các trọng số 25, 40 và 75 % |
| Bảng 5.6 Chất lượng trên Dev | `research/stage_e/scripts/analyze_e.py` | `research/final_consolidation/docs/EXPERIMENT_MATRIX_FINAL.md` | Khớp |
| Hình 5.3 Rerank có chọn lọc | `research/stage_f/adaptive/pipeline.py` | `research/stage_f/FINAL_ADAPTIVE_POLICY.json` | Khớp |
| Hình 5.4 Khoảng cách điểm | `research/stage_f/scripts/router.py` | `research/stage_f/F1_REPORT.md` | Khớp |
| Bảng 5.7 Chiến lược rerank trên Dev | `research/stage_f/scripts/analyze_fg.py` | `research/stage_f/F1_REPORT.md` | Khớp |
| Bảng 5.8 Bộ câu hỏi | – | `research/final_consolidation/docs/DATASET_AND_CORPUS_PROFILE.md` | Khớp; câu hỏi không công bố |
| Bảng 5.9 GAS | `research/experiment_scripts/stage_c/execution/stagec_gas.py` | – | Khớp |
| Bảng 5.10 H1–H3 | `research/stage_g/scripts/analyze_g.py`, `analyze_g3.py` | `research/stage_g/FINAL_EVALUATION_REPORT.md` | Khớp |
| Hình 5.6, 5.7 GAS và chênh lệch trên tập giữ kín | `research/stage_g/scripts/analyze_g3.py` | `research/stage_g/FINAL_EVALUATION_REPORT.md` | Khớp |
| Bảng 5.11 Loại lỗi | như trên | như trên | Khớp |
| Bảng 5.12 Thời gian chuẩn bị prompt | `research/stage_f/adaptive/pipeline.py` `Pipeline.prepare`, `research/stage_f/adaptive/online.py` | `research/stage_g/LATENCY_POOLED.json` | Khớp |

"Khớp" ở Chương 5 nghĩa là mã, cấu hình và số liệu tổng hợp nhất quán với quyển. Phép đo **không** được chạy lại.

## Thay đổi sau khi nộp

Mã sản phẩm và thuật toán nghiên cứu không đổi. `main` chỉ được gom lại: thêm script thí nghiệm trước đó nằm ngoài Git, viết lại tài liệu và gỡ hồ sơ nội bộ.
