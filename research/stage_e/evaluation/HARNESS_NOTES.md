# Ghi chú harness chấm Stage E

- Sonnet: 25/25 gói, mỗi gói một lần, không lỗi. Chạy theo lượt nhỏ bằng cùng `Runner`, 2 worker, chỉ giới hạn số gói mỗi lượt. Lượt chạy vượt qua một lần reset phiên 5 giờ.
- Sol: 587/587, không mục nào chấm lại. Dừng vì quota ở mục 506 (5 giờ) và 539 (tuần), không mất mục nào. Owner reset quota tuần khoảng 20:05 ngày 23/12; kiểm tra lại cho cùng gói, model, mức suy luận và config trước khi chạy tiếp.
- Bốn rationale của Sol dài hơn 60 từ, hợp lệ theo schema, giữ nguyên.
- `analyze_e.py` khóa trước lượt chấm đầu tiên. `recompute_e.py` viết khi chưa mở điểm, thử trên điểm giả, khóa riêng ở `SHA256SUMS_STAGE_E_RECOMPUTE.txt`.
