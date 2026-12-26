# Bàn giao Codex cho chủ sở hữu

## Calibration hiện tại

Dùng packages/codex_calibration.zip, SHA-256 bc7292a60b3d61bccfe39de3aa7707d3d6847613983fc87cd928b2c85806cc99. Các lệnh điều phối chạy từ stage_c/evaluation. Không chép tài liệu này vào môi trường judge.

```powershell
python -B calibrate.py check packages/codex_calibration.zip inbox/cal
python -B calibrate.py export packages/codex_calibration.zip inbox/cal
```

Export một lần vào máy điều phối. Thứ tự cal_run1, cal_run2, cal_run3, cal_order_probe, theo dòng gốc trong mỗi packet. Giữ riêng file cùng ID ở các thư mục lượt. Mỗi job chỉ chứa ba chuỗi base64 cho prompt, schema, dòng JSON. Đây là định dạng truyền, không phải mã hóa bảo mật.

Dùng môi trường biệt lập dùng một lần, đã có sẵn và có thuê bao ChatGPT cho phép. Kiểm tra quota, quyền sử dụng, không bật trả phí bổ sung hoặc fallback. Không mount máy điều phối, thư mục trả kết quả, home cũ hay các job khác. Dùng hồ sơ sạch, không memory, plugin, MCP, rules hay hook ngoài. Chỉ cấu hình model gpt-6.3-astra và model_reasoning_effort medium như máy nguồn. Không chuyển file đăng nhập hoặc config từ máy điều phối. Nếu cấu hình hoặc hạn mức khác thì dừng. Chạy Python 3.11+ với Codex CLI đã đăng nhập bằng ChatGPT ở môi trường đó.

Chuyển isolated_item.py và đúng một job đổi tên thành input.json. Chỉ sau khi xác minh các điều kiện trên, thực hiện bên trong môi trường tách biệt.

```powershell
$env:STAGEC_ISOLATED_INCLUDED='YES'
Get-Content -LiteralPath input.json -Raw -Encoding utf8 | python -B isolated_item.py | Set-Content -LiteralPath receipt.json -Encoding utf8NoBOM
```

Dùng PowerShell 7. Không ghi đè receipt. Thu hồi receipt.json nguyên byte về inbox/cal/receipts/<packet_stem>/<item_id>.json trên máy điều phối rồi loại môi trường cũ khỏi lượt tiếp theo. stdout của worker chứa bản raw base64 và receipt kỹ thuật. Không gửi receipt vào phiên judge. Kiểm tra technical_error trước lượt tiếp theo. Trường session_sha256 chỉ là hash định danh nếu CLI công bố. Model và reasoning lấy từ config, snapshot máy chủ chưa xác minh.

Tùy chọn tự động nếu chủ sở hữu đã có bridge cách ly được kiểm tra, dùng thay thao tác thủ công. Bridge là executable chỉ nhận một job qua stdin, tạo môi trường sạch độc lập cho isolated_item.py và chỉ trả JSON receipt qua stdout. Không cấu hình bridge trỏ về cùng tài khoản máy điều phối.

```powershell
python -B calibrate.py run packages/codex_calibration.zip inbox/cal --bridge PATH_TO_APPROVED_BRIDGE
```

Không có bridge đi kèm, không cần bridge khi chuyển từng job thủ công. Ở chế độ run, controller chỉ tiếp tục với receipt hợp lệ, không tự chạy lại yêu cầu có lỗi. Nếu chạm hạn mức, giữ nguyên biên nhận, xác minh lần nào thực sự chưa có judgment và đợi cùng cấu hình. Không xóa hoặc ghi đè bản lỗi.

Khi đủ cả 140, chạy tại máy điều phối.

```powershell
python -B calibrate.py score packages/codex_calibration.zip inbox/cal
```

Xem scored/CALIBRATION_RESULT_codex.json, scored/JUDGE_RUN_RECORD_codex.json, raw và SHA256SUMS.txt. Nếu thiếu, trùng, lỗi kỹ thuật hoặc schema sai thì giữ kết quả, chưa cho chạy Dev. Không tính pass từ exit code đơn thuần. Scorer nguyên bản quyết định threshold. Nếu FAIL dừng Codex. Chưa có kết quả thật ở checkpoint này.

## Dev bị khóa

Gói packages/codex_dev.zip giữ riêng đến khi đủ các gate ở 22. Không dùng calibrate.py cho Dev. Sau khi được phát hành, từng dòng một phiên mới, dùng đúng worker với cùng config và chế độ tách biệt. Trên controller tạo job như export bằng ba trường prompt, schema, line lấy base64 từ bytes của JUDGE_PROMPT_V2_1.md, JUDGE_OUTPUT_SCHEMA_V2.json và một dòng JSONL không kèm newline. Không truyền packet còn lại. Xử lý 15 main rồi 2 repeat. Mỗi receipt giữ riêng theo (packet, item_id). Trích JSON raw theo thứ tự packet, giữ nguyên bản gốc. Dùng mẫu 22 và seal.py codex inbox/codex --seal. Không chuyển judgment Claude, kết quả calibration hay danh tính generator. Không đổi model hoặc prompt để xử lý quota.
