# Stage D: lựa chọn context · 23/12/2026

**Giữ C00** (E004M dense, 5 đoạn đầu), theo quy tắc owner duyệt và khóa trước khi mở điểm (`STAGE_D_SELECTION_RULE_FREEZE.md`, SHA-256 `5acfeacc…`).

| Điều kiện | C01 | C11 |
|---|---|---|
| Q1 đủ 73 câu, đúng prompt | Đạt | Đạt |
| Q2 đủ điểm ở hai judge, hai seal hợp lệ | Đạt | Đạt |
| Q3 không lỗi sinh, không citation sai nhãn | Đạt | Đạt |
| Q4 judge nhận đủ nội dung, không đổi model | Đạt | Đạt |
| Cận dưới CI95 của GAS − C00 theo Sonnet > 0 | **Không** (−0,0323) | **Không** (−0,0763) |
| Sol không cho CI hoàn toàn âm | Đạt | Đạt |
| Đủ điều kiện thay C00 | Không | Không |

- C00 được giữ vì là mặc định, không phải vì đã chứng minh tốt hơn hoặc tương đương.
- C01 có điểm trung bình cao nhất ở cả hai judge và được giữ làm nhánh reranking cho nghiên cứu Adaptive ở Stage F.
- C00 trùng với G004 và là neo của Stage E. Chưa phải Best Fixed.
