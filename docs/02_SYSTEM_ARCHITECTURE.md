# 02. Kiến trúc hệ thống

Sơ đồ nguồn: [`diagrams/system-architecture.mmd`](diagrams/system-architecture.mmd), [`diagrams/component-diagram.mmd`](diagrams/component-diagram.mmd), [`diagrams/system-context.mmd`](diagrams/system-context.mmd).

```mermaid
flowchart LR
  U[Trình duyệt] --> W["Web: Next.js + BFF<br/>Cloud Run công khai"]
  W <--> G[Google sign-in]
  W -->|"Cloud Run IAM +<br/>assertion HS256 dùng một lần"| A["API: FastAPI<br/>Cloud Run riêng tư"]
  A -->|mặc định| O[OpenAI gpt-6-luna]
  A -.->|chỉ khi OpenAI không dùng được| F[Gemini 3.5 Flash-Lite]
  W --> D[("PostgreSQL ứng dụng:<br/>tài khoản, hội thoại, hạn mức")]
  A -->|chống phát lại, sổ chi tiêu| D
  A -->|chỉ đọc| I[("PostgreSQL + pgvector:<br/>index đã niêm phong")]
  S[Danh sách nguồn owner ký] --> J[Job ELT] --> I
```

## Hai tiến trình, hai trách nhiệm

| | Web (`web/`) | API (`src/sarag/`) |
|---|---|---|
| Sở hữu | Giao diện, phiên, tài khoản, hạn mức, hội thoại | Phạm vi câu hỏi, truy hồi, context, gọi model, trích dẫn |
| Không làm | Không giữ API key OpenAI, không truy hồi | Không tự quyết hạn mức người dùng |
| Quyền database | Đọc, ghi bảng `public` | Chỉ đọc schema `rag`; ghi `replay` bằng role riêng |

Web có thể hiển thị danh mục khi API chưa bật. Mọi quyền được kiểm ở server; ẩn nút trên giao diện không thay cho kiểm quyền.

## Mã Python theo tầng

| Tầng | Thư mục | Nội dung |
|---|---|---|
| Ứng dụng | `src/sarag/app` | FastAPI, điều phối sản phẩm, CLI sandbox |
| Pipeline | `src/sarag/pipeline` | Chunk, embedding, truy hồi, context cấu hình được. **Sản phẩm dùng tầng này** |
| Lõi nghiệp vụ | `src/sarag/domain` | Prompt và `LLMPort` (sản phẩm dùng); nguồn, parse, index, BM25, RRF của sandbox |
| Adapter | `src/sarag/adapters` | Parser, kho object, embedding, model sinh, HTTP ra ngoài |
| Lưu trữ | `src/sarag/storage` | PostgreSQL, pgvector, migration, vai trò |
| Job | `src/sarag/jobs` | Dựng index, allowlist có chữ ký, phê duyệt niêm phong |
| Hợp đồng | `src/sarag/contracts` | Định danh, lỗi, vị trí trích dẫn |

**Hai bộ truy hồi cùng tồn tại.** `domain/retrieval` phục vụ sandbox dùng fixture tổng hợp. `pipeline/retrieval.py` phục vụ sản phẩm và nghiên cứu. Khi trình bày sản phẩm, chỉ nói về bộ thứ hai.

## Năm quyết định thiết kế nên nhớ

1. **Index niêm phong.** Owner ký danh sách nguồn; job dựng index; trigger trong database chặn sửa nội dung sau khi niêm phong. Xem `src/sarag/storage/migrations/0003_sealed_content_integrity.sql`.
2. **Giữ chỗ hạn mức trước khi gọi model.** `reserveBudget` → `runReserved` → `settleBudget`. Timeout hoặc lỗi không rõ được tính đủ phần đã giữ; nhà cung cấp từ chối trước khi sinh thì chỉ tính phần đầu vào.
3. **Assertion dùng một lần.** Web ký HS256, sống 60 giây, gắn với hash của body và mã giữ chỗ. API tiêu thụ mã này trước khi gọi model, nên phát lại không sinh thêm chi phí.
4. **Model chỉ được trích dẫn nhãn đã cấp.** `GroundedGenerator` từ chối đầu ra có nhãn không nằm trong context.
5. **Kiểm quyền nguồn hai lần.** Trước khi gửi cho model và trước khi trả lời. Nguồn bị thu hồi giữa chừng thì câu trả lời không được trả ra.

## Thang thời gian chờ

Model 25 s < web chờ API 55 s < assertion 60 s = request API 60 s < request web 90 s.

API chỉ cho model phần thời gian web còn chờ: thời điểm assertion hết hạn trừ 8 s. Còn dưới 3 s thì không gọi model. Trong 25 s đó, OpenAI được tối đa 17 s để còn 8 s cho Gemini.

## Hai database

| Database | Nội dung |
|---|---|
| `scholarlens` | Tài khoản, hội thoại, hạn mức, chống phát lại, sổ chi tiêu; index lịch sử 79 nguồn |
| `scholarlens_r2` | Index đang phục vụ: 92 nguồn, 453 chunk |

Chi tiết bảng ở [mô hình dữ liệu](13_DATA_MODEL.md). Cấu hình cloud ở [kiến trúc triển khai](15_DEPLOYMENT_ARCHITECTURE.md).
