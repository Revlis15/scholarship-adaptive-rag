# Đính chính: GAS của G024R trên Test

24/12/2026 · bổ sung cho gói `c3861a4` · không thay đổi kết quả hay kết luận

| Mục | Giá trị |
|---|---|
| Vị trí sai | `FINAL_EVALUATION_REPORT.md`, mục 2, dòng G024R, cột Test, giám khảo Sonnet |
| Báo cáo gốc ghi | 0,407 |
| Giá trị đúng | **0,406** |
| Giá trị đầy đủ | 0,4064814814814815 (36 câu Test) |
| Quy tắc làm tròn | ba chữ số thập phân, nửa lên, **làm tròn một lần từ giá trị đầy đủ** |

## Cách kiểm

- Tính lại trung bình từ điểm từng câu trong `GAS_BY_QUESTION.json` (SHA-256 `6e3d3824…`): ra cùng giá trị với `FINAL_RESULT.json` (SHA-256 `840ff2be…`).
- So toàn bộ 24 ô của bảng GAS với JSON gốc: chỉ ô này lệch.
- 0,407 khớp với việc làm tròn hai lần: 0,40648 → 0,4065 → 0,407. Đây là cách giải thích phù hợp với con số, không có nhật ký xác nhận.

## Ảnh hưởng

- Chênh lệch G024R − G024 trên Test (+0,026) được tính từ giá trị đầy đủ nên không đổi.
- Khoảng tin cậy, kiểm định và kết luận H1, H2, H3 không đổi.
- Báo cáo gốc và mọi artifact đã khóa được giữ nguyên. Khi trích dẫn, dùng 0,406.
