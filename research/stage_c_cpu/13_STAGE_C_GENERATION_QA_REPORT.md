# Kiểm tra sinh và J000

|Nhóm|Arm|Main|Lặp|Trùng token và trùng raw|JSON strict main|Nhãn trích dẫn sai main|
|---|---|---:|---:|---:|---:|---:|
|Chính|A|73|10|10|73|0|
|Chính|B|73|10|9|73|0|
|Chính|C|73|10|9|73|0|
|Chính|D|73|10|10|73|0|
|Thăm dò|E|73|10|5|73|0|

415 khóa (arm, pass, item_key) duy nhất, không thiếu hoặc trùng. Đủ 73 ID chính và 10 ID đầu cho mỗi arm. Đã đối chiếu SHA input, C00, user, prompt render, trọng số, revision tokenizer/model, config, fingerprint, output UTF-8, seal và tệp final với receipt. EQ-2 đạt trên main. Toàn bộ 415 stop, 0 length, 0 lỗi kỹ thuật, không retry, có timestamp queued/scheduled/first/last. 83/83 Harmony tìm được final, khớp khi tách lại. Giữ nguyên raw và reasoning trong kho riêng. 50 repeat cũng STRICT, không có nhãn citation ngoài tập. Bản final bỏ prompt_token_ids theo convention pilot nên kiểm seal trên checkpoint đầy đủ trước khi đối chiếu phép chiếu. Kiểm tra độc lập archive runs.COMPLETE khớp 415/415. Không dùng repeat làm mẫu độc lập. Đúng schema và nhãn không chứng minh claim có căn cứ. Không sửa output hay suy ra nguyên nhân lệch greedy.
