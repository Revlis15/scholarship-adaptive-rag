# Human audit 30 câu · hướng dẫn · 23/12/2026

**Mục đích:** kiểm tra hai judge tự động có chấm giống người hay không. Không dùng để chọn lại cấu hình.

**Mẫu:** từ 146 câu trả lời C00 và G024 ở Stage E, mỗi câu hỏi tối đa một lần, seed 20261226.

| Tầng | Định nghĩa | Tổng thể | Mẫu |
|---|---|---:|---:|
| Đồng thuận | có trả lời; hai judge cùng GAS và cùng trạng thái mọi ý | 72 | 10 |
| Bất đồng | có trả lời; khác GAS hoặc khác trạng thái ít nhất một ý | 44 | 10 |
| Từ chối | hệ thống báo thiếu thông tin | 30 | 10 (5 câu nên từ chối, 5 câu nên trả lời) |

**Cách làm**

1. Hai người chấm độc lập, không trao đổi. Người A mở `PHIEU_CHAM_A.html`, người B mở `PHIEU_CHAM_B.html`. Phiếu chạy offline.
2. Chỉ dựa vào đoạn E1–E5 và danh sách ý. Ý không được nhắc tới là "Không nhắc tới"; chỉ chọn "Nói ngược lại" khi câu trả lời nêu điều trái hẳn. Chặt với số, hạn nộp, số tiền, điều kiện.
3. Nếu danh sách ý có vẻ sai, vẫn chấm theo nó, chọn "Có vấn đề" và ghi chú. Golden Dataset không bị sửa.
4. Bấm **Xuất kết quả** khi đủ 30 câu. Xuất cả hai file rồi mới mở `KEY_KHONG_MO_TRUOC_KHI_CHAM_XONG.json`.
5. Phân tích: `python analyze_audit.py KET_QUA_A.json KET_QUA_B.json`.

Người đã đọc kết quả từng câu của Stage E, hoặc đã soạn Golden, nên được ghi rõ trong báo cáo vì không hoàn toàn độc lập. Nếu chỉ có một người chấm thì không có độ đồng thuận giữa người với người.

**Đầu ra:** tỷ lệ cùng điểm, kappa theo từng ý, chênh lệch GAS; theo tầng và quy về 146 câu. Phần quy về tổng thể dùng trọng số nghịch đảo xác suất được chọn (`inclusion.py`), vì mẫu chia tầng, chia đôi tầng từ chối và mỗi câu hỏi chỉ lấy một lần. Kappa theo tầng không có trọng số. Với 30 câu, kappa chỉ là ước lượng thô. Audit xong thì nhãn chỉ đổi thành "đã kiểm mẫu 30 câu", không phải "đã được người xác nhận toàn bộ".

**Bảo mật:** thư mục này không vào Git, không tải lên đâu.
