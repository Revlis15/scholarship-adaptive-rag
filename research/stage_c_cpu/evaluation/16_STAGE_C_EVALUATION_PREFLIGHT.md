# Tiền kiểm Stage C ngày 21/12/2026

Checkpoint xác minh tại ScholarLens-StageA-Remediation, nhánh local/stage-a-remediation-20261211, HEAD ban đầu 4602cb82186be678be0d974e51871a10d681170a, sạch. Áp dụng Global Agent Contract. Không thấy AGENTS.md riêng trong worktree nghiên cứu hoặc cây bằng chứng.

Thư mục làm việc là research_profile_20261215/stage_c/evaluation. Dùng Python 3.12 với -B, không dùng -O. Bản sao Git chỉ chứa mã và tài liệu. Mọi đường dẫn dưới đây tương đối với thư mục bằng chứng này.

Đã kiểm tra 00–07, prompt và schema, adapter, calibration, 08–15, errata, J000, packet, mapping và SHA. Xem FREEZE_INTEGRITY.json và 19. 415 bản sinh gồm 365 main và 50 repeat. Main 292 chính, 73 thăm dò. 30 judge repeat là kiểm tra khác, không đưa vào mẫu GAS. Không có bằng chứng Codex calibration hợp lệ trong cây nghiên cứu hoặc biên nhận có tên tương ứng trong workspace.

Codex CLI 0.179.0 đăng nhập bằng ChatGPT Team, config gpt-6.3-astra medium. Tại lần đọc rateLimits, đã dùng 73% cửa sổ 300 phút và 25% cửa sổ 10080 phút. Không có credits theo trường hasCredits. Không suy ra số lượt còn được bảo đảm hoặc quyền tự động mua thêm. Claude CLI báo đăng nhập claude.ai Pro. Chưa xác minh đủ hạn mức Claude. Không chuyển API, không gọi inference.

Blocker là cô lập. Read-only cho phép đọc ngoài gói, tài khoản hiện tại đọc được cả key lẫn mapping, có shell, hook và plugin. Ephemeral giới hạn lưu phiên, không tạo vùng đọc riêng. Không thấy WindowsSandbox.exe trên PATH hoặc môi trường độc lập đã xác minh. Không dùng phiên điều phối, agent kế thừa hay CLI trên host này để chấm. Cần môi trường đã có sẵn chỉ nhận từng đầu vào, không được truy cập host, lịch sử, kho dữ liệu hoặc đầu ra cũ.

Chạy lại python -B audit.py để kiểm tra tại chỗ. Script so khớp các gói đã tồn tại và không ghi đè bản lịch sử. Chưa chấm Dev, chưa chọn mô hình.
