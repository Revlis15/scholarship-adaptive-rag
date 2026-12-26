# Kiểm tra gói mù

Đã xác minh SHA của 514/514 tệp full, 454/454 raw, 19/19 thành phần package, 20/20 PREP, 37/37 EXEC, 5/5 judge V2 và 199/199 pilot. JUDGE_CAL 18/19, lệch đúng SC_BLOCKER_GPU_QUOTA_01 theo SC_FREEZE_ERRATA_01 có xác minh cả hash trước và sau. Các phiên bản CPU V2, V2.1, V2.2 còn 4, 3, 1 tệp đã được thay thế trong lịch sử như full/verification.md và 08a ghi nhận. Không có sai lệch mới. FREEZE_INTEGRITY.json chứa từng manifest và hash.

Mỗi ZIP chỉ có prompt V2.1, schema V2, packet và PACKAGE_SHA256SUMS.txt. ZIP cố định metadata, tên tương đối phẳng, không comment hay extra field. Không chuyển PACKETS_MANIFEST gốc vì có tham chiếu mapping. Hai gói Dev độc lập giống byte, chỉ chuyển cho từng bên vào đúng giai đoạn. Claude agent riêng là công cụ thực thi, không phải dữ liệu packet.

Đối chiếu 535 dòng với allowlist trường, dạng ID, scan tên model/arm, precision, email, số di động phổ biến, URI riêng và chuỗi giống credential. Không thấy cờ rò rỉ. So khớp toàn bộ 365 câu với C00, Gold Extended và J000, 30 repeat đúng nội dung và thứ tự. 140 mục synthetic khớp adapter, key, mẫu đảo thứ tự và hash gốc. Không thay đổi nội dung. Tên judge trong tiêu đề chung của prompt đã khóa không tiết lộ nguồn trả lời. Quét mẫu không thể loại trừ suy đoán qua văn phong. Repeat tái dùng item_id nên luôn định danh bằng cặp (packet, item_id), tách context và đầu ra.

Giữ nguyên key tại ../execution/judge/CAL_KEY_SEALED.jsonl và mapping tại ../execution_cpu/full/evaluation/TREATMENT_MAPPING_SEALED.jsonl. Không sao chép sang gói judge. Niêm phong bằng hash bảo đảm phát hiện thay đổi khi đối chiếu với bản tin cậy, không mã hóa hay hạn chế quyền đọc. Giữ toàn bộ tài liệu điều phối ở phía chủ sở hữu.
