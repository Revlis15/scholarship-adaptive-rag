# Stage E: lựa chọn Best Fixed · 23/12/2026

PROVISIONAL_NOT_HUMAN_VALIDATED

**Best Fixed = G024**: E004M dense, 5 đoạn đầu, G010B Qwen3-8B BF16, prompt `grounded-v2-g024` (từ chối hẹp). Chọn theo `scripts/select_e.py`, khóa trước khi sinh.

| Bước | Kết quả |
|---|---|
| Đạt mọi gate Q1–Q4 | cả 7 |
| Cận dưới CI95 Sonnet của GAS − C00 > 0 | chỉ G024 (+0,0008) |
| CI95 Sol không hoàn toàn âm | G024 đạt [−0,0285; +0,0588] |
| Phân xử hòa | không cần, chỉ một ứng viên |

**Mức tin cậy thấp.** Judge thứ hai không xác nhận mức tăng, cận dưới sát 0, bảy so sánh không hiệu chỉnh, prompt gợi ý từ lỗi trên cùng 73 câu. Đây là lựa chọn cấu hình để đưa sang Validation, không phải kết luận G024 tốt hơn C00. Nên giữ C00 làm đối chứng bắt buộc ở Validation.

- Đây là cấu hình nghiên cứu. ScholarLens Public Beta không đổi.
- Không ghép G024 với cấu hình nào khác. G024 với context C01 chưa từng chạy.
- Hoãn, không hủy: G000, G020, G022, G025, G026, G027.
- Không có tác dụng riêng với C00: G021 mức 3.000/6.000 và G028.
