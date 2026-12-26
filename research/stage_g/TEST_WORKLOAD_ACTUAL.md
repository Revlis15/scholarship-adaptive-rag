# Khối lượng thật của Final Test · 24/12/2026

**107 lượt sinh chính + 20 lượt lặp = 127.** Phụ lục V4a ghi 108 + 20 = 128, là mức tối đa trước khi loại trùng.

Có một câu Test mà rerank giữ nguyên đúng các đoạn trích và thứ tự của G024, nên prompt của G024 và G024R trùng hash. Quy tắc tái sử dụng đã khóa (V3 mục 2) quy định sinh một lần và dùng cho cả hai nhánh. Vẫn đủ 36 câu mỗi nhánh. Thiết kế lặp không đổi.

Bước kiểm tự động đặt cứng số 108 nên báo lỗi; con số đúng được xác minh sau khi VM đã bắt đầu. Cấu hình VM dùng đúng 107 câu ngay từ đầu.

Judge: câu này cũng chỉ cần chấm một lần. Số lượt chấm thật được ghi trong `PACKETS_MANIFEST.json`.
