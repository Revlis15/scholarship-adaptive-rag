# Kiểm tra trước khi mở Validation · 24/12/2026

| Kiểm tra | Kết quả |
|---|---|
| Stage A | 1.676/1.676 file khớp |
| Stage B; preprocessing | 93/93; 36/36 và 65/65 |
| Stage C, D, E | 2.476/2.476; 1.385/1.385; 4.451/4.451 |
| Stage F0 | 7/8. `STAGE_F_READINESS.md` lệch, xem dưới |
| A002; F1 V3 (gồm đổi judge sang Luna); kết quả F1 | 6/6; 48/48; 28/28 |
| Chính sách cuối | `margin12` < 0,008915301635457173, trùng `F1_RESULT.json` và `FINAL_ADAPTIVE_POLICY.json`; trên bằng chứng đã khóa rerank 15/73 |
| Model, tokenizer, index, khung prompt | dùng nguyên các pin hash + generation của F1; VM băm lại từng file trước khi chạy |
| Prompt C00, G024, G024R | mã Stage G dựng lại đúng 73/73 ở cả ba nhánh |
| Mã gộp Luna, phân tích, chạy VM, cổng T1–T5 | test đạt bằng dữ liệu giả và bằng chứng Dev; mã cổng bắt được 6/6 lỗi cài vào |
| GCP | không còn VM, đĩa, IP, snapshot; không còn quyền tạm |

**File lệch của F0:** sau khi khóa F0, một dòng "Cập nhật cuối ngày 23/12" được thêm vào đầu file trạng thái này. Không đổi kết quả nào. Bản đúng hash còn ở commit `b4d4dab`. Manifest F0 không bị sửa.

**Lỗi đã sửa ở V3:** `analyze_g.py dev_dependence` hỏng khi đổi tên judge sang Luna, vì Stage E chấm bằng Sol. `analyze_g3.py` sửa và cho lại đúng số cũ. Phần phân tích xác nhận không bị ảnh hưởng.
