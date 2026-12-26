# Luna làm judge độc lập: hiệu chuẩn, cách ly, quyết định · 23/12/2026

**Quyết định: REPLACE_SOL.** PROVISIONAL_NOT_HUMAN_VALIDATED

- **Model:** `gpt-6-luna`, medium, Codex CLI 0.179.0, gói ChatGPT Team, không dùng API trả phí. Snapshot phía nhà cung cấp UNVERIFIED.
- **Chọn bản:** danh mục có `gpt-6-luna` và `gpt-5.6-luna` (ghi là legacy). Chọn bản hiện hành trước lượt chấm đầu tiên. Bản kia chưa được thử.
- **Cách ly:** 14/14 file kiểm soát bị chặn ở cả hai job, ba marker không còn ở job sau, 7/7 test đạt. Phiên mới cho từng câu. Bộ khung dẫn xuất từ Sol, chỉ đổi model, đường dẫn và hash.

| Cùng 140 câu | Luna | Sol | Astra |
|---|---:|---:|---:|
| Đúng mỗi vòng (ngưỡng 34/40) | 40, 40, 40 | 39, 39, 39 | 39, 39, 39 |
| Bỏ sót lỗi nghiêm trọng | 0 | 0 | 0 |
| Ổn định (ngưỡng 0,90) | 1,00 | 1,00 | 1,00 |
| Đảo thứ tự, khớp vòng 1 | 20/20 | 20/20 | 20/20 |
| Token vào / ra | 1.282.472 / 24.068 | 1.580.644 / 44.526 | 1.296.598 / 27.204 |
| Giây | 1.897 | 2.135 | 2.261 |
| Hạn mức 5 giờ / tuần, điểm % | +2 / +0 | +33 / +5 | +65 / +10 |

Hạn mức là của cả tài khoản. Quy tắc "có lợi về quota" được viết khi hiệu chuẩn đang chạy, trước khi đọc điểm.

## Phát hiện sau F1: Luna kém ổn định trên câu thật

| Chấm lại cùng một đầu vào | Trùng điểm | Lệch tuyệt đối trung bình |
|---|---:|---:|
| **Luna, F1** | **14/20** | **0,168** |
| Sonnet, F1 | 18/20 | 0,050 |
| Sol, Stage D / Stage E | 20/20 / 29/30 | 0,000 / 0,004 |
| Sonnet, Stage D / Stage E | 19/20 / 26/30 | 0,008 / 0,035 |

Hai trong sáu lần Luna đổi điểm là câu phải từ chối, đổi từ 1 xuống 0. Bộ hiệu chuẩn tổng hợp không phát hiện điều này. Không phải so sánh trực tiếp, vì các stage dùng câu khác nhau và mẫu nhỏ. Luna vẫn được giữ, vì không được đổi judge sau khi xem kết quả F1.
