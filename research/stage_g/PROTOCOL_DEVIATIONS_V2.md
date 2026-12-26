# Sổ sai lệch giao thức Stage G, bản cuối · 24/12/2026

Thay `PROTOCOL_DEVIATIONS.md` (khóa trước khi mở Test, giữ nguyên). PROVISIONAL_NOT_HUMAN_VALIDATED

## D1. Cổng lặp T1 ở Validation không đạt

Nội dung như bản trước: V3 đòi ≥ 9/10 ở từng cấu hình; thực tế C00 10/10, **G024/G024R 8/10 (G024 4/5, G024R 4/5): FAIL**. Owner chấp nhận sai lệch sau khi thấy kết quả kỹ thuật, trước khi chấm, tính GAS hoặc mở nhãn. Không sinh lại, không đổi ngưỡng.

**Ở Test:** cổng lặp được đo cùng cách, không chặn: C00 9/10, G024/G024R 9/10 (G024 4/5, G024R 5/5). Đạt cả hai, nhưng không làm D1 thành đạt.

## Ghi nhận khác

| ID | Nội dung | Ảnh hưởng |
|---|---|---|
| N1 | `STAGE_F_READINESS.md` bị thêm một đoạn sau khi khóa F0; đã khôi phục đúng hash, giữ bản sửa ở `integrity/` | Không |
| N2 | `analyze_g.py dev_dependence` hỏng khi đổi tên judge; sửa ở `analyze_g3.py` trước khi mở Validation | Không |
| N3 | Judge độc lập đổi Sol sang Luna trước khi mở điểm F1; quy tắc ba lượt khóa trước khi mở Validation | Điểm Luna không so với Sol |
| N4 | Dự toán cũ ghi 118 lượt sinh ở Test; V3 đòi 108 + 20. Thực tế 107 + 20 do một prompt trùng. Bước kiểm đặt cứng 108 báo lỗi và chuỗi lệnh vẫn chạy tiếp; con số được xác minh ngay sau khi VM bắt đầu | Không; VM dùng đúng 107 câu |
| N5 | Trình tải kết quả trên máy cục bộ bị dừng vì thiếu RAM sau khi VM đã xong; tải lại, mọi file khớp MD5 | Không |
| N6 | V3 nêu tên POSTECH và DiscoverNUS nhưng không nêu cách nhận diện câu. Quy tắc (tên nguồn trong gói bằng chứng Golden) được chốt khi mã phân tích đã viết nhưng trước khi có điểm | 3 + 1 câu bị bỏ trong độ nhạy |
| N7 | Ba lượt Luna chạy song song và chia nhiều đoạn để giữ RAM; mỗi câu vẫn là phiên cách ly mới, không phiên nào dùng lại | Không |
