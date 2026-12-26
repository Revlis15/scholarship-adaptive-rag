# Khối lượng, quota, thời gian và ngân sách để xong Stage F/G · 23/12/2026

Tính bằng `scripts/size_fg.py` từ số đo Stage B và E. Ước lượng theo giá niêm yết, không phải hóa đơn.

| | F1 (Dev) | V001 (30 câu) | T900 (36 câu) | Tổng |
|---|---:|---:|---:|---:|
| Sinh mới + lặp | 73 + 10 | ≤ 90 + 10 | ≤ 108 + 10 | ≤ 301 |
| Câu chấm mỗi judge | 166 | ≤ 100 | ≤ 118 | ≤ 384 |
| Số VM | 1 | 2 | 2 | 5 |
| Giờ VM | 0,67 | 0,92 | 1,04 | 2,63 |
| Sonnet, 2 worker | 9 phút, ~15 % phiên 5 giờ | 5 phút, ~9 % | 6 phút, ~11 % | 20 phút |
| Sol, tuần tự | 0,86 giờ, ~33 % cửa sổ 5 giờ, ~5 % tuần | 0,52 giờ, ~20 %, ~3 % | 0,61 giờ, ~23 %, ~4 % | 2 giờ, ~12 % tuần |
| **Ước lượng USD** | **0,48** | **0,65** | **0,74** | **1,87** |
| Ước lượng × 1,5 | 0,71 | 0,96 | 1,09 | 2,76 |
| **Trần đề nghị** | **0,90** | **1,20** | **1,30** | **3,40** |

V/T tính cho 4 nhánh ở mức tối đa. Bỏ G024R thì giảm số câu chấm, và giảm khoảng 0,1–0,2 USD mỗi tập.

**Quota lúc 20:45 ngày 23/12:** Sol dùng 10 % cửa sổ 5 giờ và 2 % tuần; Sonnet dùng 8 % phiên và 18 % tuần. Đủ cho cả ba đợt. Judge không phát sinh chi phí API.

**Chưa chắc:** tốc độ BGE-M3 và reranker trong image vLLM chưa đo; dùng số của B-R2 (19,8 s/câu rerank).

**Quyền tạm khi chạy, gỡ ngay sau đó:** đọc image (như Stage E) và đọc hai thư mục model BGE-M3, bge-reranker-v2-m3 trong bucket nghiên cứu. Quyền thứ hai là mới, vì quyền Stage C chỉ gồm Qwen và file đầu vào.
