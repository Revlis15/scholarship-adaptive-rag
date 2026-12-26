# 19. Thuật ngữ

| Thuật ngữ | Nghĩa trong dự án |
|---|---|
| ABSTAIN | Hệ thống từ chối trả lời vì thiếu bằng chứng hoặc ngoài phạm vi |
| Adaptive | Pipeline chỉ rerank khi `margin12` dưới ngưỡng |
| Admission | Quyết định cho một tài liệu vào index |
| Allowlist | Danh sách tài liệu được owner ký |
| Assertion | JWT ngắn hạn web ký để gọi API |
| Best Fixed | Cấu hình cố định được chọn trên Dev: G024 |
| BFF | Backend for frontend: các route server trong `web/app/api` |
| BGE-M3 | Model embedding đa ngôn ngữ, 1.024 chiều |
| BM25 | Xếp hạng theo từ khóa |
| C00 | Cấu hình gốc: dense, 5 đoạn |
| Chunk | Đoạn văn bản được lập chỉ mục; quyển đồ án gọi là *passage* |
| Dense retrieval | Tìm theo độ gần của vector |
| Dev, Validation, Test | Tập chọn cấu hình (73), và hai tập giữ kín (30, 36) |
| Dispatch | Lúc giữ chỗ hạn mức được chuyển thành một lần gọi model |
| ELT | Job dựng index |
| G024 | C00 với quy tắc từ chối hẹp hơn trong prompt |
| G024R | G024 với rerank cho mọi câu |
| GAS | Grounded Answer Score, 0–1 |
| Golden dataset | Bộ câu hỏi có đáp án |
| Holm | Hiệu chỉnh p khi kiểm nhiều giả thuyết |
| HNSW | Chỉ mục tìm vector gần đúng |
| Human audit | Người chấm độc lập; không thực hiện |
| Lease | Khóa bảo đảm mỗi người có một câu đang chạy |
| margin12 | Hiệu cosine giữa kết quả 1 và 2 |
| nDCG, MRR, Recall | Chỉ số chất lượng truy hồi |
| Provenance | Danh sách nguồn mà một câu trả lời phụ thuộc |
| QREL | Phán quyết tài liệu nào liên quan đến câu hỏi nào |
| R3 | Tên phiên bản giao diện và dữ liệu Khám phá hiện tại |
| Reranker | Cross-encoder xếp lại ứng viên |
| Reservation | Phần token giữ trước khi gọi model |
| RRF | Trộn các danh sách theo hạng |
| Sandbox | Chế độ chạy với tài liệu tổng hợp |
| SARAG | Tên cũ của dự án, còn trong tên package và biến |
| Seal | Niêm phong index; sau đó nội dung không sửa được |
| Sonnet, Luna, Sol | Các model ngôn ngữ dùng làm judge |
| Stage A–G | Bảy giai đoạn nghiên cứu |
| T1 | Kiểm tra lặp lại không đạt trên Validation |
