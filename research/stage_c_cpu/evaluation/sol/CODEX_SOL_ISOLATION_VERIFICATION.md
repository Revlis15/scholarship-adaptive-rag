# Kiểm chứng cách ly Sol v1

Từ evaluation, dùng python -I -B sol/test_bridge.py và python -I -B sol/test_dev.py.
Kết quả trong tests.txt cùng test_evaluation.py và test_stagec_scoring.py. Test đầu của Dev
chạy trong sandbox Windows bị từ chối khi dọn Temp. Lần chạy bằng quyền user thông thường đạt.
Không đổi ACL. Thư mục tạm thử nghiệm có thể còn trên host, không chứa dữ liệu thật.

## Bằng chứng và phạm vi

- canary_release.json cho calibration, dev_canary.json cho Dev sau khi gắn adapter Sonnet.
  dev_canary_pre_sonnet.json chỉ là bằng chứng trước tích hợp. Mỗi cặp có 14 file kiểm soát
  đọc được từ ngoài và bị chặn trong cả hai job, gồm home, repo, key giả, mapping giả,
  Claude, inbox, lịch sử, số đo và log. Ba marker trong job một vắng mặt trong job hai.
- WSL2 Ubuntu 24.04 tách namespace cho từng mục, root tạm, bỏ capabilities, seccomp,
  chỉ loopback. Không mount ổ host hay thư mục dùng chung của controller. Chặn đích thử
  ngoài danh sách, socket host và shell. Proxy chỉ cho CONNECT tới chatgpt.com và
  auth.openai.com cổng 443. Giới hạn theo host, không kiểm tra mọi đường dẫn TLS.
- CLI 0.179.0 với cấu hình riêng, ephemeral, history none, không MCP, plugin, bộ nhớ,
  hook hay web search. Kiểm tra preview không thấy chỉ dẫn controller. unified_exec
  có thể được CLI báo bật nhưng shell_tool bị tắt, không có shell thực thi.
  Login riêng chỉ bind đọc vào CLI khi kiểm tra auth hoặc chạy. Không chép credential.
  Worker tin cậy và CLI có thể đọc file auth. Không chứng minh chống CLI hay kernel
  bị xâm phạm, quản trị viên host hoặc lưu trữ phía nhà cung cấp. Snapshot UNVERIFIED.
- Không gộp phiên. Chỉ chuyển ba trường base64 prompt, schema và một dòng nguyên bản.
  Người điều phối giữ các cổng quota, scorer, key, trạng thái Claude và phân tích bên ngoài.
- Calibration giữ nguyên cơ chế đặt chỗ độc quyền, worker.stdout có fsync và khôi phục
  từ bản gốc. Dev dùng thư mục đặt chỗ độc quyền và publish bằng hard link sau fsync.
  Từ chối thay dữ liệu đã ghi, dừng khi trạng thái gửi không rõ. Test dùng byte giả,
  không mô phỏng phản hồi judge. Chưa kiểm tra mất điện hoặc mất ổ đĩa.
- Bộ seal Sol kế thừa seal.py. Nhánh Claude kiểm đúng Sonnet medium và giữ rationale
  dài theo CLAUDE_MODEL_CONFIGURATION_AMENDMENT.md của controller kia. Nhánh Sol vẫn
  chặn rationale quá 60 từ để rà soát. Không đổi GAS, schema hoặc điều kiện calibration.

## Tái lập

build.py tạo bản dẫn xuất từ file lịch sử đã kiểm hash trong cây trống, không chạy lại
trong cây đã có dữ liệu. Phải giữ nguyên byte và line ending. Dev chỉ có lệnh probe và run.
run xác thực lại cấu hình, bằng chứng calibration, canary, seal Claude, gói Dev và quota.
Không dùng run_verified.py calibrate sau khi đã có kết quả. Không chép thư mục sol vào guest.
