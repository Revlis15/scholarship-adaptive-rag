# GCP dev — Mốc 8: Latency, tài nguyên và chi phí

Ngày: 23/11/2026, khoảng 3 giờ sau khi tạo tài nguyên. Nguồn: Cloud Monitoring ([metrics](gcp_dev_deploy_evidence/p7_metrics.json)) và thời gian đo phía client trong cloud smoke.

## Số đo

| Chỉ số | Web | API |
|---|---|---|
| Startup latency (cold start đầu tiên, gồm kéo image) | 3,1 giây | 6,1 giây |
| Request đầu sau deploy (phía client, từ Việt Nam) | ~513 ms | — |
| Request nóng (phía client) | 150–230 ms | 140–160 ms |
| Latency phía server, trung bình 2xx | 44 ms | 4 ms |
| RAM dùng / giới hạn | ~12 % của 1 GiB | ~16 % của 512 MiB |
| Instance tối đa | 1 | 1 |
| Deploy revision | 15 giây | 18 giây |

| Cloud SQL `sl-dev-pg` | Giá trị |
|---|---|
| CPU tối đa | 7,2 % |
| Bộ nhớ | **100 %** (614 MiB/614 MiB); db-f1-micro dùng toàn bộ RAM cho cache |
| Backend tối đa vào `scholarlens` | 1 (job và smoke chạy tuần tự) |
| `max_connections` | 25. Ngân sách: web 2 × 3 + job 1 + migrate 1 ≈ 8 |
| Job migrate/check | 17–25 giây mỗi lần, kể cả khởi động |
| Job ELT (5 tài liệu tổng hợp) | 18–31 giây |
| Truy vấn hybrid (BM25 + pgvector) | 11,5 ms |

## Chi phí

- **Dữ liệu billing có độ trễ.** Báo cáo chi phí trên Console thường cập nhật sau vài giờ đến 1 ngày, nên **chưa có số chi phí thực**.
- **Dự toán theo giá Catalog:** khoảng 13,3–14,5 USD/tháng, trong đó Cloud SQL khoảng 13,2 USD.
- **Budget:** 800.000 VND/tháng, cảnh báo 50/80/100 % và 100 % dự báo.

## Nhận xét (chưa tối ưu, theo nguyên tắc "chỉ tối ưu khi có số liệu")

1. **RAM web 12 % của 1 GiB:** có thể giảm xuống 512 MiB sau khi có số đo dưới tải thật (login, chat). Hiện mới có số đo khi gần như không tải.
2. **Cloud SQL báo dùng 100 % bộ nhớ.**
   - Chưa thấy lỗi hay restart, CPU thấp.
   - Nếu xuất hiện OOM hoặc restart dưới tải: lên `db-g1-small` ($0.049/giờ ≈ 35,8 USD/tháng) **sẽ vượt mục tiêu 30 USD**; cần owner duyệt lại ngân sách.
   - Không tự đổi.
3. **Cold start API 6,1 giây** (image Python 369 MB). Chấp nhận được cho dev với min 0. Giữ min 0 để không tốn tiền.
4. **Dừng Cloud SQL ngoài giờ gần như không tiết kiệm**, vì IP được tính phí khi instance dừng (xem mốc 1).
