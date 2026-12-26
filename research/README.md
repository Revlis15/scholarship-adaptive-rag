# Mã nghiên cứu Adaptive RAG (Stage A–G)

Trạng thái: đã hoàn thành, `PROVISIONAL_NOT_HUMAN_VALIDATED`. Mã và báo cáo trong thư mục này đã khóa: giữ nguyên từng byte, không format lại, không chạy lại để thay kết quả. Sản phẩm **không** dùng mã này khi phục vụ người dùng; xem [khác biệt giữa nghiên cứu và sản phẩm](../docs/01_PROJECT_OVERVIEW.md).

Đọc theo thứ tự: [hướng dẫn thuật toán](../docs/09_ALGORITHM_GUIDE.md), [hướng dẫn đánh giá](../docs/11_EVALUATION_GUIDE.md), rồi [ma trận thí nghiệm](final_consolidation/docs/EXPERIMENT_MATRIX_FINAL.md).

| Thư mục | Stage | Nội dung | Mục trong quyển đồ án |
|---|---|---|---|
| `experiment_scripts/stage_a/` | A | Chạy và đánh giá thí nghiệm embedding, chunking, BM25, RRF | 5.2, 5.3 |
| `stage_a_harness/` | A, B | Runtime có kiểm soát trên cloud, reranker, chunk theo token | 5.2, 5.4 |
| `experiment_scripts/stage_b/` | B | Phân tích độ sâu rerank, weighted RRF, chunk 512 token | 5.2–5.4 |
| `experiment_scripts/preprocessing/` | B | Các biến thể tiền xử lý văn bản | 5.2 |
| `experiment_scripts/stage_c/`, `stage_c_cpu/` | C | Chọn model sinh, prompt, GAS, gói chấm điểm mù | 5.6.2, 5.6.3 |
| `stage_d/`, `stage_e/` | D, E | Chọn context và cấu hình cố định tốt nhất (G024) | 5.3, 5.5 |
| `stage_e_f_preparation/` | E, F | Ước lượng khối lượng trước khi chạy | |
| `stage_f/` | F | Chính sách Adaptive, pipeline và phân tích trên Dev | 5.4 |
| `stage_g/` | G | Đánh giá trên 66 câu giữ kín, kiểm định H1–H3 | 5.6 |
| `final_consolidation/` | tất cả | Bảng, hình và báo cáo tổng hợp cuối cùng | 5, 6 |

## Chạy được gì từ repository này?

- **Chạy được:** các self-test ngoại tuyến của mã nghiên cứu, không cần dữ liệu, model hay mạng. Lệnh ở cuối trang.
- **Không chạy lại được:** các phép đo trong quyển đồ án. Chúng cần corpus khóa, câu hỏi, đáp án, điểm chấm thô và bảng ánh xạ nhánh. Những dữ liệu đó không được công bố; lý do ở [hướng dẫn dữ liệu](../docs/10_DATASET_GUIDE.md).

```powershell
uv run --no-sync --with numpy==2.4.2 --with psutil==7.2.2 --with torch==2.15.0 python scripts/research_checks.py
```

Lệnh tải PyTorch ở lần chạy đầu. Thiếu `torch`, `psutil` hay `numpy` thì phần kiểm tra tương ứng báo `SKIP`.
