# GCP dev — Mốc 4: Database migrations

Ngày: 23/11/2026. Kết luận: **`MIGRATIONS_APPLIED`**. Áp lúc chưa có service nào ghi vào DB, nên không có hai phiên bản ứng dụng chạy song song.

| Job (Cloud Run, `sl-migrator`) | Execution | Kết quả |
|---|---|---|
| `scholarlens-web-migrate` (web image, `node scripts/migrate.mjs`) | `…-m4t86` | Áp 4 file: `20261106120000_v1_2_user_data`, `20261115090000_v1_2_budget_reservations`, `20261116090000_v1_2_global_provider_slots`, `20261123090000_v1_2_dispatch_state` |
| `scholarlens-rag-migrate` (api image, `sarag-job migrate`) | `…-cwl2m` **FAIL** → `…-btfcj` PASS | Lần đầu lỗi do lệnh triển khai, không do code (xem mục Sự cố). Lần sau áp `0001_rag_foundation.sql` |
| `scholarlens-db-roles` ([script](gcp_dev_deploy_evidence/db_roles_bootstrap.py)) | `…-ll7zh`, `…-lcwm7` FAIL, `…` PASS | Tạo `sl_app`, `sl_rag` không superuser, không CREATEDB/CREATEROLE, không là thành viên cloudsqlsuperuser; 40 quyền bảng cho `sl_app` trên `public`, 47 cho `sl_rag` trên `rag` |
| `scholarlens-web-migrate` chạy lại | `…-2fb4w` | `applied=[]`: idempotent |

Kiểm tra DB ([db_check](gcp_dev_deploy_evidence/p4_03_db_check.json)):
- PostgreSQL **17.11**; **pgvector 0.8.7** (bản đã test local);
- `max_connections=25`;
- 11 bảng `public` và 11 bảng `rag`; 64 global slot;
- `sl_app` không có CREATE trên `public` và không dùng được schema `rag`; `sl_rag` không đọc được `public.users`;
- `rag.chunk_embeddings` thuộc sở hữu `sl_rag`.

## Sự cố và cách xử lý

1. **RAG migrate lần đầu exit lỗi "Application exec likely failed".**
   - Nguyên nhân: Git Bash (MSYS) đổi `/app/.venv/bin/sarag-job` trong `--command` thành `C:/Program Files/Git/app/...`.
   - Xử lý: các lệnh có đường dẫn trong container được chạy bằng PowerShell. Không đổi image.
2. **Job phân quyền chạy lại thì lỗi** `permission denied to alter role … Only roles with the SUPERUSER attribute may change the SUPERUSER attribute`.
   - Nguyên nhân: Cloud SQL từ chối `ALTER ROLE … NOSUPERUSER` ngay cả khi giá trị không đổi.
   - Xử lý: nhánh "role đã tồn tại" chỉ đặt `LOGIN PASSWORD`; thuộc tính được kiểm lại sau đó.
3. **ELT trên cloud lỗi** `permission denied for schema rag` khi đăng ký model (mốc 7).
   - Nguyên nhân: `CREATE INDEX` (HNSW theo model) cần quyền CREATE trên schema.
   - Xử lý: thêm `GRANT CREATE ON SCHEMA rag TO sl_rag`, chỉ trong schema `rag`. Test local không lộ lỗi này vì dùng superuser.
   - Đây là điều chỉnh cấu hình DB, không đổi code đã commit. Script phân quyền nằm trong evidence; nên đưa vào repo ở commit sau.
