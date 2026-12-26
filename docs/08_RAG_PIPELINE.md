# 08. Pipeline RAG của sản phẩm

Sơ đồ: [`diagrams/rag-pipeline.mmd`](diagrams/rag-pipeline.mmd), [`diagrams/retrieval-flow.mmd`](diagrams/retrieval-flow.mmd), [`diagrams/ingestion-flow.mmd`](diagrams/ingestion-flow.mmd). Cấu hình đang dùng: [`deploy/product-api/pipeline.wave2-e004m-extended.json`](../deploy/product-api/pipeline.wave2-e004m-extended.json).

## Chuẩn bị dữ liệu (offline)

| Bước | Mã | Giá trị của sản phẩm |
|---|---|---|
| Kiểm duyệt | `src/sarag/jobs/admission.py` `verify_allowlist` | Chữ ký Ed25519 của owner |
| Nhập | `src/sarag/adapters/parsers/gold_json.py`, `sanitized_json.py` | Tài liệu đã che dữ liệu cá nhân |
| Chia chunk | `src/sarag/pipeline/chunkers.py` `FixedSizeChunker` | 1.200 ký tự, gối đầu 0 |
| Embedding | `src/sarag/pipeline/embedding.py` `LocalModelEmbedder` | BGE-M3, 1.024 chiều, tối đa 512 token |
| Lưu | `src/sarag/storage/postgres.py` `RagRepository` | PostgreSQL 17 + pgvector |
| Niêm phong | `rag.seal_index` trong migration 0008 | 92 nguồn, 453 chunk |

Chunk dài hơn 512 token bị cắt khi embedding, nhưng toàn văn chunk vẫn được đưa vào prompt.

## Trả lời một câu hỏi (online)

| # | Bước | Mã | Chi tiết |
|---|---|---|---|
| 1 | Xác định phạm vi | `product_scope.py` `resolve` | Chương trình đã chọn, tên trong câu hỏi, chương trình của lượt trước |
| 2 | Kiểm tiền đề | `product_scope.py` `check_premise` | Sai quốc gia, sai loại, sai kỳ thì dừng |
| 3 | Mã hóa câu hỏi | `LocalModelEmbedder.embed_query` | Cùng model với chunk |
| 4 | Tìm vector | `PgIndexSearch.search_dense` | Cosine, 50 gần nhất trong phạm vi |
| 5 | Cắt còn 10 | `Retriever.retrieve` | `rerank: none` |
| 6 | Dựng context | `assemble_context_batch` | Bỏ đoạn trùng nội dung; tối đa 8 đoạn, 3.000 từ |
| 7 | Kiểm quyền | `PgRag._authorize` | Đoạn và nguồn của lịch sử |
| 8 | Sinh | `GroundedGenerator.generate` | Một lần gọi, JSON nghiêm ngặt |
| 9 | Kiểm đầu ra | `prompt.py` `parse` | Nhãn phải nằm trong context |
| 10 | Kiểm quyền lần hai | `PgRag._still_allowed` | Nguồn bị thu hồi thì không trả lời |
| 11 | Trích dẫn | `PgRag._result`, `citation_support.py` | Đoạn trích tối đa 360 ký tự |

"Từ" ở bước 6 là token của `count_tokens` trong `src/sarag/domain/answer/context.py`, không phải token của model.

## Khi nào hệ thống từ chối?

| Lý do | Gọi model? |
|---|---|
| `ENTITY_NOT_FOUND`: tên không có trong nguồn nào | Không |
| `SCOPE_CONFLICT`: hỏi chương trình khác với chương trình đang chọn | Không |
| `PREMISE_CONFLICT`: tiền đề trái với danh mục | Không |
| `NO_EVIDENCE`: không tìm thấy đoạn nào, hoặc model báo thiếu bằng chứng | Có thể |
| `SOURCE_REVOKED`: nguồn vừa bị thu hồi | Có thể |

Không có ngưỡng điểm tương đồng. Nếu còn đoạn trong phạm vi, model quyết định có đủ bằng chứng hay không.

## HNSW có được dùng không?

Migration định nghĩa chỉ mục HNSW cho từng model (`rag.ensure_model_hnsw`). PostgreSQL tự quyết định dùng chỉ mục hay quét hết; với 453 vector, quét hết là hợp lý. Kế hoạch truy vấn trên bản triển khai chưa được ghi lại, nên **không nên khẳng định** hệ thống đang tìm bằng HNSW.

## Lịch sử hội thoại

Tối đa 6 tin nhắn gần nhất, mỗi tin 1.500 ký tự (`src/sarag/app/history_contract.py`). Câu trả lời cũ chỉ được dùng khi mọi nguồn của nó còn hợp lệ. Câu hỏi tiếp theo không được viết lại; phạm vi chương trình được kế thừa qua `inherited_programme`.
