# Bàn giao Claude Code cho chủ sở hữu

Chỉ thực hiện sau khi xác nhận quyền sử dụng, ngân sách thuê bao và môi trường cách ly. Không có lệnh gọi Claude trong phiên chuẩn bị này. CLI có mặt, nhưng chưa xác minh cách ly hoặc hạn mức đủ cho 395 lượt. Không dùng CLI trả phí theo API. Dự toán proxy 731445 token vào và 65443 ra.

## Vật liệu

Gói độc lập packages/claude_dev.zip, SHA-256 0d4c22d2a1526b55c92df31e33036ec95a9a97a2363efd5e2f2dba91491b7d43. Chỉ chạy dev_packet_01 đến 15 rồi repeat_packet_01 và 02. Mỗi packet một phiên mới. Không đưa tài liệu bàn giao, receipt cũ, thư mục dự án hay mapping vào phiên judge.

Trên máy điều phối, từ stage_c/evaluation, chạy lệnh sau cho từng tên packet bỏ đuôi .jsonl, theo thứ tự trên. Dùng thư mục đích mới.

```powershell
python -B stage_claude.py dev_packet_01 transfer_01
```

Script xác minh dữ liệu gốc, chỉ chép bản agent khóa, prompt, schema và đúng một packet từ nguồn đã đối chiếu ZIP. Chuyển riêng nội dung transfer_01 vào vùng làm việc trống, không mount máy điều phối, không history, memory, MCP hoặc hook bổ sung. Agent phải có trước khi mở Claude Code. Mở phiên Claude Code mới dùng gói thuê bao đã xác nhận. Dán nguyên nội dung script in ra từ CLAUDE_INVOCATION.txt, không thêm bối cảnh. Dùng Agent tool một lần với sl-stage-c-judge, alias opus, Read và Write. Agent gốc ghi đường dẫn V2. Làm đúng ngoại lệ trong JUDGE_PROMPT_V2_1_CHANGE.md bằng cách nêu rõ đường dẫn V2.1 khi gọi. Chỉ chấp nhận khi có xác nhận đọc SL26-RP1-JUDGE-PROMPT-V2.1. Không sửa agent hay đặt V2 vào workspace.

## Sau mỗi packet

Thu hồi nguyên file <run_id>.judgments.jsonl và status về máy điều phối. Không cho phiên tiếp theo đọc chúng. Ghi <run_id>.receipt.json theo 22 và lưu riêng status gốc, bằng chứng xác nhận prompt, hash, thời gian và usage. Nếu gián đoạn, giữ phần đã nhận và dừng khi chạm hạn mức. Không chuyển model. 07 chỉ cho phép một lượt riêng đối với lỗi judge đủ điều kiện. Không dùng lượt này để thay điểm hợp lệ.

Khi đã đủ, chạy trên máy điều phối với thư mục riêng, ví dụ inbox/claude.

```powershell
python -B seal.py claude inbox/claude --seal
python -B seal.py claude inbox/claude
```

Ghi lại SHA-256 manifest in ra ở nơi độc lập trước khi phát hành gói Codex. Không chia sẻ output với judge còn lại.
