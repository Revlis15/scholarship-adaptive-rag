# Triển khai sản phẩm ScholarLens

Phần này mô tả sản phẩm, **không** phải kết quả nghiên cứu.

## Kiến trúc

ScholarLens Public Beta gồm hai dịch vụ Cloud Run. Web Next.js giữ giao diện, đăng nhập, hạn mức và cổng công bố dữ liệu. API FastAPI riêng tư giữ truy hồi, dựng context, gọi model và kiểm tra trích dẫn. Chỉ mục nằm trong PostgreSQL với pgvector.

- **Khám phá** hiển thị chương trình, kỳ và nguồn đã được phép công bố.
- **Hỏi đáp** chỉ dùng nguồn trong allowlist do owner ký. Nhãn trích dẫn chỉ được lấy từ bằng chứng của chính câu hỏi đó. Hệ thống kiểm tra quốc gia, bậc học và chương trình trong câu hỏi trước khi trả lời, để tránh tiền đề sai.
- Dữ liệu cá nhân được che trước khi lập chỉ mục.

## Khác với cấu hình nghiên cứu

| | Nghiên cứu, Stage G | ScholarLens Public Beta |
|---|---|---|
| Corpus | 105 tài liệu, 438 chunk, khóa 16/11/2026 | 79 nguồn, 378 chunk |
| Embedding | BGE-M3, chunk 1.200 ký tự | BGE-M3, chunk 1.200 ký tự |
| Rerank | không, luôn, hoặc có chọn lọc | không |
| Context | 5 đoạn | tối đa 8 đoạn |
| Generator | Qwen3-8B trên CPU | `gemini-3.5-flash-lite` |
| Prompt | C00 hoặc G024 | prompt sản phẩm riêng |
| Đánh giá | GAS, hai judge | kiểm thử chức năng, tiền đề sai, UAT |

Hai hệ thống dùng chung embedding và cách chunk. Vì generator, prompt, context và corpus khác nhau, điểm GAS của nghiên cứu không phải là điểm chất lượng của sản phẩm. Adaptive không được triển khai trong Public Beta.

## Cập nhật dữ liệu sau nghiên cứu

Ngày 24/12/2026, một bản cập nhật nguồn được chuẩn bị ở dạng **release candidate, chưa được duyệt và chưa triển khai**. Nó thêm 10 nguồn, nâng chỉ mục dự kiến lên 89 nguồn và 444 chunk. Tập cập nhật này được công bố hoặc kiểm tra sau mốc 16/11/2026 và không tham gia bất kỳ thí nghiệm nào.
