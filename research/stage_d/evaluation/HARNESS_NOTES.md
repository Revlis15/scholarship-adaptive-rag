# Ghi chú harness chấm Stage D

- Sonnet: lượt 1 bị hệ điều hành dừng vì thiếu RAM sau 6 packet chính; hai packet lặp đang chạy bị ngắt, không có output. Chạy lại thành attempt_02 với một luồng. Không đổi lệnh chấm.
- Sonnet: 2 mục ở main_packet_01 thiếu hoặc sai schema/index, chấm lại đúng một lần (07 §1). Cả hai bản được giữ.
- Sol: trước lượt chấm Sol đầu tiên, thêm điểm dừng mềm giữa hai mục vào `sol_d.py`. Không đổi yêu cầu gửi judge. Hash mới trong SHA256SUMS_STAGE_D_EVAL_FREEZE.v2.txt.
- Sol: 176/176 trong sáu đợt nối tiếp, không lỗi, không chấm lại. Một rationale dài hơn 60 từ, hợp lệ theo schema (tối đa 600 ký tự), giữ nguyên và ghi nhận như Stage C.
- Sau khi mở điểm: khi ước lượng Stage E, script đã import `build_contexts.py` và ghi lại các file context. Nội dung giống từng byte (đối chiếu SHA256SUMS_STAGE_D_FREEZE.txt), chỉ đổi thời gian ghi. Script đã sửa để không ghi nữa.
