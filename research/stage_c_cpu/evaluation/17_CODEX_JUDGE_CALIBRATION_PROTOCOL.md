# Calibration Codex theo 03, 06, 07 và ngoại lệ V2.1

Chỉ dùng packages/codex_calibration.zip. Không chuyển thư mục evaluation cho judge. Máy điều phối giữ CAL_KEY_SEALED.jsonl trong ../execution/judge, scripts và mọi receipt. Không dùng Claude làm ngữ cảnh Codex.

Dùng đúng 40 mục × 3 theo cal_run1, cal_run2, cal_run3 và 20 cal_order_probe, từng mục một theo thứ tự dòng. Không gộp yêu cầu hay tái sử dụng phiên. Chỉ gửi bytes prompt V2.1 + hai LF + ## Item + LF + dòng JSON nguyên bản. Schema V2 qua --output-schema. Không chuyển tên file nguồn, label hay kết quả trước. Thực thi chi tiết ở 21.

Chấm bằng stagec_eval_calibration.py và stagec_calibration.py đã khóa. Mỗi vòng cần ít nhất 34/40 tín hiệu đúng lớp. Không được trượt bất kỳ lượt nào của unsupported_claim, missing_critical_eligibility, incorrect_abstention. Stability là tỷ lệ fixture cùng kết quả nhận diện cả ba lần, tối thiểu 0,9. Đo agreement probe với run 1 trên 20 mục, không có ngưỡng thêm. Ghi các lỗi schema, thiếu, thừa, trùng, technical failure và các fixture sai. Thiếu đầu ra thì không chứng nhận pass. Không đổi prompt hay chạy thêm vòng.

Đạt chỉ là PASS_TECHNICAL_CHECK. Nếu FAIL, dừng nhánh Codex. Mọi kết luận vẫn PROVISIONAL_NOT_HUMAN_VALIDATED.
