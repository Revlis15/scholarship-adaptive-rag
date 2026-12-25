# Runbook triển khai

Sản phẩm đang đóng băng: **chỉ dùng khi owner mở lại và duyệt**. Tài liệu này dành cho trường hợp chỉ đổi mã. Muốn đổi dữ liệu, xem [PRODUCT_CORPUS_UPDATE_RUNBOOK.md](PRODUCT_CORPUS_UPDATE_RUNBOOK.md).

**Ví dụ gần nhất:** beta.4 chỉ đổi web. Kế hoạch, script kiểm tra và kết quả nằm ở `ScholarLens-Refinement-Beta4/20_…`, `deploy/`, `22_…`. Khi chỉ đổi web: bỏ mọi bước của API, không chuyển traffic API.

## 1. Chuẩn bị

1. Worktree sạch, ghi lại commit.
2. Toàn bộ test đạt: Python, web unit, web e2e, build, `scripts/check_repo_hygiene.py`.
   Chạy thêm `npm run build` với `CONTEXT=production`: build thường trên máy không qua cổng kiểm tra dữ liệu, và cổng này từng làm hỏng build production mà không ai biết.
3. Ghi lại revision đang nhận traffic. Đây là đích rollback.
4. Tạo backup và chờ `SUCCESSFUL`:

```powershell
gcloud sql backups create --instance=sl-dev-pg --project=scholarlens-dev
```

## 2. Build và deploy, chưa có traffic

```powershell
$AR = "asia-southeast1-docker.pkg.dev/scholarlens-dev/scholarlens"; $C = git rev-parse --short=7 HEAD
docker build -f deploy/product-api/Dockerfile --label org.opencontainers.image.revision=$C -t "$AR/api:r-$C" .
docker build -f web/Dockerfile --label org.opencontainers.image.revision=$C -t "$AR/web:r-$C" .
docker push "$AR/api:r-$C"; docker push "$AR/web:r-$C"     # ghi lại hai digest
pwsh deploy/product/deploy_private.ps1 -Service api -Image "$AR/api@sha256:<digest>" -Commit $C -Suffix "r-$C" -Tag t-next
pwsh deploy/product/deploy_private.ps1 -Service web -Image "$AR/web@sha256:<digest>" -Commit $C -Suffix "r-$C" -Tag t-next
```

`deploy_private.ps1` là nơi duy nhất chứa cấu hình runtime: index, identity, index lịch sử, secret, hạn mức, nhà cung cấp model và trần chi tiêu. Script không chuyển traffic.

**Lưu ý:** không thêm `--no-allow-unauthenticated` cho web. Cờ đó gỡ quyền truy cập công khai của cả service ngay lập tức.

## 3. Kiểm tra trên URL của tag

- `/ready` của API trả 200 khi gọi bằng danh tính được phép; ẩn danh nhận 403.
- Web trả 200 ở `/`, `/privacy`, `/terms`, `/api/health`.
- Khám phá đủ 30 chương trình, 33 kỳ, 68 nguồn.
- Web cũ chạy được với API mới, vì hai service không đổi cùng lúc.
- Câu trả lời đã lưu vẫn hiển thị đủ.
- Smoke với model thật, trong số lượt và chi phí owner duyệt. Muốn chắc chắn không gọi Gemini, dùng bản sao script không có `SARAG_GENERATION_FALLBACK_PROVIDER`.
- Mỗi địa chỉ mạng có 30 câu khách mỗi ngày, mọi khách cộng lại 50: smoke qua web làm giảm lượt của khách thật.
- Đăng nhập Google và chat bằng trình duyệt chỉ chạy trên địa chỉ production, không chạy trên URL của tag.

URL của tag web cũng công khai. Gỡ tag khi kiểm xong.

## 4. Chuyển traffic: API trước, web sau

```powershell
gcloud run services update-traffic scholarlens-api --project=scholarlens-dev --region=asia-southeast1 --to-revisions=<revision API>=100
# kiểm tra nhanh, rồi:
gcloud run services update-traffic scholarlens-web --project=scholarlens-dev --region=asia-southeast1 --to-revisions=<revision web>=100
```

## 5. Sau khi chuyển

- Không có 5xx mới, không có `preload failed`, không có cảnh báo về index lịch sử.
- `chat_budget_days`: `inflight` và `reserved` bằng 0 khi hệ thống rảnh.
- Số tài khoản, hội thoại và chương trình đã lưu không giảm.

Gặp trích dẫn sai nguồn, câu trả lời ngoài phạm vi hoặc 5xx tăng thì rollback ngay.

Cấu hình chi tiết và lịch sử: [runbook runtime](../SCHOLARLENS_PRODUCT_RUNTIME_RUNBOOK.md). Khi hai tài liệu khác nhau về thứ tự chuyển traffic hoặc IAM, tài liệu này đúng.
