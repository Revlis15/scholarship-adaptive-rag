# Stage E: báo cáo sinh và QA · 23/12/2026

PROVISIONAL_NOT_HUMAN_VALIDATED

**554/554 lượt hoàn tất (484 main, 70 lặp), mỗi cấu hình một lần chạy, không retry.** C00 dùng lại từ Stage C.

| | Main / lặp | Dùng lại C00 | Prompt token main | Output token main | Main (s) | Lặp (s) | RAM đỉnh (GiB) | Lặp giống hệt token |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| G021 | 46 / 10 | 27 | 74572 | 4110 | 436.91 | 100.98 | 30.01 | 9/10 |
| G023 | 73 / 10 | 0 | 137316 | 6680 | 780.6 | 149.44 | 30.31 | 6/10 |
| G024 | 73 / 10 | 0 | 139068 | 6686 | 815.39 | 162.69 | 30.35 | 8/10 |
| G001 | 73 / 10 | 0 | 146953 | 6160 | 814.92 | 160.33 | 30.46 | 8/10 |
| G002 | 73 / 10 | 0 | 158300 | 6593 | 909.59 | 166.57 | 30.54 | 8/10 |
| G003 | 73 / 10 | 0 | 158637 | 6654 | 915.77 | 200.84 | 30.4 | 8/10 |
| G005 | 73 / 10 | 0 | 139009 | 6468 | 788.25 | 147.16 | 30.39 | 8/10 |

- VM `sl-stagee-fixed-v1-20261223`, c3-highmem-8, asia-southeast1-b, Xeon 8481C, image `b14c3a46…`, BF16. Chạy 8.172,5 s.
- Đích ghi `…/GCP_RESEARCH_RP1/STAGEC-E-FIXED-V1-20261223/`: 600 object, MD5 khớp toàn bộ với bản local (`execution/remote_objects.json`).
- Chi phí ước tính theo giá niêm yết 1,565 USD trên trần 2,30 (`STAGE_E_COST_LEDGER.json`). Không phải hóa đơn.
- Dọn dẹp: VM, disk, IP, snapshot đều 0. Quyền đọc image tạm đã thu hồi, policy trống.
- Thời gian là theo batch, không phải độ trễ từng câu.

## QA (`scripts/qa_generation_e.py`)

- Hash config, harness, image, model, input và fingerprint khớp pin. Đủ câu, đúng thứ tự, seal từng bản ghi hợp lệ.
- Prompt hash và số token khớp với bước đóng gói context.
- J000: STRICT 73/73 ở cả bảy điều kiện, không lỗi sinh, không citation trỏ nhãn sai, không câu nào bị cắt.
- Packet mù: 557 + 30 mục, không chuỗi danh tính nào phải che. Mỗi gói chính có 1–7 mục C00.
- Harness chấm được khóa trước lượt chấm đầu tiên: `SHA256SUMS_STAGE_E_EVAL_FREEZE.txt` (fbee807f…).

## Lưu ý

- Lặp không giống hoàn toàn dù greedy, vì batch động. G023 thấp nhất với 6/10; 10 lượt là thước đo thô.
- Lặp của G021 lấy từ tập 46 câu có prompt khác C00.
- G005 dùng truy hồi E004Q, đã bị gắn cờ REPLICATION_NOT_VERIFIED ở Stage A.
