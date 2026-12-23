# Điểm duyệt Stage E/F · 23/12/2026

Chưa có mục nào được duyệt. Chi tiết: `STAGE_E_F_ACCELERATED_EXECUTION_PLAN.md`.

## Cần quyết định

1. **Phạm vi và ngân sách Stage E**
   - **A (đề xuất): E1 + E2.** 7 điều kiện, 554 lượt sinh, 587 lượt chấm mỗi judge, trần mới **2,30 USD** (ước tính 1,52). Sol sẽ chạy tiếp sau khi quota đặt lại lúc 07:45 ngày 27/12.
   - **B: chỉ E1.** 3 điều kiện, 222 lượt sinh, 295 lượt chấm mỗi judge, trần **1,00 USD** (ước tính 0,63). Có thể xong trước khi quota đặt lại, nhưng thiếu đối chứng truy hồi và dữ liệu cho A001, A002.
2. **Prompt G023 và G024** đúng như mục 4 của kế hoạch.
3. **Quy tắc chọn Best Fixed** ở mục 5, neo là C00.
4. **Chấm lại 73 câu C00 cùng đợt** để tránh lệch giữa hai đợt chấm (đã tính vào số lượt trên).
5. **Hoãn** G000, G020, G022, G025, G026, G027. Ghi G028 và G021 mức 3.000/6.000 là không có tác dụng với C00.
6. **F0**: cho phép phát lại selective reranking offline sau khi Best Fixed được khóa, 0 USD.

## Điều kiện kèm theo

- Phần dư 0,896 USD của trần Stage D không được chuyển sang.
- Không dùng API trả phí, không bật dùng vượt mức, không đổi model judge.
- Không mở Validation/Test, không đổi corpus, Gold, QREL. Không đụng Public Beta. Không push.
- VM tự xóa, dừng trước khi chạm trần.

Nếu đồng ý toàn bộ đề xuất, có thể trả lời: **"Duyệt phương án A, trần 2,30 USD, chấp nhận mục 2–6."**
