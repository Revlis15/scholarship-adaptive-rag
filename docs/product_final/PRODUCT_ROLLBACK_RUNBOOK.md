# Runbook rollback

Rollback chỉ chuyển traffic. Không sửa database, index hay secret.

## Từ beta.4 về beta.3: chỉ web

```powershell
gcloud run services update-traffic scholarlens-web --project=scholarlens-dev --region=asia-southeast1 --to-revisions=scholarlens-web-oai-a139fa6=100
```

API, dữ liệu và model không đổi. Đây là bước lùi đầu tiên cho mọi lỗi của giao diện mới. Đã diễn tập trên máy bằng đúng image, chưa phải dùng trên production.

Quay lại beta.4:

```powershell
gcloud run services update-traffic scholarlens-web --project=scholarlens-dev --region=asia-southeast1 --to-revisions=scholarlens-web-b4-a634f10=100
```

## Về beta.2: web trước, API sau

```powershell
gcloud run services update-traffic scholarlens-web --project=scholarlens-dev --region=asia-southeast1 --to-revisions=scholarlens-web-r2f-161537a=100
gcloud run services update-traffic scholarlens-api --project=scholarlens-dev --region=asia-southeast1 --to-revisions=scholarlens-api-r2-2145e46=100
```

Đây là bản `v1.0.0-beta.2`: cùng kho dữ liệu, dùng Gemini. Mọi câu trả lời vẫn hiển thị. API cũ chạy được với bảng `replay.llm_spend`; không cần gỡ bảng. Chỉ muốn ngừng dùng OpenAI thì chạy lệnh thứ nhất là đủ.

**Không để web mới chạy với API cũ**: API cũ từ chối chế độ `openai` và Chat báo lỗi.

## Lùi thêm một bước nữa: kho dữ liệu cũ

Chỉ khi kho dữ liệu 92 nguồn có vấn đề, vẫn web trước, API sau:

```powershell
gcloud run services update-traffic scholarlens-web --project=scholarlens-dev --region=asia-southeast1 --to-revisions=scholarlens-web-beta-9b306dd=100
gcloud run services update-traffic scholarlens-api --project=scholarlens-dev --region=asia-southeast1 --to-revisions=scholarlens-api-fuat-8854561=100
```

## Khi nào rollback

- API không sẵn sàng, hoặc lỗi 5xx tăng.
- Câu trả lời trích sai nguồn hoặc vượt phạm vi.
- Nguồn chưa duyệt hoặc dữ liệu cá nhân bị lộ. Nếu cần ngắt truy cập ngay, gỡ quyền công khai của web:

```powershell
gcloud run services remove-iam-policy-binding scholarlens-web --project=scholarlens-dev --region=asia-southeast1 --member=allUsers --role=roles/run.invoker
```

Một vài lỗi `PROVIDER_ERROR` riêng lẻ không phải lý do để rollback.

## Sau khi lùi về kho dữ liệu cũ

| | Kết quả |
|---|---|
| Chat | Dùng index cũ, 79 nguồn |
| Khám phá | 20 chương trình, 22 kỳ, 53 nguồn |
| Tài khoản, chương trình đã lưu | Giữ nguyên |
| Câu trả lời từ index cũ | Vẫn hiển thị |
| Câu trả lời từ index mới | Tạm bị ẩn; bản ghi còn, hiện lại khi quay về bản mới |

Kiểm tra: `/` và `/api/health` trả 200; API ẩn danh trả 403.

## Quay lại bản hiện tại: API trước, web sau

```powershell
gcloud run services update-traffic scholarlens-api --project=scholarlens-dev --region=asia-southeast1 --to-revisions=scholarlens-api-oai-a139fa6=100
gcloud run services update-traffic scholarlens-web --project=scholarlens-dev --region=asia-southeast1 --to-revisions=scholarlens-web-b4-a634f10=100
```

## Phải giữ để rollback được

- Các revision ở trên (web `b4-a634f10`, `oai-a139fa6`, `r2f-161537a`, `beta-9b306dd`; API `oai-a139fa6`, `r2-2145e46`, `fuat-8854561`) và image của chúng trong Artifact Registry.
- Index `sl-product-hust-strict79-bgem3-v1` trong database `scholarlens`.
- Các secret `api-database-url`, `api-replay-database-url`, `api-assertion-key`, `web-database-url`, `nextauth-secret`, `google-client-secret`, `gemini-api-key`, `r2-api-database-url` và `openai-api-key`, đúng version đang dùng.

## Khôi phục backup là bước cuối cùng

Backup `1798101999913` (24/12/2026 08:46Z) chụp toàn bộ instance **trước** khi có index mới. Backup `1798122300835` (24/12/2026) chụp sau khi có index mới và trước khi có sổ chi tiêu. Backup `1798138704551` (24/12/2026 18:59Z) chụp ngay trước beta.4. Khôi phục sẽ mất dữ liệu người dùng tạo sau thời điểm chụp; với backup đầu tiên còn mất cả `scholarlens_r2`. Chỉ làm khi dữ liệu hỏng và owner duyệt riêng. Instance không bật khôi phục theo thời điểm; có thêm backup tự động hằng ngày.
