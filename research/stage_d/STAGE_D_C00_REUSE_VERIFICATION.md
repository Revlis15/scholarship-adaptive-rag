# C00: kiểm tra tái sử dụng · 23/12/2026

**Generation: hợp lệ.** 13/13 điều kiện khớp, xem `C00_REUSE.json` (có hash từng file dùng lại). Đáng chú ý:
- Bộ dựng context Stage D tạo lại input và bundle C00 khớp từng byte (`936479ca…`, `ec629771…`).
- Config C01/C11 chỉ khác G010B ở tên, đích ghi và file input. Model, tokenizer, engine, decoding, template giống hệt.
- 73 main và 10 lặp, prompt hash khớp ở cả 73 câu. Số đo token lịch sử (TB 1.569,15; max 2.206; prompt max 2.523) đúng.

**Judgment: dùng lại 73 mục chính mỗi judge.** Prompt, schema, rubric, model, effort và CLI không đổi; bằng chứng là hai seal Stage C (`c0fe5fbd…`, `b6ec4304…`). Khác biệt còn lại: thời điểm chấm và thành phần packet; đo bằng 10 mục C00 chấm lại.

Khác biệt không loại bỏ được: C00 sinh ngày 21/12 trên một VM khác. Cùng loại máy, image và cấu hình; loại CPU của lần chạy mới được ghi trong receipt.
