# Nhà cung cấp model và kiểm soát chi phí

Áp dụng từ `v1.0.0-beta.3`, không đổi ở `v1.0.0-beta.4`. Cấu hình nằm trong `deploy/product/deploy_private.ps1`.

## 1. Khi nào dùng nhà cung cấp nào

| Tình huống | Kết quả |
|---|---|
| Bình thường | OpenAI `gpt-6-luna`, một lần gọi |
| OpenAI hết tiền, bị giới hạn tốc độ, lỗi, quá 17 giây | Gemini Free Tier, một lần gọi |
| Chạm trần ngày hoặc trần tổng, hoặc không ghi được sổ chi tiêu | Không gọi OpenAI; dùng Gemini |
| OpenAI từ chối, thiếu bằng chứng, trích dẫn sai, trả lời bị cắt | **Không** chuyển sang Gemini; áp dụng chính sách trả lời như thường |
| Trang mở từ trước bản này, chưa có thông báo về OpenAI | Chỉ Gemini |

Mỗi câu hỏi có tối đa một lần gọi cho mỗi nhà cung cấp, không thử lại. Model chưa có giá trong mã thì API không khởi động, nên không thể đổi sang model đắt hơn chỉ bằng cấu hình.

**Thông báo quyền riêng tư.** Trang gửi kèm header cho biết nó đang công bố nhà cung cấp nào. Server web ký chế độ được phép vào assertion; API chỉ làm theo chữ ký đó. Người dùng có thể tự sửa header, nhưng chỉ ảnh hưởng câu hỏi của chính họ.

## 2. Trần chi tiêu

- 0,05 USD mỗi ngày (tính theo UTC) và 1,50 USD tổng cộng, lưu ở `replay.llm_spend`, dùng chung cho mọi instance và revision.
- Trước mỗi lần gọi, hệ thống giữ chỗ chi phí tối đa; sau đó thay bằng chi phí theo token thực tế, gồm cả reasoning.
- Lần gọi không rõ kết quả bị tính đủ mức giữ chỗ.
- API không có quyền xóa dòng trong sổ.
- Giá trong mã là giá Standard đọc ngày 24/12/2026: 0,10 / 0,125 / 0,01 / 0,50 USD cho 1 triệu token đầu vào / ghi cache / đọc cache / đầu ra. OpenAI đổi giá thì phải sửa `OPENAI_PRICES`.
- Hạn mức câu hỏi và 150.000 token mỗi ngày vẫn áp dụng, và thường chạm trước trần USD.

Xem sổ, không có nội dung câu hỏi hay tài khoản:

```powershell
gcloud run jobs execute sl-r2-ledger-ro --project=scholarlens-dev --region=asia-southeast1 --wait
gcloud logging read 'resource.type=cloud_run_job AND resource.labels.job_name=sl-r2-ledger-ro AND jsonPayload.message=ledger' --project=scholarlens-dev --limit=1 --format="value(jsonPayload.total_usd,jsonPayload.today_usd,jsonPayload.calls)"
```

Lần đọc cuối, 25/12/2026 sau khi phát hành beta.4: 14 lượt, 0,00405 USD trên trần 1,50 USD, không có lượt treo. Lệnh trên chạy một Cloud Run job nên tốn một khoản rất nhỏ.

Số chính thức là hóa đơn trên dashboard OpenAI. Giữ Auto recharge ở trạng thái tắt.

## 3. Ngừng dùng OpenAI ngay

Chuyển web về bản chỉ công bố Gemini (giao diện beta.2). API giữ nguyên và chỉ gọi Gemini:

```powershell
gcloud run services update-traffic scholarlens-web --project=scholarlens-dev --region=asia-southeast1 --to-revisions=scholarlens-web-r2f-161537a=100
```

## 4. Khóa API

- Secret `openai-api-key`, version 2. Chỉ tài khoản dịch vụ của API đọc được; web không có quyền.
- Nghi lộ khóa: thu hồi trên dashboard OpenAI. API nhận lỗi 401 và tự dùng Gemini.
- **Không tắt version 2 khi API còn dùng**: instance mới sẽ không khởi động được. Đổi khóa: chạy `deploy/product/set_openai_key.ps1`, sửa số version trong `deploy_private.ps1`, deploy, rồi mới tắt version cũ.

## 5. Tăng trần

Cần owner duyệt. Sửa `OPENAI_DAILY_USD_CAP` hoặc `OPENAI_TOTAL_USD_CAP` trong `deploy_private.ps1` rồi deploy revision mới. Không xóa hay sửa dòng trong sổ.
