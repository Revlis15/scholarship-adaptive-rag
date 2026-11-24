# ScholarLens GCP dev · Báo cáo vận hành

24/11/2026 · `sl-dev-pg` PostgreSQL 17, Enterprise `db-f1-micro`, RUNNABLE, TLS `ENCRYPTED_ONLY`, 10 GB SSD.

## Cloud SQL

Monitoring được truy vấn cho 24 giờ đến khoảng 06:33 UTC. Có khoảng 955 mẫu sau thời điểm tạo instance.

| Chỉ số | Mẫu cuối và dải đo |
|---|---|
| Memory utilization | 100%, min 97,4%, max 100% |
| Memory Usage / Cache / Free | 6,0% / 5,4% / 88,5% lúc 06:32 UTC. Usage tối đa 12,9%, Cache tối đa 21,2%, Free thấp nhất 67,5%. |
| CPU | 6,3% lúc 06:31 UTC, đỉnh 7,2% |
| Backend `scholarlens` | 0 ở mẫu cuối, max 2. `cloudsqladmin` có 2. Giới hạn 25 theo DB check. |
| Disk | 109 MB/10,46 GB tại mẫu cuối, khoảng 1,0% |
| Uptime và restart | 954/954 mẫu up. Chỉ thấy startup provisioning 14:37 UTC ngày 23/11. Không thấy OOM hoặc restart trong logs đã lọc. |

Memory Usage, Cache và Free đo riêng cho thấy còn headroom trong tải quan sát. OS page cache có thể thu hồi. Backup volume hoàn tất lúc 21:25 UTC. Evidence trước đó ghi các batch ELT nhỏ, migration và hybrid query synthetic 11,5 ms. Chưa có số latency DB ứng dụng dưới tải real provider hoặc login. [Cloud SQL metrics](https://docs.cloud.google.com/sql/docs/postgres/admin-api/metrics) · [Memory analysis](https://docs.cloud.google.com/sql/docs/postgres/optimize-high-memory-usage)

Job `scholarlens-s2s-check-cwf6b` kết nối bằng `sl_app`, đọc trạng thái schema và connection trong 14 ms. Quan sát 1 active và 0 idle trong phạm vi role có thể xem. Health Web canonical sau rollout 98 ms từ client. Monitoring ghi mean 49,21 ms trên 18 request của revision mới. Startup distribution chỉ có một mẫu 0 ms nên thiếu số cold start đáng tin cậy.

## Quyết định vận hành

- Giữ tier hiện tại. Pool Web tối đa 3, idle timeout 10 giây và tối đa 2 instance, tức tối đa 6 kết nối Web. API health-only không sử dụng DB. Web concurrency 20, API 10. Các job lịch sử chạy từng lượt. Giữ budget kết nối dưới 25 khi thêm job cùng lúc.
- Cloud Billing Reports nhóm theo Project cho kỳ 01–23/11 ghi `scholarlens-dev` có 4.095 VND usage, 4.095 VND savings, subtotal 0 VND. Giá dự toán lịch sử 13,3–14,5 USD/tháng. Console Budgets & caps xác nhận 800.000 VND/tháng và bốn ngưỡng 50/80/100/100%. Threshold basis theo evidence tạo budget là actual 50/80/100% và forecast 100%. Xem ngày charge của báo cáo khi đối soát. [Cloud Billing Reports](https://docs.cloud.google.com/billing/docs/how-to/reports)
- Giữ giới hạn timeout DB và SEC-02. Dữ liệu dev hiện tại không có bằng chứng về memory pressure hoặc connection saturation để đổi tier, pool, concurrency hay batch.

## IAM

Default Compute SA `799956999127-compute@developer.gserviceaccount.com` còn Editor. Hai Cloud Run services, bảy jobs và audit evidence hiện có dùng các service account workload chuyên biệt. Cloud Build, Compute, Cloud Asset và Policy Simulator đều không xuất hiện trong enabled APIs khi kiểm tra. Audit Data Access chưa có coverage toàn phần, nên phạm vi dependency ngoài Cloud Run chưa xác minh đủ để gỡ Editor. Compute SA tiếp tục hoạt động. OpenAI accessor cấp riêng cho `sl-web-run`. API identity không nhận LLM credentials.
