# Stage F1: G024 + rerank và Adaptive · giao thức chờ duyệt · 23/12/2026

`SL26-RP1-STAGE-F1-PROTOCOL-V1` · PROVISIONAL_NOT_HUMAN_VALIDATED · chưa sinh, chưa chấm, chưa có tài nguyên cloud

## Điều owner cần biết trước

G024 **không dùng reranker**, nên nó đã là cấu hình rẻ nhất. Adaptive (G024, chỉ rerank câu khó) luôn **tốn hơn** G024. Giả thuyết G007 trong matrix, "Adaptive bằng Best Fixed với chi phí thấp hơn", vì vậy không áp dụng được. Thay bằng:

- **H1 (chính):** Adaptive có GAS cao hơn G024.
- **H2 (phụ):** Adaptive không kém G024R (luôn rerank) quá biên độ đã duyệt, trong khi rerank ít hơn.

## Ma trận tối thiểu

| Nhánh | Nội dung | Sinh mới | Vai trò |
|---|---|---:|---|
| G024 | dense top-5, prompt G024 | 0, chấm lại 73 | Best Fixed, đối chứng cùng đợt |
| **G024R** | cùng prompt G024, 5 đoạn đầu sau R30 | **73 + 10 lặp** | Nhánh mạnh; ablation "luôn rerank" |
| Adaptive | `margin12` < ngưỡng thì dùng G024R, ngược lại G024 | 0 | Ghép từ hai nhánh trên, cùng đợt chấm |
| Ngẫu nhiên cùng tỷ lệ; oracle | – | 0 | Ablation tính offline |

Hoãn: A001 (vẫn trong roadmap), A003, A004, A005. Loại khỏi ứng viên: A002. F0 và `margin15` giữ nguyên là kết quả thăm dò.

## Các mục khóa

| Mục | Giá trị |
|---|---|
| Tín hiệu | `margin12` = cosine hạng 1 − hạng 2, là tín hiệu chính đã khóa ở F0. Không đổi sang `margin15` |
| Ngân sách rerank | ≤ 50 % số câu |
| Học ngưỡng | 5 fold seed 1103; tối đa GAS Sonnet trên 4 fold train; hòa thì rerank ít hơn. Fold bị giữ lại không tham gia chọn |
| Ngưỡng cuối | học lại trên cả 73 câu Dev, khóa trước Validation |
| Generator, decoding | như Stage E: G010B, greedy, cửa sổ 8.192, đầu ra 512 |
| Chấm | 146 câu chính + 20 lặp = 166 câu mỗi judge, trộn chung, mã mới. Sonnet là chính, Sol độc lập. Prompt, schema, GAS không đổi |
| Thống kê | bootstrap ghép cặp 10.000, seed 1103, có điều kiện trên tuyến đã học |

## Quyết định sau F1 (mã `analyze_fg.py`, khóa trước output)

1. Học trên 73 câu mà không rerank câu nào → **không có Adaptive**. Báo cáo kết quả âm; Validation chỉ còn C00 và G024.
2. CI95 so với G024 nằm hẳn dưới 0 ở một judge, hoặc chênh lệch âm ở cả hai → **loại Adaptive**.
3. Cận dưới Sonnet > 0 và Sol không phản bác → ứng viên **có hỗ trợ trên Dev**.
4. Còn lại → ứng viên **chưa xác lập lợi ích**. Vẫn được đưa vào Validation để kiểm tra, không được gọi là tốt hơn.

G024R là đối chứng. Nó không thay G024 làm Best Fixed dù điểm cao hơn; nếu cao hơn thì ghi là giả thuyết.

## Cổng kỹ thuật

Q1 đủ 73 câu và 10 câu lặp · Q2 đủ điểm hai judge · Q3 không lỗi định dạng hay trích dẫn sai nhãn · Q4 judge đọc đủ dữ liệu · **Q5 parity của pipeline thật trên Dev:** 5 đoạn dense, tuyến và 5 đoạn R30 trùng bằng chứng đã khóa, cosine lệch ≤ 1e-4. Lệch thì dừng ngay, không nới dung sai.

## Trạng thái

| Hạng mục | Bằng chứng |
|---|---|
| Pipeline end-to-end: embed → dense → định tuyến → rerank có điều kiện → đóng gói → prompt | `adaptive/pipeline.py`; lỗi kỹ thuật thì dừng, không tự rơi sang nhánh khác |
| Parity trên Dev, dùng vector và điểm rerank đã khóa | 73/73 prompt C00, C01, G024 và 73/73 tuyến F0 tái lập; cosine lệch tối đa 1,5e-7 |
| Context G024R | 73 prompt mới, trung bình 1.693 token evidence, prompt dài nhất 2.620 |
| Mã chạy VM | test bằng engine giả: parity 83/83, dừng khi lệch, tiếp tục sau khi mất VM |
| Mã chấm, phân tích | test bằng câu trả lời giả và điểm ngẫu nhiên |
| **Chưa kiểm được** | BGE-M3 và reranker với trọng số thật trong image vLLM (torch 2.14.0; B-R2 dùng 2.15.0). Q5 kiểm việc này |

Đo độ trễ trong F1: Adaptive cả 73 câu và luôn rerank 10 câu, tuần tự, bỏ 3 lượt khởi động. Chỉ gồm truy hồi, định tuyến, rerank và đóng gói. Thời gian sinh được đo theo lô, nên chưa có độ trễ end-to-end từng câu.
