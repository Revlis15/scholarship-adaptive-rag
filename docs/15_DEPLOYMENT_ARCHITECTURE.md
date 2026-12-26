# 15. Kiến trúc triển khai

Sơ đồ: [`diagrams/deployment-architecture.mmd`](diagrams/deployment-architecture.mmd). Trạng thái ghi nhận ngày 25/12/2026, bản `v1.0.0-beta.4`. Tài liệu này không xác nhận trạng thái cloud sau ngày đó.

| | Web `scholarlens-web` | API `scholarlens-api` |
|---|---|---|
| Truy cập | Công khai | Chỉ service account của web |
| CPU, RAM | 1 vCPU, 512 MiB | 1 vCPU, 4 GiB |
| Instance | 0–2 | 0–1 |
| Request đồng thời mỗi instance | 20 | 10 |
| Timeout request | 90 s | 60 s |
| Sẵn sàng | `/api/health` | `/ready`, sau khi nạp index và BGE-M3 |

- **Database:** Cloud SQL PostgreSQL 17, cấu hình nhỏ nhất, một instance, không dự phòng.
- **Khác:** Cloud Storage cho artifact, Secret Manager cho secret, Artifact Registry cho image. Vùng `asia-southeast1`.
- **Model embedding** nằm trong image API, kiểm bằng `deploy/product-api/bge-m3.sha256`; không tải lúc chạy.

## Vì sao câu đầu tiên chậm?

API thu về 0 instance khi rảnh. Câu đầu tiên chờ khoảng 40–55 giây để nạp model. Đây là đánh đổi để giảm chi phí.

## Giới hạn khi chạy

| Giới hạn | Giá trị |
|---|---|
| Khách | 4 câu/phút và 30 câu/ngày, **một bộ đếm chung** cho mọi khách |
| Tổng mọi khách | 50 câu/ngày |
| Tài khoản | 4 câu/phút, 20 câu/ngày |
| Đồng thời | 2 câu toàn hệ thống, 1 câu mỗi người |
| Token | 150.000 mỗi ngày |
| Chi phí OpenAI | 0,05 USD/ngày, 1,50 USD tổng cộng |

Khách dùng chung bộ đếm vì trên Cloud Run ứng dụng không tin địa chỉ IP trong header (`web/lib/server/client-identity.mjs`). Vì vậy trong thực tế, giới hạn 30 câu/ngày đạt trước giới hạn 50.

## Triển khai và quay lui

`deploy/product/deploy_private.ps1` chứa toàn bộ cấu hình. Các bước tạo tài nguyên tính phí và cần quyền của owner. Xem [runbook triển khai](product_final/PRODUCT_DEPLOYMENT_RUNBOOK.md), [runbook quay lui](product_final/PRODUCT_ROLLBACK_RUNBOOK.md), [runbook runtime](SCHOLARLENS_PRODUCT_RUNTIME_RUNBOOK.md).

**Push lên GitHub không triển khai gì.** `.github/workflows/ci.yml` chỉ chạy kiểm tra.
