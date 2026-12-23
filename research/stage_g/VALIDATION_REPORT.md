# Validation V001: kết quả kỹ thuật · 24/12/2026

**Trạng thái:** `VALIDATION_T1_REPEAT_GATE_FAILED_PENDING_OWNER_DECISION` · PROVISIONAL_NOT_HUMAN_VALIDATED

Đã sinh đủ câu trả lời Validation, nhưng **cổng T1 không đạt**. Theo giao thức V3 (khóa trước khi mở), kết quả được giữ nguyên, không chạy lại, không đổi ngưỡng. Chưa chấm, chưa tính GAS, chưa đọc chất lượng câu trả lời. Final Test vẫn đóng.

## 1. Cổng kỹ thuật

| Cổng | Kết quả |
|---|---|
| T1, đủ câu | Đạt: 30/30 ở cả bốn nhánh |
| T1, lặp giống từng token ≥ 9/10 | C00: 10/10, đạt. **G024/G024R: 8/10, không đạt** |
| T2, định dạng và nhãn trích dẫn | Đạt: 120/120 đúng định dạng, 0 trích dẫn tới nhãn không tồn tại |
| T3, hash | Đạt |
| T4, định tuyến | Đạt: 90/90 bản ghi |
| T5, độ dài | Đạt: prompt dài nhất 2.539 token |

## 2. Hai câu lặp khác nhau

| Nhánh | Token đầu tiên khác | Độ dài lượt chính / lượt lặp |
|---|---:|---:|
| G024 | thứ 46 | 119 / 111 |
| G024R | thứ 1 | 101 / 54 |

- Mỗi nhánh có 5 câu lặp, mỗi nhánh lệch một câu.
- Prompt, model và cấu hình của hai lượt giống hệt nhau. Nguyên nhân khả dĩ là vLLM gộp lô khác nhau: lượt chính 60 câu, lượt lặp 10 câu. **Chưa kiểm chứng nguyên nhân này.**
- Mức 8/10 nằm trong khoảng 6–9/10 từng thấy trên Dev và đã được ghi là rủi ro trước khi mở.
- Câu thứ hai lệch ngay từ đầu và ngắn đi gần một nửa, nên không thể coi là khác biệt vặt. Mỗi câu trả lời là một lần lấy mẫu có nhiễu. Nhiễu này cộng thêm vào sai số của GAS; CI theo câu hỏi không tách riêng nó.

## 3. Rerank và độ trễ

Adaptive rerank **7/30 câu (23,3 %)**; Dev là 15/73 (20,5 %). Hai nhánh G024 và G024R có prompt khác nhau ở cả 30 câu.

Đo thật từ câu hỏi đến khi có prompt, trên VM CPU 8 vCPU, ba chế độ xoay thứ tự:

| Chế độ | Trung bình | p50 | p95 |
|---|---:|---:|---:|
| Không rerank (G024) | 0,12 s | 0,13 s | 0,13 s |
| Luôn rerank (G024R) | 15,73 s | 15,76 s | 16,88 s |
| Adaptive | 3,78 s | 0,13 s | 16,39 s |

- Số tính lại cho Adaptive từ hai chế độ kia: trung bình 3,79 s, khớp số đo.
- Sinh theo lô, tính riêng: C00 382 s cho 30 câu; G024 và G024R 677 s cho 60 câu.
- Đây **không phải** độ trễ end-to-end. Adaptive tốn hơn G024 và ít hơn luôn rerank.

## 4. Kiểm trước khi mở

- Chính sách cuối chạy với model thật trên Dev: 73/73 tuyến, thứ tự và prompt trùng F1; rerank đúng 15 câu.
- Bản khóa Stage A–F khớp, trừ một file trạng thái của F0; chi tiết ở `PREOPEN_CHECKS.md`.
- Khi mở, chỉ mã câu và câu hỏi được lấy ra.

## 5. Chi phí và dọn dẹp

Khoảng **0,67/0,90 USD** theo giá niêm yết, gồm 0,03 dự phòng; không phải hóa đơn. Không còn VM, đĩa, IP, snapshot. Quyền tạm đã gỡ, policy bucket trùng bản trước khi chạy.

## 6. Việc cần owner quyết định

Giao thức Final Test yêu cầu Validation đạt T1–T5. Điều kiện này **chưa đủ**, nên phải có quyết định bằng văn bản trước khi mở Test.

| Phương án | Hệ quả |
|---|---|
| **1. Chấp nhận sai lệch T1, giữ nguyên output (đề xuất)** | Ghi là sai lệch giao thức. Tỷ lệ lặp ở Test được báo cáo nhưng không chặn. Các cổng khác giữ nguyên |
| 2. Dừng, không mở Test | Không có kết quả xác nhận; luận văn chỉ dùng kết quả Dev |
| 3. Sửa cách chạy để lặp ổn định rồi sinh lại | Validation không còn là dữ liệu chưa dùng; lệch cấu hình so với Stage C–F; tốn thêm tiền. Không đề xuất |

Lý do đề xuất phương án 1: chưa ai xem điểm nên quyết định không thể thiên về nhánh nào; lệch cùng mức đã thấy trên Dev; output chính đã khóa. Điểm yếu: nới một cổng sau khi nó không đạt, phải nêu rõ trong luận văn.

Nếu chọn phương án 1, Final Test cần 108 lượt sinh và 20 lượt lặp, trần đề xuất **1,00 USD**. Sau đó mới chấm chung: tối đa 218 lượt Sonnet và 654 lượt Luna, tính lại sau khi loại trùng.
