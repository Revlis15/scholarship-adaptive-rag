# Runbook cập nhật kho dữ liệu

Kho dữ liệu đang đóng băng. Mỗi lần cập nhật cần owner duyệt nguồn, ký allowlist và duyệt triển khai.

## Quy tắc

1. **Mỗi kho mới có database riêng** trên `sl-dev-pg`. Không dựng cạnh index cũ trong cùng database: metadata của tài liệu bị khóa, và 79 tài liệu sẽ bị từ chối như lần dựng ngày 24/12/2026.
2. Không sửa hay xóa index còn câu trả lời gắn vào.
3. Nguồn chưa đủ bằng chứng giữ HOLD. Không suy diễn hạn nộp, giá trị hoặc điều kiện.
4. Không dùng dữ liệu sản phẩm để sửa Research Corpus hoặc kết quả nghiên cứu.
5. Claude và các job không giữ khóa ký. Chỉ owner ký.

## Các bước

| # | Việc | Điều kiện qua |
|---|---|---|
| 1 | Thu thập, lưu bản gốc kèm SHA-256, parse, che dữ liệu cá nhân, phân loại | Mỗi nguồn có quyết định và lý do |
| 2 | Tạo index ID mới, manifest, `product-sources`, allowlist chưa ký với epoch cao hơn | Dựng thử trên máy: SEALED đủ nguồn |
| 3 | Chạy bộ chức năng, bộ tiền đề sai và phép so phạm vi | Không câu nào mất phạm vi ngoài ý muốn |
| 4 | Owner ký allowlist và duyệt công bố | Chữ ký hợp lệ |
| 5 | Backup Cloud SQL | `SUCCESSFUL` |
| 6 | Tạo database mới, ví dụ `scholarlens_r3`; tạo bốn secret kết nối mới | Không ghi đè secret cũ |
| 7 | Chạy lần lượt migrate, cấp quyền, duyệt niêm phong, dựng index | SEALED đủ nguồn; web và replay không có quyền kết nối |
| 8 | Kiểm index bằng vai trò đọc của API, lấy identity | Đủ nguồn, không thừa, digest khớp |
| 9 | Sửa `deploy_private.ps1` như bên dưới, commit, chạy lại test | Test đạt |
| 10 | Triển khai theo [PRODUCT_DEPLOYMENT_RUNBOOK.md](PRODUCT_DEPLOYMENT_RUNBOOK.md) | Câu trả lời của **mọi** index trước vẫn hiển thị |

## Sửa `deploy_private.ps1`

1. Thêm index đang phục vụ vào `$HistoryIndexes`:

```text
sl-product-hust-rolling92-bgem3-v1@6279fd4829f9471eb7ce05ef0e38a4053c3f41b4473edf023213b31fb6173eea=SARAG_RAG_HISTORY_DATABASE_URL_R2
```

2. Thêm `SARAG_RAG_HISTORY_DATABASE_URL_R2=r2-api-database-url:1` vào `$secrets` của API.
3. Đổi `$Index`, `$IndexIdentity` và secret của `SARAG_RAG_DATABASE_URL` sang kho mới.

Giữ nguyên mục của index 79 nguồn. Không cần sửa mã cho index lịch sử.

## Tên hiển thị của nguồn mới

Từ beta.4, nguồn không có tên đã duyệt hiện là "Tài liệu trên <tên miền>". Thêm tên vào `web/content/source-titles.json` sau khi owner duyệt. Cổng deploy chỉ nhận tệp này khi nó gồm mã nguồn, tên thuần chữ và mọi mục đã duyệt. Đổi tên không cần dựng lại index, nhưng cần deploy web.

## Công cụ của lần trước

Các script sau có ID và số lượng ghi cứng cho lần 24/12/2026. **Sao chép rồi sửa, không chạy lại nguyên trạng.**

| Thư mục | Script | Việc |
|---|---|---|
| `ScholarLens-Product-Corpus-Refresh-20261224/scripts` | `build_sanitized.py`, `build_index_package.py`, `local_test_build.py`, `stage_cloud_elt.py`, `product_elt_cloud.py` | Bước 1–4, 7 |
| `ScholarLens-Product-Deploy-20261224/scripts` | `make_r2_secrets.py`, `r2_grants.py`, `make_r2_jobs.py`, `r2_rehearsal.py` | Bước 6–7 |
| `ScholarLens-Product-Deploy-20261224/scripts` | `index_check.py`, `stored_answers.sh`, `cutover_rehearsal.sh`, `explore_live.py` | Bước 8, 10 |

## Thu hồi một nguồn đang phục vụ

Đặt `admission='REJECTED'` cho tài liệu trong `rag.documents` của database đang phục vụ, bằng vai trò có quyền ghi. Nếu tài liệu chỉ còn trong index lịch sử, thu hồi ở database chứa index đó. Câu trả lời đã lưu dùng nguồn này sẽ bị ẩn, bản ghi không bị xóa. Cách này đã được diễn tập trên máy, chưa dùng trên production.

Việc này chỉ tác động tới Chat. Muốn gỡ nguồn khỏi Khám phá phải sửa manifest công bố và deploy web.
