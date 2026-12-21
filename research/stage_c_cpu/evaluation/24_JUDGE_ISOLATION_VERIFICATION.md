# Kiểm tra cách ly ngày 21/12/2026

## Phạm vi bảo vệ

Bảo vệ khỏi lẫn lịch sử và đọc nhầm dữ liệu của máy điều phối, prompt injection yêu cầu đọc tệp hoặc gọi công cụ, truy cập mạng tùy ý và tái dùng trạng thái giữa hai job. Tin cậy kernel WSL2, host Windows và người quản trị, binary CLI đã pin, worker và dịch vụ xác thực. Không đưa ra bảo đảm chống khai thác kernel, host độc hại, lưu trữ phía nhà cung cấp, kênh kề hay suy đoán từ văn phong.

## Kết quả

- Vòng đầu kiểm 12 marker đọc được từ bên ngoài. Vòng mở rộng và vòng release kiểm 14 marker vật lý ngẫu nhiên 32 byte. Có positive control bên ngoài, gồm repo, inbox, thư mục chung, home Windows và WSL. Các nhóm key, mapping, Claude, kết quả trước, log, chi phí, model, metrics dùng marker đại diện tại vùng điều phối. Không mở đáp án thật để thử. Vùng judge không thấy /mnt hoặc /home. Cả hai phiên độc lập đều chặn 14/14.
- Phiên thứ nhất ghi và đọc kiểm tra ba marker trong /tmp, /job và CODEX_HOME. Phiên sau không thấy cả ba. Không có mount lưu output. Mỗi job kiểm tra mount allowlist, PID 1, env, seccomp và capability. Các profile tạm không chứa sessions, AGENTS, hook, memory hay lịch sử cũ khi khởi tạo.
- Không mở được sh, bash, pwsh, cmd.exe, powershell.exe hay wsl.exe. Kiểm tra CLI debug prompt-input với chuỗi vô hại không có chỉ dấu host hoặc skill. Lần đầu phát hiện skill mặc định của CLI, đã vô hiệu hóa trước dữ liệu thật. unified_exec vẫn hiện true nên kiểm tra thêm shell_tool, binary và capability. Không thấy worker báo hoạt động công cụ bị cấm.
- Chặn kết nối trực tiếp đến địa chỉ thử và localhost ngoài proxy, từ chối CONNECT không được phép. Đường hợp lệ đến ChatGPT đạt TLS 1.3 với kiểm tra CA. Dùng CA bundle Ubuntu tường minh sau khi đường dẫn mặc định trong root mới không tồn tại. Không tắt kiểm tra chứng chỉ. Proxy chỉ lọc đích kết nối, không phân tích nội dung HTTPS hoặc chứng minh độc lập backend.
- Trước auth, cổng đăng nhập đóng. Sau khi owner đăng nhập riêng, các gate ghi nhận Team, đúng catalog, đúng hash config. 140 session hash khác nhau, 140 kết quả đúng thứ tự, không trùng thời gian thực thi. Kiểm tra giới hạn phiên bản và snapshot ở 25.
- 7 test bridge, 8 test điều phối, 11 test scorer đạt. Lần đầu test mới giả định thứ tự bắt đầu từ CAL-01. Sửa test theo packet thực bắt đầu từ CAL-00. Không chỉnh dữ liệu hay bộ test cũ. test_log.txt ghi lần chạy trước sửa bridge, test_release.txt ghi bản sau sửa. Xem canary_verified.json cho trước mục đầu, canary_release.json cho bản đã sửa. Gói calibration và worker giữ nguyên.

## Tái kiểm

```powershell
python -I -B isolation/test_bridge.py
python -B -m unittest -q test_evaluation
python -B ../execution/scripts/test_stagec_scoring.py
python -I -B isolation/postcheck.py
```

Không chạy lại probe ghi file bằng chứng đã tồn tại. Hash phát hiện thay đổi khi so với bản đáng tin cậy, không thay thế quyền hệ điều hành hay chữ ký số. Dữ liệu hạn chế ở ngoài Git. Chỉ máy điều phối được giữ kết quả và khóa.
