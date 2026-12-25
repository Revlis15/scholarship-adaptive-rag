# Kiến trúc sản phẩm thực tế

Mô tả ScholarLens như đang chạy từ ngày 25/12/2026: web `v1.0.0-beta.4` (`a634f10`), API giữ nguyên bản của `v1.0.0-beta.3` (`a139fa6`). Đây **không** phải kiến trúc thực nghiệm Stage A–G; bảng so sánh ở mục 6.

## 1. Sơ đồ

Bản ảnh dùng cho luận văn và slide: [product_architecture.png](product_architecture.png).

```mermaid
flowchart TB
  U["Trình duyệt"] --> W["Web Next.js beta.4, Cloud Run công khai<br/>giao diện V3, đăng nhập, hạn mức, cổng công bố"]
  G["Google Login"] <--> W
  W -->|"Cloud Run IAM và assertion ký HS256"| A["API FastAPI (mã beta.3), Cloud Run riêng tư<br/>phạm vi, truy hồi, context, kiểm trích dẫn"]
  A -->|"mặc định, có trần USD"| M["OpenAI gpt-6-luna"]
  A -.->|"chỉ khi OpenAI không dùng được"| F["Gemini 3.5 Flash-Lite, Free Tier"]
  subgraph SQL["Cloud SQL sl-dev-pg, PostgreSQL 17 và pgvector"]
    D1["Database scholarlens<br/>tài khoản, hội thoại, hạn mức, sổ chi tiêu<br/>index lịch sử 79/378"]
    D2["Database scholarlens_r2<br/>index đang phục vụ 92/453"]
  end
  W --> D1
  A -->|"tìm kiếm"| D2
  A -->|"chỉ xác minh câu trả lời cũ, chống phát lại, sổ chi tiêu"| D1
  O["Owner ký allowlist Ed25519"] --> J["Job duyệt và job dựng index"]
  B["Cloud Storage: nguồn đã che dữ liệu cá nhân"] --> J
  J -->|"dựng một lần rồi niêm phong"| D2
```

## 2. Vai trò của từng phần

| Phần | Giữ | Không giữ |
|---|---|---|
| Web (Next.js) | Phiên, hội thoại, chương trình đã lưu, hạn mức, dữ liệu Khám phá đã duyệt | Không đọc index, không gọi model, không đọc khóa OpenAI |
| API (FastAPI) | Phạm vi câu hỏi, truy hồi, context, gọi model, kiểm trích dẫn | Không quyết định hạn mức, không đọc hội thoại |
| Job dựng index | Kiểm chữ ký, parse, chunk, embed, niêm phong | Không chạy trong request |

## 3. Đường đi của một câu hỏi

1. Web kiểm origin, phiên và hạn mức, rồi giữ trước ngân sách token.
2. Web gọi API bằng danh tính Cloud Run và một assertion dùng một lần.
3. API đối chiếu câu hỏi với chương trình, quốc gia và tên riêng trong kho. Tiền đề sai hoặc tên không có trong kho bị từ chối **trước khi gọi model**, không tốn token.
4. BGE-M3 mã hóa câu hỏi. pgvector trả 10 chunk gần nhất trong phạm vi cho phép (truy hồi dense, không BM25, không rerank).
5. Tối đa 8 chunk, trong giới hạn 3.000 token, được đưa vào một lần gọi OpenAI `gpt-6-luna`, sau khi giữ chỗ chi phí. OpenAI không dùng được thì gọi Gemini một lần ([quy tắc](PRODUCT_LLM_PROVIDER_AND_COST_RUNBOOK.md)).
6. API chỉ nhận nhãn trích dẫn thuộc bằng chứng của chính câu hỏi. Web quyết toán token và lưu câu trả lời cùng `index@identity`.

Web chỉ có một đường hỏi đáp là `/api/chat`. Đường `/api/ask` và chế độ `r3` cũ đã bỏ ở beta.4; thiếu cấu hình nhà cung cấp thì web trả 503, không tự chuyển sang backend khác.

