# 11. Hướng dẫn đánh giá

Sơ đồ: [`diagrams/evaluation-flow.mmd`](diagrams/evaluation-flow.mmd). Trạng thái: `PROVISIONAL_NOT_HUMAN_VALIDATED`. Human audit: **không thực hiện**, theo quyết định của owner.

## Câu hỏi nghiên cứu

Chỉ rerank những câu mà bước tìm đầu còn lưỡng lự có cho câu trả lời có căn cứ tốt hơn một pipeline cố định không?

## Bảy giai đoạn

| Stage | Câu hỏi | Kết quả | Mã |
|---|---|---|---|
| A | Embedding, chunk nào? | BGE-M3 dense | `research/experiment_scripts/stage_a/`, `research/stage_a_harness/` |
| B | Rerank, trộn, chunk token, tiền xử lý? | Giữ dense; rerank là ứng viên | `research/experiment_scripts/stage_b/`, `preprocessing/` |
| C | Model sinh nào? | Qwen3-8B (G010B) | `research/stage_c_cpu/`, `research/experiment_scripts/stage_c/` |
| D | Context nào? | Giữ C00 | `research/stage_d/` |
| E | Cấu hình cố định tốt nhất? | G024, bằng chứng mỏng | `research/stage_e/` |
| F | Tín hiệu nào để chọn rerank? | `margin12`; định tuyến theo từ khóa không tốt | `research/stage_f/` |
| G | H1, H2, H3 trên tập giữ kín? | Không giả thuyết nào được xác lập | `research/stage_g/` |

Số liệu từng thí nghiệm: [ma trận thí nghiệm](../research/final_consolidation/docs/EXPERIMENT_MATRIX_FINAL.md).

## Kết quả cuối, 66 câu giữ kín

| Cấu hình | GAS Sonnet / Luna | Tỷ lệ rerank | Thời gian đến khi có prompt (CPU, trung bình) |
|---|---:|---:|---:|
| C00: dense | 0,423 / 0,380 | 0 % | không đo ở đây |
| G024: cố định tốt nhất trên Dev | 0,419 / 0,380 | 0 % | 0,13 s |
| G024R: luôn rerank | 0,491 / 0,452 | 100 % | 15,81 s |
| Adaptive | 0,487 / 0,451 | 19,7 % | 3,20 s |

Thời gian dừng ở lúc có prompt; **không** gồm sinh câu trả lời, nên không phải độ trễ đầu cuối.

## Cách chấm

- Hai judge chấm độc lập: Claude Sonnet (chính), GPT-6 Luna (thứ hai, trung vị ba lượt ở Stage G). GPT Sol là judge thứ hai đến đầu Stage F rồi được thay. Không gộp điểm Luna và Sol.
- Judge không biết tên cấu hình; thứ tự được trộn.
- Judge chấm từng ý bắt buộc; GAS do mã tính.

## Sai lệch so với giao thức

Một kiểm tra lặp lại (T1) trên tập Validation **không đạt** và được owner chấp nhận trước khi chấm. T1 vẫn ghi là không đạt. Danh sách đầy đủ: [sổ sai lệch](../research/final_consolidation/docs/PROTOCOL_DEVIATION_REGISTER.md).

## Được nói và không được nói

| Được | Không |
|---|---|
| Nghiên cứu không xác lập được Adaptive tốt hơn G024 | "Adaptive gần như chắc chắn tốt hơn" |
| Adaptive rerank 19,7 % số câu | "Adaptive nhanh hơn" mà không nói phân vị 95 gần bằng nhau |
| Hai judge cho xu hướng giống nhau | "Kết quả đã được chuyên gia xác nhận" |
| Điểm thuộc pipeline nghiên cứu | "ScholarLens đạt GAS 0,49" |

## Kiểm lại được gì?

Self-test của công thức, bộ định tuyến, pipeline và thống kê chạy ngoại tuyến: `scripts/research_checks.py`. Chạy lại phép đo cần dữ liệu không công bố; xem [hướng dẫn tái lập](../research/final_consolidation/docs/REPRODUCIBILITY_GUIDE.md).
