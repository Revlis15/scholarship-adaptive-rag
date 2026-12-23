# Stage D: báo cáo sinh · 23/12/2026

**166/166 lượt mới hoàn tất, một lần chạy, không retry, không gián đoạn.** C00 dùng lại 73 + 10 từ Stage C.

| | C00 (Stage C) | C01 | C11 |
|---|---:|---:|---:|
| Main / lặp | 73 / 10 | 73 / 10 | 73 / 10 |
| Prompt token main | 137.608 | 146.680 | 206.837 |
| Output token main | 6.681 | 6.917 | 6.588 |
| Thời gian main (s, theo batch) | 799,92 | 838,58 | 1.213,65 |
| Thời gian lặp (s) | 140,77 | 181,28 | 196,91 |
| Nạp model (s) | 156,4 | 154,3 | 152,7 |
| RAM host đỉnh (GiB) | 30,41 | 30,39 | 30,47 |
| Lặp giống hệt token | 9/10 | 8/10 | 7/10 |

- VM `sl-staged-ctx-v1-20261223`, c3-highmem-8, asia-southeast1-b, Xeon 8481C (cùng loại với C00), image `b14c3a46…`, BF16. Chạy 3.055 s.
- Đích ghi: `gs://scholarlens-dev-research-sl26/research-runs/GCP_RESEARCH_RP1/STAGEC-D-CTX-V1-20261223/`, 182 object, đã đối chiếu MD5 với bản local. Tiền tố `STAGEC-` chỉ để nằm trong điều kiện IAM sẵn có.
- Chi phí ước tính theo giá niêm yết: 0,604 USD trên trần 1,50. Không phải hóa đơn.
- Dọn dẹp: VM, disk, IP, snapshot đều 0. Quyền đọc image tạm thời đã thu hồi. Cache model và image giữ lại.
- Thời gian là theo batch, không phải độ trễ từng câu. Lặp không giống hoàn toàn dù temperature 0 vì batch động; không phải lý do chạy lại.
