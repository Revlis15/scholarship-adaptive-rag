# Đề cương luận văn

Tên tạm: *Xây dựng và đánh giá hệ thống RAG hỏi đáp học bổng và trao đổi quốc tế cho sinh viên HUST*

| Chương | Nội dung chính | Bằng chứng | Hình, bảng |
|---|---|---|---|
| **1. Mở đầu** | Vấn đề tìm học bổng từ nhiều nguồn; mục tiêu; câu hỏi nghiên cứu; phạm vi; đóng góp | `RESEARCH_CONTRIBUTIONS.md` | – |
| **2. Cơ sở lý thuyết** | RAG; embedding và truy hồi; rerank; RAG thích ứng; đánh giá bằng LLM. **Cần tác giả tổng quan tài liệu tham khảo** | chưa có trong gói này | – |
| **3. Dữ liệu** | Thu thập, làm sạch, che dữ liệu cá nhân; bộ câu hỏi; chia tập; phụ thuộc nguồn | `DATASET_AND_CORPUS_PROFILE.md` | Hình 1 |
| **4. Phương pháp** | Thiết kế theo Stage; cấu hình; GAS; judge; thống kê; giao thức khóa trước | `RESEARCH_METHODOLOGY_FINAL.md`, `PROTOCOL_DEVIATION_REGISTER.md` | Hình 2, 3, 9 |
| **5. Kết quả** | 5.1 truy hồi · 5.2 generator · 5.3 context · 5.4 cấu hình cố định · 5.5 định tuyến trên Dev · 5.6 kết quả giữ kín · 5.7 thời gian và chi phí | `EXPERIMENT_MATRIX_FINAL.md`, `STATISTICAL_ANALYSIS_SUMMARY.md` | Hình 4–8, 10–14, 16 |
| **6. Thảo luận** | Vì sao lợi thế Dev không lặp lại; ý nghĩa của H1; độ tin cậy judge; giới hạn | `RESEARCH_LIMITATIONS.md` | Hình 10, 12, 15 |
| **7. Hệ thống ScholarLens** | Kiến trúc, an toàn, triển khai, cập nhật dữ liệu | `PRODUCT_IMPLEMENTATION_NARRATIVE.md` | sơ đồ kiến trúc sản phẩm |
| **8. Kết luận** | Trả lời câu hỏi nghiên cứu; hướng tiếp theo | `RESEARCH_EXECUTIVE_SUMMARY.md` | – |
| **Phụ lục** | Bảng đầy đủ, sổ sai lệch, hướng dẫn tái lập, chi phí | `EXPERIMENT_RESULTS_MASTER.csv`, `REPRODUCIBILITY_GUIDE.md` | – |

## Câu hỏi nghiên cứu đề xuất

- **RQ1.** Thành phần truy hồi nào ảnh hưởng nhiều nhất đến chất lượng trên corpus này? → Chương 5.1, 5.4
- **RQ2.** Generator, context và chính sách prompt ảnh hưởng thế nào đến câu trả lời có căn cứ? → 5.2–5.4
- **RQ3.** Rerank có chọn lọc có hơn cấu hình cố định, hoặc giữ được chất lượng của luôn rerank không? → 5.5–5.6

Các câu hỏi này được diễn đạt lại để viết luận văn. Giả thuyết đã khóa là H1, H2 và H3, không thay đổi.

## Tách hai loại dữ liệu

Chương 3–6 chỉ dùng dữ liệu khóa ở mốc 16/11/2026. Chương 7 có thể nêu dữ liệu sản phẩm cập nhật sau đó, kèm ngày. Không đưa dữ liệu Chương 7 vào bảng kết quả Chương 5.
