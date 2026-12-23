# Đổi judge độc lập: Sol sang Luna · khóa trước mọi lượt chấm Luna · 2026-12-23T15:31:54.688727+00:00

Owner yêu cầu ngày 23/12/2026. Mục đích: giảm quota ChatGPT.

- Model `gpt-6-luna`, reasoning `medium`, Codex CLI 0.179.0, đăng nhập ChatGPT Team. Nhà cung cấp không cho xác minh snapshot (UNVERIFIED).
- Danh mục có hai Luna. Chọn `gpt-6-luna` vì là bản hiện hành; `gpt-5.6-luna` được ghi là legacy. Không thử model kia nếu bản này không đạt.
- judge.toml 56d03b08e4bcb378cade57b840f05e63c6f841982ed6150048ee0e0155a5d681; isolated_item.py 38f94bfe3829fe63d4c54ec88498a815d55a325733e6a52bf522ddd86c936e3a.
- Bộ hiệu chuẩn Stage C dùng nguyên: 40+40+40+20, gói bc7292a60b3d61bccfe39de3aa7707d3d6847613983fc87cd928b2c85806cc99, prompt V2.1, schema V2, cùng scorer.
- Điều kiện đạt: schema hợp lệ và đủ câu; mỗi vòng nhận đúng ≥ 34/40; không bỏ sót lỗi nghiêm trọng; ổn định ≥ 0,90. Lượt đảo thứ tự chỉ báo cáo, không có ngưỡng, như Astra và Sol.
- Một lần hiệu chuẩn. Không sửa prompt, không chạy lại vì kết quả. Không đạt thì giữ Sol.

**Tình trạng F1 lúc đổi:** 73 + 10 câu đã sinh; Sonnet đã chấm và khóa 166 câu (321eed46…); Sol đã chấm 30/166 câu rồi dừng. Chưa ai mở nhãn nhánh hay tính điểm nào của F1. 30 câu Sol được giữ, không dùng và không trộn với Luna.
