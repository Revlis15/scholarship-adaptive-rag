# 13. Mô hình dữ liệu

Sơ đồ: [`diagrams/data-flow.mmd`](diagrams/data-flow.mmd). PostgreSQL 17. Migration chỉ thêm, không sửa file đã áp dụng.

## Schema `public`: ứng dụng web

Migration: `web/netlify/database/migrations/` (4 file).

| Bảng | Khóa | Nội dung |
|---|---|---|
| `users` | `id`; `google_sub` duy nhất | Email, tên, ảnh |
| `saved_programmes` | `user_id`, `programme_id` | Chương trình đã lưu |
| `chat_threads` | `id` → `users` | Hội thoại |
| `chat_messages` | `id` → `chat_threads` | Vai trò, nội dung, provider, `metadata` JSON |
| `rate_counters` | `bucket`, `window_start` | Bộ đếm; `bucket` chứa mã tài khoản nội bộ, hoặc hash có khóa của địa chỉ khách, hoặc một mã chung cho mọi khách |
| `chat_leases` | `subject` | Mỗi người một câu đang chạy |
| `chat_budget_days` | ngày | Token đã giữ và đã dùng |
| `chat_reservations` | `id` | Giữ chỗ: `RESERVED`, `DISPATCHED`, đã quyết toán, hết hạn |
| `chat_global_slots` | số slot | Số request đồng thời toàn hệ thống |

Xóa `users` kéo theo xóa hội thoại, tin nhắn và chương trình đã lưu. `rate_counters` và `chat_reservations` không có khóa ngoại tới `users`, nên mã tài khoản nội bộ còn lại ở đó.

## Schema `replay`

| Bảng | Nội dung |
|---|---|
| `assertions` | Mã giữ chỗ và `jti` đã dùng |
| `llm_spend` | Chi phí tối đa đã giữ và chi phí thật của model trả phí |

## Schema `rag`: index

Migration: `src/sarag/storage/migrations/` (9 file). 14 bảng.

| Nhóm | Bảng |
|---|---|
| Lượt chạy | `ingestion_runs`, `document_steps` |
| Tài liệu | `documents`, `parsed_documents` |
| Chunk | `chunk_sets`, `chunks` |
| Vector | `embedding_models`, `chunk_embeddings` |
| Index | `indexes`, `index_members` |
| Phê duyệt, thu hồi | `seal_approvals`, `approval_revocations`, `policy_state` |
| Thí nghiệm | `experiments` |

```mermaid
erDiagram
  documents ||--o{ chunk_sets : co
  chunk_sets ||--o{ chunks : gom
  chunks ||--o{ chunk_embeddings : co
  embedding_models ||--o{ chunk_embeddings : tao
  embedding_models ||--o{ indexes : dung
  indexes ||--o{ index_members : gom
  chunk_sets ||--o{ index_members : thuoc
  users ||--o{ chat_threads : so_huu
  chat_threads ||--o{ chat_messages : gom
  users ||--o{ saved_programmes : luu
```

## Bất biến do database bảo vệ

| Bất biến | Cơ chế |
|---|---|
| Chỉ tài liệu `ADMITTED` vào index | Trigger `index_member_admitted` |
| Index đã niêm phong không đổi nội dung | Trigger trong migration 0002, 0003 |
| Vòng đời index chỉ qua hàm | `rag.create_index`, `rag.seal_index`, `rag.quarantine_index` |
| Phê duyệt và thu hồi chỉ ghi thêm | Trigger `append_only` |

**Danh tính index** gồm hash cấu hình, hash model và digest tập thành viên. Mỗi câu trả lời lưu kèm `index@danh tính`, nhờ đó kiểm lại được bằng đúng index đã sinh ra nó.

## Vai trò

| Vai trò | Quyền |
|---|---|
| Web | Đọc, ghi `public` |
| Reader (API) | Chỉ đọc `rag` |
| Replay (API) | `replay.assertions`, `replay.llm_spend` |
| RAG (job) | Ghi nội dung; đổi vòng đời index chỉ qua hàm |
| Approver | Ghi thêm `seal_approvals` |

Tạo bằng `sarag-job bootstrap-roles`; mã ở `src/sarag/storage/postgres.py` `bootstrap_runtime_roles`.
