# GCP dev — Mốc 6: OAuth và Gemini smoke

Ngày: 23/11/2026. Kết luận: **`BLOCKED_ON_OWNER_ACTIONS`**. Đã chuẩn bị xong; chưa chạy login thật hay gọi Gemini.

## Vì sao chưa chạy

1. **OAuth cần thao tác trên Console.** Client "ScholarLens Web" chỉ quản lý được qua Google Auth Platform (Console); gcloud không sửa được. Client secret là secret: Claude không đọc, không nhập hộ.
2. **Web đang private.** Trình duyệt không mang được IAM token, nên luồng OAuth (redirect về `…/api/auth/callback/google`) chỉ chạy được khi web cho phép truy cập không xác thực. Mở URL dev là quyết định của owner.
3. **Gemini key:** theo yêu cầu, phải xác minh key thuộc project nào và quota trước, và chỉ được dùng khi owner cho phép.

## Owner cần làm (theo thứ tự)

1. **Google Auth Platform → Clients → ScholarLens Web:**
   - **thêm** Authorized redirect URI `https://scholarlens-web-799956999127.asia-southeast1.run.app/api/auth/callback/google` (giữ nguyên URI Netlify hiện có);
   - thêm Authorized JavaScript origin `https://scholarlens-web-799956999127.asia-southeast1.run.app` nếu Console yêu cầu.
2. **Audience:** giữ chế độ Testing. Thêm 1–2 Gmail thử nghiệm (không dùng dữ liệu cá nhân thật trong nội dung smoke).
3. **Nạp client secret** (giá trị không xuất hiện trong chat hay log):
   ```
   gcloud --account=nguyenxnghia151@gmail.com --project=scholarlens-dev secrets versions add google-client-secret --data-file=-
   ```
   Dán secret, rồi Ctrl+Z, Enter (Windows). Gửi cho Claude **Client ID** (không phải secret).
4. **Quyết định mở URL dev:** `allUsers` được `roles/run.invoker` trên `scholarlens-web`.
   - Khi manifest còn PENDING, guest chỉ thấy trang "đang chờ phê duyệt" và Chat bị chặn.
   - API vẫn private.
5. **Gemini:**
   - xác nhận key thuộc project nào và giới hạn API của key;
   - nạp vào `gemini-api-key` bằng lệnh tương tự bước 3;
   - cho phép tối đa 2 prompt tổng hợp.

Sau đó Claude sẽ:
- cập nhật service: `GOOGLE_CLIENT_ID`, gắn secret `GOOGLE_CLIENT_SECRET` (và `GEMINI_API_KEY`, `GEMINI_MODEL` nếu được duyệt);
- smoke login, session, logout: cookie `__Secure-`/`__Host-`, state + PKCE, user thường không phải admin, xóa account test;
- Gemini: tối đa 2 prompt tổng hợp; chỉ ghi model, thời gian, số ký tự, token và mã lỗi.

## Đề xuất: dữ liệu tổng hợp cho dev (chưa triển khai)

Khi manifest còn PENDING, Chat của guest luôn trả `PUBLICATION_UNAVAILABLE`, nên không kiểm được đầu-cuối luồng chat, 429 và SEC-02 trên cloud.

Đề xuất một cơ chế **không bỏ qua gate**:
- **Snapshot dev riêng**, ví dụ `web/content/dev_synthetic/`: chỉ gồm 2–3 chương trình **tổng hợp, ghi rõ SYNTHETIC**, cùng manifest riêng của nó.
- **Ký duyệt:** owner tự ký `OWNER_APPROVED` cho snapshot tổng hợp này.
- **Chọn lúc build, không lúc runtime:** build arg `SARAG_CONTENT_PROFILE=dev-synthetic` chọn snapshot. Image production không bao giờ chứa snapshot này; deploy gate từ chối profile dev cho build production.
- **Snapshot HUST không đổi:** `HUST-R3-META-2.1.4` và manifest của nó giữ nguyên `PENDING_OWNER_PUBLICATION_APPROVAL`.

Cơ chế này cần một lượt thiết kế và review bảo mật riêng (SEC-01), nên **chưa làm**.