## 4. Index niêm phong và index lịch sử

- Một index chỉ nhận tài liệu có trong allowlist do owner ký. Sau khi niêm phong, trigger của database chặn mọi thay đổi nội dung và thành viên.
- API từ chối khởi động với index có identity khác giá trị đã ghim.
- Mỗi kho dữ liệu mới có database riêng, vì metadata của tài liệu bị khóa cùng index chứa nó.
- Khi mở hội thoại cũ, API đối chiếu từng câu trả lời với đúng index đã sinh ra nó. Danh sách index lịch sử nằm trong cấu hình `SARAG_RAG_HISTORY_INDEXES`.
- Index lịch sử chỉ được đọc để xác minh, không tham gia tìm kiếm. Nguồn phải được phép ở cả index lịch sử và database đang phục vụ. Không xác minh được thì câu trả lời bị ẩn; bản ghi không bị sửa.

## 5. Bảo vệ

| Rủi ro | Cách chặn |
|---|---|
| Gọi thẳng API | IAM chỉ cho tài khoản dịch vụ của web; assertion hết hạn sau 60 giây, dùng một lần |
| Lộ nguồn chưa duyệt | Khám phá qua manifest công bố; Chat qua allowlist đã ký. Hai cổng độc lập |
| Dữ liệu cá nhân trong nguồn | Che trước khi lập chỉ mục |
| Web bị chiếm quyền | Vai trò database của web không kết nối được tới `scholarlens_r2` |
| API bị chiếm quyền | Vai trò đọc index chỉ có quyền đọc schema `rag` |
| Vượt chi phí | Hạn mức theo khách, tài khoản và ngày; ngân sách 150.000 token/ngày; OpenAI tối đa 0,05 USD/ngày và 1,50 USD tổng cộng |
| Gửi dữ liệu trước khi thông báo | Chỉ trang đã công bố OpenAI mới được ký chế độ `openai`; trang cũ chỉ dùng Gemini |

Cấu hình Cloud Run và các con số hạn mức: [runbook runtime](../SCHOLARLENS_PRODUCT_RUNTIME_RUNBOOK.md) mục 2–4.

## 6. Khác với kiến trúc thực nghiệm Stage A–G

| | Sản phẩm | Nghiên cứu (Stage A–G) |
|---|---|---|
| Mục đích | Phục vụ người dùng | So sánh cấu hình trên tập giữ kín |
| Kho dữ liệu | 92 nguồn, 453 chunk, cập nhật đến 24/12/2026 | 105 tài liệu, 438 chunk, khóa 16/11/2026 |
| Embedding, chunk | BGE-M3, 1.200 ký tự | BGE-M3, 1.200 ký tự |
| Điều phối truy hồi | Cố định | So sánh cấu hình cố định với **Adaptive RAG** |
| Rerank | Không | Không, luôn, hoặc có chọn lọc |
| Context | Tối đa 8 đoạn | 5 đoạn |
| Model sinh | `gpt-6-luna`, dự phòng `gemini-3.5-flash-lite` (trước `v1.0.0-beta.3`: chỉ Gemini) | Qwen3-8B BF16 trên CPU |
| Kiểm phạm vi và tiền đề | Có | Không thuộc thí nghiệm |
| Đánh giá | Kiểm thử chức năng, tiền đề sai, UAT | GAS, hai judge LLM |

**Khi viết luận văn:**
- Không dùng điểm GAS của nghiên cứu làm điểm chất lượng của sản phẩm.
- Sản phẩm **không dùng Adaptive RAG và không dùng Qwen3-8B**. Không viết rằng cấu hình sản phẩm dùng `gpt-6-luna` đã được đánh giá trong Stage A–G. Nhãn kỹ thuật `adaptive-rag/openai` trong phản hồi của web chỉ là tên cũ của đường gọi API.
- Index gọi là "lịch sử" là dữ liệu sản phẩm trước đó, không phải Research Corpus.
