# Sẵn sàng bàn giao độc lập sau calibration

STAGE_C_DUAL_JUDGE_READY_FOR_INDEPENDENT_EVALUATION

Cả hai judge đạt PASS_TECHNICAL_CHECK trên synthetic. Chưa có Dev judgment, chưa chấm GAS Dev, chưa lựa chọn model. Kết quả chỉ có ý nghĩa PROVISIONAL_NOT_HUMAN_VALIDATED. Gói Dev Claude và Codex độc lập, cùng SHA-256 0d4c22d2a1526b55c92df31e33036ec95a9a97a2363efd5e2f2dba91491b7d43. Mỗi gói 15 main và 2 repeat, 365+30 mục. Đã kiểm tra lại nội dung, mapping, thứ tự lặp và hash sau calibration. Cả hai ZIP loại trừ key, mapping, log, J000, history, tên generator và mọi judgment. Các khóa vẫn ở đường dẫn gốc theo tài liệu 19.

## Bước kế tiếp sau phê duyệt Dev riêng

1. Chủ sở hữu xác nhận Claude Code Pro, kiểm tra /usage ở phiên điều phối sạch, không gửi dữ liệu trước bước đó. CLI 2.1.353 báo đăng nhập claude.ai Pro, không xác minh được quota còn lại từ auth status. Không sử dụng extra usage. Phải kiểm tra lại trước mỗi packet. Môi trường Claude Dev chưa được chạy thử với dịch vụ thật. Chỉ chuyển từng workspace sang môi trường Claude tách biệt, không mount host hoặc thư mục khác, không share history. Không chuyển báo cáo này.
2. Từ stage_c/evaluation xác minh và chuẩn bị đúng một packet trong thư mục mới trên máy điều phối. Các lệnh dưới chưa thực thi Dev.

```powershell
python -I -B isolation/postcheck.py
python -B stage_claude.py dev_packet_01 transfer_01
```

Trên môi trường chỉ có nội dung transfer_01, mở Claude Code mới, gửi nguyên prompt mà lệnh thứ hai in ra theo 20. Cần xác nhận dùng V2.1 rõ ràng. Thu hồi raw + status về inbox/claude ở máy điều phối theo 22, sau đó dùng workspace mới cho mỗi dev_packet_02…15, repeat_packet_01…02. Không tái sử dụng context.

3. Sau đủ 395, chạy các lệnh sau trên máy điều phối và lưu hash riêng.

```powershell
python -B seal.py claude inbox/claude --seal
python -B seal.py claude inbox/claude
python -I -B isolation/bridge.py auth
```

4. Chủ sở hữu kiểm tra lại hạn mức, phê duyệt Codex Dev và bản seal Claude. Không chuyển phán quyết hay hash nội dung phán quyết Claude vào worker Codex. Chỉ phát hành packages/codex_dev.zip sau khi đủ gate. Bridge hiện chặn Dev theo thiết kế, không dùng calibrate.py run cho gói này. Chuyển từng dòng theo 21 bằng phương thức worker độc lập. Chỉ sau phê duyệt và xác minh tách biệt, tại worker sạch dùng PowerShell 7 với job input.json đã chuẩn bị như mục Dev của 21.

```powershell
$env:STAGEC_ISOLATED_INCLUDED='YES'
Get-Content -LiteralPath input.json -Raw -Encoding utf8 | python -B isolated_item.py | Set-Content -LiteralPath receipt.json -Encoding utf8NoBOM -NoClobber
```

Không dùng lệnh worker trực tiếp trên máy có dữ liệu điều phối. Tự động hóa bridge cho 395 mục cần đường vào Dev riêng được phê duyệt và kiểm chứng. Bước hiện tại mới xác minh đầu vào tự động cho calibration.

5. Thu raw riêng theo packet và ID, ghép theo thứ tự gốc và lập receipt theo 22. Sau khi hoàn tất dùng python -B seal.py codex inbox/codex --seal và python -B seal.py codex inbox/codex. Không phân tích trước khi đối chiếu hai seal và xác nhận diễn giải D_Qwen.

## D_Qwen

Đề xuất giữ trọng số bằng nhau 1/4 mỗi A–D trên từng câu có đủ hai judge cho cả bốn arm và E, trước khi lấy tương tác D_E trừ D_Qwen. Cần owner xác nhận trước khi phân tích Dev. Không đổi GAS, baseline B, tập tương phản, bootstrap 10000 seed 1103 hoặc quy tắc CI. E luôn thăm dò. Không gộp hai điểm judge. Chi phí, thời gian và model không được đưa vào phiên chấm.
