# Triển khai bridge cho calibration Codex

Checkpoint nền 99a0b6838f3635c436a61c08da774c9703c6886f trên local/stage-a-remediation-20261211. Toàn bộ đường dẫn tương đối với stage_c/evaluation. Cây Git chỉ lưu bản sao mã và metadata chọn lọc. SHA áp dụng cho tệp ở cây bằng chứng.

## Lựa chọn

Windows Core 10.0.26300, tiến trình điều phối không có token administrator. Không phát hiện WindowsSandbox.exe, Get-VM hoặc VMMS. Có hypervisor và WSL2 Ubuntu-24.04, Docker Desktop không chạy. Chọn unshare rootless sẵn có, không tạo tài khoản Windows, không bật tính năng hệ thống và không khởi động Docker.

Cài riêng CLI Linux từ @openai/codex 0.179.0-linux-x64 theo SHA-512 npm, kiểm lại binary bằng SHA-256 edfc602904a8b44824d8741ee1c38574ba880734157e17181de72aa56deac316 mỗi lần. Nằm trong ~/.local/share/sl26-judge của Ubuntu. Owner đăng nhập device auth một lần bằng Team vào base riêng. Không chép token từ host. Chỉ bind đọc file đăng nhập riêng khi chạy bước xác thực hoặc thực thi. Profile host không được mount. Không xuất thông tin đăng nhập vào receipt. Giữ base để dùng lại, không giữ session hoặc job trong đó.

## Luồng

1. Controller Windows dùng calibrate.py nguyên bản, thứ tự ZIP, mỗi lần giữ chỗ file độc quyền. Bridge là isolation/bridge.cmd và bridge.py. Chỉ chấp nhận prompt, schema và đúng dòng tiếp theo có reservation trong inbox/cal. CLI, mã, cấu hình và hash package được kiểm tra trước khi gửi.
2. isolation/linux.py tạo user, mount, PID, network, IPC, UTS namespace mới. Root UID 0 bên trong ánh xạ UID thường 1000 bên ngoài. private mount, tmpfs mới, pivot_root rồi tháo root cũ. Không có ổ Windows, thư mục dự án, home người dùng, Docker socket hay thư mục chứa kết quả. Chỉ có runtime Python, CA, device tối thiểu, proc riêng, Codex và code được duyệt. Bỏ Linux capabilities, đặt no_new_privs và lọc syscall bằng seccomp.
3. Chỉ có loopback. Proxy CONNECT do tiến trình tin cậy bên ngoài phục vụ, chỉ cho chatgpt.com và auth.openai.com cổng 443 với IP công cộng. Không có route trực tiếp và không cho AF_VSOCK. Không chặn giải mã TLS. Không cho api.openai.com. Config cố định model, effort, tắt shell_tool, app, plugin, hook, multi-agent, memory, web, browser và skill tích hợp. CLI vẫn công bố unified_exec bật. Không có executable shell trong root, có kiểm thử trực tiếp.
4. isolation/check.py kiểm tra trước mỗi job. Xác thực ChatGPT, Team, catalog model và quota qua app-server độc lập. Không cho chạy khi thiếu tín hiệu cần thiết. Thay tiến trình kiểm tra bằng isolated_item.py nguyên bản. Một codex exec --ephemeral -s read-only mỗi mục, stdin chỉ chứa mục đó và prompt. Schema truyền qua --output-schema. Không cung cấp đáp án chuẩn hoặc thông tin các lượt khác.
5. Khi PID 1 kết thúc, namespace và tmpfs được giải phóng. Controller giữ worker.stdout, receipt có raw base64, hash, session hash, timestamp, exit code và usage, tách theo packet và ID. Session ID gốc không được xuất. Không có API key, lịch sử judge hoặc credential trong Git.
6. isolation/run_verified.py thực hiện preflight, xác minh payload, gọi controller, sau đó chỉ khi đủ 140 mới chạy scorer. Chỉ tự khôi phục bản worker đã có chứng cứ hoặc placeholder trống có bằng chứng chưa dispatch. Bản không xác định, receipt có lỗi hoặc quota trong khi chạy cần đối soát trước khi tiếp tục. Không tự động thử lại câu đã có kết quả.

## Lệnh đã dùng

Từ stage_c/evaluation trong PowerShell của owner, dùng Python 3.12 và WSL2. Đây là lịch sử thực thi, không chạy lại calibration đã hoàn tất.

```powershell
python -B calibrate.py check packages/codex_calibration.zip inbox/cal
python -B calibrate.py export packages/codex_calibration.zip inbox/cal
python -I -B isolation/bridge.py probe
python -I -B isolation/run_verified.py calibrate
```

Wrapper đã gọi đúng calibrate.py run với --bridge trỏ tới isolation/bridge.cmd, rồi calibrate.py score packages/codex_calibration.zip inbox/cal. Bằng chứng trong inbox/cal và isolation. Kiểm tra lại không gọi judge bằng python -I -B isolation/postcheck.py.
