# Final Test T900: bổ sung V4 · 24/12/2026

Khóa trước khi mở Test. Bổ sung cho `FINAL_TEST_PROTOCOL_V3.md`; mọi điều không nêu ở đây giữ nguyên. PROVISIONAL_NOT_HUMAN_VALIDATED

1. **Owner đã duyệt** mở đúng 36 câu Test, trần GCP 1,00 USD, và chấp nhận sai lệch D1 (`PROTOCOL_DEVIATIONS.md`).
2. **Cổng lặp:** vẫn đo 10 câu đầu ở từng cấu hình, ngưỡng 9/10, ghi đạt hoặc không đạt, không chặn. Các cổng còn lại bắt buộc: đủ câu, T2, T3, T4, T5.
3. **Mã:** `exec_t/` sinh từ mã Validation đã khóa bằng `exec/make_t.py`; chỉ đổi tên lượt chạy, số câu (30 → 36) và cách ghi cổng lặp. Pipeline, model, image, tham số sinh, prompt, ngưỡng dùng nguyên.
4. **Chi phí:** VM truy hồi dừng cứng 28 phút, VM sinh dừng cứng 55 phút; tối đa khoảng 0,94 USD cộng 0,03 dự phòng. Không đủ thì dừng ở checkpoint và báo cáo.
5. **Chấm chung:** như V3 mục 4a, sau khi khóa output Test. Mã đóng gói, bộ chạy judge và bộ nạp phân tích phải khóa trước khi mở nhãn nhánh.
6. **Mô tả kết quả:** phân tích gộp định trước, thực hiện với một sai lệch giao thức ở cổng lặp.
