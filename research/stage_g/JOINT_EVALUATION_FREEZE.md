# Đợt chấm chung: hồ sơ khóa · 24/12/2026

Khóa **trước** khi có bất kỳ điểm nào của Validation hoặc Test. PROVISIONAL_NOT_HUMAN_VALIDATED

| | |
|---|---|
| Câu chấm | 168 câu khác nhau + 20 câu chấm lặp = **188** |
| Sonnet 5.5 medium | 188, một lượt |
| gpt-6-luna medium | 564 = 188 × 3 lượt |
| Tổng | 752 (mức tối đa được duyệt: 872) |

198 cặp câu hỏi–nhánh chỉ còn 168 câu vì 30 cặp trùng hoàn toàn câu hỏi, đoạn trích và câu trả lời với một nhánh khác; mỗi câu trùng chấm một lần, dùng cho cả hai nhánh. Đây là quy tắc khử trùng đã khóa ở V3 mục 2.

**Nguồn dùng chung** (V3 mục 5): xác định bằng tên nguồn trong gói bằng chứng của Golden Dataset, trước khi có điểm: POSTECH 3 câu, DiscoverNUS 1 câu; còn 62 câu. Trên 66 câu có 48 cụm nguồn, cụm lớn nhất 3 câu.

**Mở nhãn:** `final_g.py` kiểm bốn bộ khóa (Sonnet, ba lượt Luna), kiểm không phiên nào bị dùng lại, ghi `UNBLINDED.json` một lần rồi mới đọc bảng nhánh.

**Kiểm độc lập:** `recompute_g.py` không dùng mã phân tích của dự án, viết trước khi có điểm.

Cả chuỗi đã chạy thử bằng nhãn ngẫu nhiên (`test_joint.py`).
