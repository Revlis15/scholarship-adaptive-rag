# Stage D: quy tắc chọn context đã duyệt

Owner duyệt ngày 23/12/2026, trước khi có judgment Stage D nào. Khóa lúc 2026-12-23T02:47:13Z. Thay phần "ĐỀ XUẤT" trong STAGE_D_CONTEXT_PROTOCOL_FREEZE.md; nội dung không đổi.

Sonnet là judge chính, Sol là judge độc lập. Ghép theo câu, bootstrap 10.000 mẫu, seed 1103, CI95 percentile.

1. C01 hoặc C11 đủ điều kiện thay C00 khi CI95 của chênh GAS theo Sonnet nằm hoàn toàn trên 0 **và** CI95 theo Sol không nằm hoàn toàn dưới 0 **và** qua mọi gate bên dưới.
2. Không cấu hình nào đủ: giữ C00.
3. Đúng một cấu hình đủ: chọn cấu hình đó.
4. Cả hai đủ: chọn C11 chỉ khi CI95 của GAS(C11) − GAS(C01) theo Sonnet nằm hoàn toàn trên 0; nếu không, chọn C01.
5. Báo đủ ba cấu hình và mọi CI. CI chứa 0 không phải tương đương.

**Quality gate bắt buộc** (cách cụ thể hóa của controller, khóa cùng lúc):
- Q1: đủ 73 generation đã niêm phong, prompt hash và token khớp.
- Q2: đủ 73 điểm ở cả hai judge, không có GAS NA; hai seal hợp lệ.
- Q3: J000 không có generation INVALID và không có citation trỏ tới nhãn không tồn tại. Nếu vi phạm: ghi "chưa phân xử", đưa owner, không tự chọn cấu hình đó.
- Q4: judge nhận đủ nội dung mọi mục; không lệch model hay cấu hình.
