# Điều phối độc lập

1. Calibration 140 mục trong phiên độc lập theo 17 và 21. Chưa cho chấm Dev trong phiên này.
2. Xác minh quota và quyền chạy Claude. Chỉ đưa gói riêng theo 20 vào ngữ cảnh mới. Kiểm tra và băm kết quả.
3. Chủ sở hữu chỉ phát hành gói Codex Dev sau khi có calibration Codex PASS, Claude đủ và niêm phong, xác minh cách ly, chi phí, hạn mức và phê duyệt workload. Không trao đổi judgment giữa hai bên.
4. Xác minh lại hai hash manifest so với bản đã giữ riêng, chỉ phân tích tại máy điều phối sau khi đủ dữ liệu. Không khởi động D/E.

## Giao diện nhận kết quả

Mỗi packet có <stem>.judgments.jsonl và <stem>.receipt.json. stem là tên gốc không có .jsonl. Giữ raw, status xác nhận, thời gian và chứng cứ provider ở kho riêng theo judge. Receipt dùng các trường sau, không điền metadata đoán.

- provider là claude hoặc codex. model là ID quan sát được hoặc alias được xác nhận và ghi rõ giới hạn snapshot. cli_version, reasoning nếu có, alias là opus với Claude.
- run_id bằng stem, started và ended ISO UTC, count, technical_error null cho lượt thành công, usage nếu có. contexts là danh sách SHA-256 định danh phiên hoặc null ở từng vị trí không được công bố, một vị trí cho Claude và một cho mỗi mục Codex.
- confirmed_prompt bằng SL26-RP1-JUDGE-PROMPT-V2.1 sau khi xác nhận. prompt_sha256, schema_sha256, packet_sha256, output_sha256 là hex chữ thường. Lưu riêng hash của từng bản gốc và lý do retry.
- seal.py kiểm tra cấu trúc, thứ tự, ID, chỉ số, schema, độ dài rationale, receipt và hash trước khi tạo SEALED_SHA256SUMS.txt mới. Không thay thế việc xác thực provider hoặc rà bằng chứng phiên. Nếu lỗi schema hoặc index, áp dụng 07 một lần riêng, giữ cả hai bản. Nếu vẫn lỗi, GAS NA, ghi n và dropped pairs. Bộ nhập tự động hiện chặn các batch chưa hợp lệ. Đối soát ngoại lệ này riêng theo 07 trước khi phân tích, không tạo judgment giả để qua gate.

## Phân tích đã chuẩn bị

analysis.analyze nhận hai thư mục seal theo thứ tự Claude, Codex. Module không tự chạy, không xếp hạng. Dùng 73 câu main mỗi arm, tính GAS riêng bằng stagec_gas, đặt cạnh J000. GENERATION_FAILURE nhận 0, JUDGE_FAILURE sau lượt kỹ thuật duy nhất là NA. Baseline G010B. A–D chính, E thăm dò và chỉ dùng điểm Codex trên E cho phân tích bias. Không gộp hai judge. Không chọn theo metric phụ khi GAS không rõ.

Giữ năm tương phản A−B, C−B, D−B, E−B, D−C. Align qid, seed 1103, 10000 mẫu có hoàn lại, percentile [249,9749], báo dropped pairs. Không điều chỉnh đa so sánh. CI chứa 0 ghi không xác lập. CI từng mean dùng cùng scorer đối chiếu vector 0. Với tỷ lệ có mẫu bootstrap mẫu số 0, ghi số lần không xác định và để CI trống thay vì tự gán 0.

Agreement theo 06 gồm κ, tỷ lệ đồng ý status 4 lớp và nhị phân, abstention, context sufficiency, Spearman tỷ lệ support theo câu, chênh lệch GAS Claude trừ Codex. Duyệt 15 ID có |ΔGAS| lớn nhất, chỉ lưu ID và nhóm nguyên nhân. Kiểm tra tương quan độ dài. Tương tác bias dùng Codex trừ Claude trên E trừ trung bình đều A–D trên câu chung, bỏ câu thiếu cặp. Trung bình đều là lựa chọn triển khai cho D_Qwen vì 06 không chỉ rõ cách gộp. CI chứa 0 không loại trừ bias. Không tự áp thêm ngưỡng agreement. So 30 lượt judge lặp theo nhãn và |ΔGAS|, giữ riêng kết quả lặp token 10 câu mỗi arm từ generation summary.

Kiểm thử chỉ dùng fixture và judgment synthetic lưu sẵn, không chạy tính điểm Dev. Chưa có hai bộ seal thực để xác minh end-to-end. Human validation chưa có, Gold acceptance PENDING. Không diễn giải đồng thuận thành sự thật.
