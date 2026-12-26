# 01. Tổng quan dự án

ScholarLens là đồ án tốt nghiệp năm 2026 tại Đại học Bách khoa Hà Nội (HUST). Tên đề tài: *A Question Answering System on Scholarships and International Exchange Programmes for Students at Hanoi University of Science and Technology*.

## Bài toán

Thông báo học bổng và trao đổi quốc tế nằm rải rác trong trang web và file PDF của trường và đối tác. Điều kiện, quyền lợi, hạn nộp và hồ sơ ở nhiều chỗ khác nhau; thông báo năm cũ trông giống năm mới. Một trợ lý AI đa dụng có thể trả lời trôi chảy mà không cho biết hạn nộp lấy từ đâu.

ScholarLens tìm trong một tập nguồn đã được duyệt, dẫn tới đoạn văn làm căn cứ, và nói rõ khi nguồn không đủ để trả lời.

## Hai phần tách biệt

| | Sản phẩm | Nghiên cứu |
|---|---|---|
| Mục đích | Ứng dụng web công khai cho sinh viên | So sánh có kiểm soát các cấu hình RAG |
| Mã | `web/`, `src/sarag/`, `deploy/` | `research/`, một phần `src/sarag/pipeline/` |
| Dữ liệu | 92 nguồn, 453 chunk (24/12/2026) | 105 tài liệu, 438 chunk; 139 câu hỏi (mốc 16/11/2026) |
| Chia chunk | 1.200 ký tự, không gối đầu | Cấu hình gốc giống sản phẩm; có thử các cách khác |
| Truy hồi | Dense BGE-M3, lấy 10 | Dense, BM25, hybrid, rerank, Adaptive |
| Context | Tối đa 8 đoạn, 3.000 từ | Tối đa 5 đoạn, 4.096 token |
| Model sinh | OpenAI `gpt-6-luna`, dự phòng `gemini-3.5-flash-lite` | Qwen3-8B và các model so sánh khác |
| Prompt | `baseline-grounded-v1` | `grounded-v2` và biến thể |
| Trạng thái | `v1.0.0-beta.4`, đã nghiệm thu chức năng | Hoàn thành, `PROVISIONAL_NOT_HUMAN_VALIDATED` |

**Điểm nghiên cứu không mô tả chất lượng sản phẩm.** Sản phẩm không dùng Adaptive RAG, reranker, BM25 hay Qwen3-8B. Chất lượng câu trả lời của sản phẩm chưa được đo bằng bộ câu hỏi có đáp án.

## Chức năng

Mã trường hợp sử dụng theo quyển đồ án:

| Mã | Chức năng | Nơi bắt đầu đọc mã |
|---|---|---|
| UC01 | Đăng nhập bằng Google (không bắt buộc) | `web/lib/auth.ts` |
| UC02 | Khám phá chương trình | `web/app/r3/Learner.tsx`, `Explore` |
| UC03 | Xem chi tiết chương trình | `web/app/r3/Learner.tsx`, `Detail` |
| UC04 | Hỏi đáp | `web/app/api/chat/route.ts` |
| UC05 | Kiểm tra nguồn được trích dẫn | `web/app/r3/Dialogs.tsx`, `Drawer` |
| UC06 | Lưu chương trình | `web/app/api/saved/route.ts` |
| UC07 | Quản lý hội thoại | `web/app/api/threads/route.ts` |
| UC08 | Xóa tài khoản và dữ liệu | `web/app/api/account/route.ts` |

## Kết quả nghiên cứu, nói ngắn gọn

Ba giả thuyết được kiểm định một lần trên 66 câu giữ kín. **Không giả thuyết nào được xác lập.**

| Giả thuyết | Chênh lệch GAS (Sonnet, CI 95%) | Kết luận |
|---|---|---|
| H1: Adaptive tốt hơn cấu hình cố định G024 | +0,068 [+0,011; +0,134], p Holm 0,086 | Chưa xác lập |
| H2: G024 tốt hơn C00 | −0,004 [−0,044; +0,043], p Holm 0,908 | Chưa xác lập |
| H3: Adaptive kém G024R không quá 0,05 | −0,003, cận dưới một phía −0,071 | Chưa xác lập |

Không có ý nghĩa thống kê không đồng nghĩa với "tương đương". Chi tiết ở [hướng dẫn đánh giá](11_EVALUATION_GUIDE.md).

## Đọc tiếp

[Kiến trúc](02_SYSTEM_ARCHITECTURE.md) · [lộ trình học](04_LEARNING_ROADMAP.md) · [cài đặt](14_INSTALLATION_AND_SETUP.md) · [giới hạn đã biết](18_KNOWN_LIMITATIONS.md) · [thuật ngữ](19_GLOSSARY.md)
