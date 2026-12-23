# Stage F: mức sẵn sàng · 23/12/2026

**Cập nhật cuối ngày 23/12:** A001 hoãn, vẫn trong roadmap. A002 đã phát lại, kết quả âm, loại khỏi ứng viên. Hướng chính là F1 (`F1_PROTOCOL.md`). Bảng dưới là trạng thái trước cập nhật này.

Chưa có thí nghiệm Adaptive nào chạy trên dữ liệu thật. Router là prototype nghiên cứu (`scripts/router.py`), không thuộc Public Beta.

| ID | Câu hỏi | Dữ liệu cần | Tình trạng | Việc còn thiếu |
|---|---|---|---|---|
| F0 | Rerank có chọn lọc C00 ↔ C01 | Điểm Stage C/D/E | **Đã chạy** 23/12: chưa xác lập lợi ích (`F0_REPORT.md`) | `margin15` là giả thuyết, cần dữ liệu khác để kiểm tra |
| A001 | E5 trước, leo lên BGE-M3 khi margin thấp | G001 và C00 cùng đợt Stage E: **đã có** | G001 kém C00 rõ ở cả hai judge. Mã dùng chung với F0; tín hiệu `margin12` từ E000 | Khóa giao thức, owner duyệt |
| A002 | Dense hay BM25/hybrid theo dấu hiệu từ khóa | G002, G003 và C00: **đã có** | Tín hiệu `neg_identifier_share`, `overlap5` đã có test | Như trên. `overlap5` cần chạy cả hai chỉ mục trước, phải tính vào chi phí |
| A003 | Độ sâu ứng viên theo độ phẳng điểm | Ranking R30/R50 đã có | Phần truy hồi replay được; chất lượng câu trả lời cần context mới | Sinh và chấm mới, cần ngân sách |
| A004 | Cổng đủ evidence để từ chối | Nhãn chỉ dùng khi huấn luyện fold | Thiếu tín hiệu; `context_sufficiency` của judge không dùng được khi chạy thật | Thiết kế tín hiệu, rồi duyệt |
| A005 | Truy hồi lần hai có giới hạn | Mô-đun phát hiện phần thiếu | Chưa có | Thiết kế, sinh và chấm mới |
| G007 | Adaptive so với Best Fixed | Chính sách thắng + Best Fixed | Chưa bắt đầu | Biên độ non-inferiority chốt trước; đo độ trễ thật |

**Ablation đi kèm F0:** luôn C00, luôn C01, ngẫu nhiên cùng tỷ lệ, không giới hạn ngân sách, ba tín hiệu phụ. Không cần sinh thêm.

**Độ trễ reranker:** `scripts/rerank_latency.py` đo tuần tự từng câu, bỏ lượt khởi động, 3 lượt, đảo thứ tự. Đã test bằng hàm giả. Cần một VM ngắn và ngân sách riêng, vì số hiện có (R30 khoảng 19,8 s/câu) đến từ job khác host.
