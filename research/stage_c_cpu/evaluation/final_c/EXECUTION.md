# STAGE_C_COMPLETED_AND_FROZEN

Ngày 22/12/2026, giờ UTC+7. Chỉ dùng thuê bao hiện có. Không tạo hạ tầng, không tốn phí API mới, không chạy lại generation hoặc calibration. Controller chỉ điều phối, so sánh lý do và tính số liệu. Không chấm thay judge.

Sol Dev từ 13:36:58 đến 20:53:21. Cổng Team báo 100% tại index 150 lúc 14:24:48, reset dự kiến 17:28:25. Offline replay xác nhận đúng 150 mục và mục tiếp theo là dev_packet_07. Sau reset, tiếp tục từ 19:34:58, giữ nguyên 150 kết quả. Hai đoạn hoạt động 2.866,438 và 4.703,120 giây, cộng 7.569,558 giây (2 giờ 06 phút 10 giây), khoảng dừng 18.613,913 giây. Không quy toàn bộ thời gian dừng cho provider. Quota đầu 58% / 55%, tại cổng dừng 100% / 61%, kiểm lại trước tiếp tục 7% / 62%, sau chạy 78% / 73% theo cửa sổ 5 giờ / tuần. Số liệu chung tài khoản. 5.006.273 input gồm 3.100.160 cached, 186.958 output gồm 51.714 reasoning. Không có retry Sol.

Claude Dev đã hoàn tất trước đó trong 840 giây, 18 phiên gồm một lượt phục hồi hai mục. Usage gốc ở ../claude_sonnet/CLAUDE_DEV_USAGE_SUMMARY.json. Không cộng token giữa hai provider do cách tính khác nhau. Evidence controller của Claude ghi không dùng overage.

Bản gốc Sol tại ../inbox/dev_sol/events, kết quả parsed tại parsed, cổng Team tại gates và seal tại packets. Sonnet tại ../inbox/claude cùng ../claude_sonnet/evidence/dev. Không lưu judgment hoặc khóa trong Git. Từ evaluation, dùng python -I -B final_c/reviewed.py để kiểm độc lập và tái tính sau khi xác minh manifest. Không chạy lại sol/dev.py. resume_test.py chỉ dành cho checkpoint dở dang. preflight.py kiểm phiên bản gốc, Claude và fixture âm. Đã kiểm chứng 395/395 ở từng judge và 73 cặp ở mỗi đối chiếu. 5 ngoại lệ prompt được ghi trong STAGE_C_FINAL_ANALYSIS.md, không đổi threshold.

STAGE_C_RESEARCH_FREEZE.sha256 dùng đường dẫn tương đối từ evaluation. Đóng băng kết quả Stage C, không đóng băng đề xuất Stage D/E. SHA256SUMS_PREPARATION.txt tách riêng tài liệu D/E. Các ngoại lệ đã biết của manifest lịch sử được giữ theo audit.py, SC_FREEZE_ERRATA_01 và execution_cpu/full/verification.md, không tuyên bố tái tạo được mọi phiên bản bị thay thế. PROVISIONAL_NOT_HUMAN_VALIDATED.
