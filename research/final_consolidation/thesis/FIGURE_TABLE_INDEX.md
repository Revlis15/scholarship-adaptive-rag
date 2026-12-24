# Danh mục hình và bảng

Hình nằm trong `figures/`, có cả SVG và PNG. Dữ liệu nằm trong `data/` và `EXPERIMENT_RESULTS_MASTER.csv`. Mã vẽ: `scripts/charts.py`.

| Hình | File | Nội dung | Dữ liệu | Chương |
|---|---|---|---|---|
| 1 | FIG01_dataset_corpus | Thành phần câu hỏi và corpus | dataset_composition, corpus_by_month | 3 |
| 2 | FIG02_methodology | Quy trình nghiên cứu | sơ đồ | 4 |
| 3 | FIG03_experiment_matrix | Ma trận thí nghiệm | sơ đồ | 4 |
| 4 | FIG04_embedding | So sánh embedding | MASTER, Stage A | 5.1 |
| 5 | FIG05_retrieval | So sánh truy hồi | MASTER, Stage A và B | 5.1 |
| 6 | FIG06_generator | So sánh generator | MASTER, Stage C | 5.2 |
| 7 | FIG07_context | Tối ưu context | MASTER, Stage D | 5.3 |
| 8 | FIG08_fixed_ablation | Ablation cấu hình cố định | MASTER, Stage E | 5.4 |
| 9 | FIG09_adaptive_routing | Kiến trúc định tuyến | sơ đồ | 4 |
| 10 | FIG10_dev_vs_heldout | Dev so với tập giữ kín | MASTER, Stage E, F1, G | 5.6, 6 |
| 11 | FIG11_final_gas | GAS cuối của bốn cấu hình | MASTER, Stage G | 5.6 |
| 12 | FIG12_hypotheses | CI của H1, H2, H3 | hypotheses | 5.6, 6 |
| 13 | FIG13_quality_latency | Chất lượng và thời gian | latency_pooled, MASTER | 5.7 |
| 14 | FIG14_rerank_utilisation | Tỷ lệ rerank | rerank_utilisation | 5.7 |
| 15 | FIG15_judge_reliability | Đồng thuận và độ lặp của judge | judge_reliability | 6 |
| 16 | FIG16_research_cost | Chi phí theo Stage | research_cost | 5.7 |

| Bảng | Nguồn | Chương |
|---|---|---|
| Phân bố loại câu hỏi | `DATASET_AND_CORPUS_PROFILE.md` | 3 |
| Cấu hình Stage G | `RESEARCH_METHODOLOGY_FINAL.md` | 4 |
| Kết quả từng Stage | `EXPERIMENT_MATRIX_FINAL.md` | 5 |
| Kiểm định giả thuyết và độ nhạy | `STATISTICAL_ANALYSIS_SUMMARY.md` | 5.6 |
| Chỉ số phụ trên tập giữ kín | `data/heldout_secondary.csv` | 5.6 |
| Giới hạn | `RESEARCH_LIMITATIONS.md` | 6 |
| Sai lệch giao thức | `PROTOCOL_DEVIATION_REGISTER.md` | 4, phụ lục |
| Chi phí | `RESEARCH_COST_SUMMARY.md` | phụ lục |

SVG giữ chữ dạng văn bản và dùng font Segoe UI. Khi máy đọc không có font này, dùng PNG.
