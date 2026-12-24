# Sổ sai lệch và sửa đổi giao thức, Stage A–G

Sổ này tổng hợp từ các tài liệu gốc. Tài liệu gốc không bị sửa.

## Sai lệch

| ID | Stage | Nội dung | Thời điểm so với kết quả | Ảnh hưởng |
|---|---|---|---|---|
| **D1** | G | Cổng lặp T1 ở Validation: yêu cầu ≥ 9/10 mỗi cấu hình. C00 đạt 10/10; **G024/G024R đạt 8/10: FAIL**. Owner chấp nhận và cho mở Test | Sau khi thấy kết quả kỹ thuật, **trước** khi chấm và mở nhãn | Thêm nhiễu khi sinh. T1 giữ nguyên FAIL |

Ở Test, cùng phép đo cho 9/10 và 9/10. Kết quả này không làm D1 thành đạt.

## Sửa đổi trong quá trình nghiên cứu

| ID | Stage | Nội dung | Thời điểm so với kết quả | Cách diễn giải |
|---|---|---|---|---|
| A1 | A | Evaluator V1.1: quy tắc truncation đổi từ "bằng 0" sang "bằng tham chiếu" | **Sau** khi thấy kết quả B2; kết quả FLAG gốc được giữ | Coi là sửa hậu nghiệm |
| A2 | A | E004Q không đạt khớp giữa hai phần cứng | Phát hiện khi tái lập | Ghi "tái lập chưa xác minh" |
| B1 | B | B-R6 (2×2) ra đời từ sửa đổi giao thức sau B-R5 | Sau B-R5, trước mọi kết quả B-R6 | Kết quả C11 chỉ là thăm dò |
| C1 | C | Chuyển từ GPU sang CPU vì không có quota L4 | Trước khi sinh chính thức | C và D chạy W8A16; E không khớp runtime tham chiếu |
| C2 | C | Chấp nhận 5 mục có phần lý do dài quá 60 từ (61–63 từ), hợp lệ theo schema | Sau khi thu thập điểm, trước phân tích | Điểm không bị sửa |
| F1 | F | Giả thuyết G007 được thay bằng H1, H2, H3 | Trước khi có output F1 | Xem `RESEARCH_HYPOTHESES_FINAL.md` |
| F2 | F | Judge độc lập đổi từ Sol sang Luna | Trước khi mở điểm F1 | Không so điểm Luna với Sol |
| G1 | G | Luna chấm ba lượt, lấy trung vị | Trước khi mở Validation | Kết luận không đổi khi dùng lượt đầu hoặc trung bình |

## Ghi nhận không ảnh hưởng kết quả

| ID | Nội dung |
|---|---|
| N1 | `STAGE_F_READINESS.md` bị thêm một đoạn sau khi khóa; đã khôi phục đúng hash |
| N2 | Lỗi mã phân tích khi đổi tên judge; sửa trước khi mở Validation |
| N4 | Dự toán 108 lượt sinh ở Test, thực tế 107 vì có một prompt trùng |
| N5 | Trình tải kết quả bị dừng vì thiếu RAM; tải lại, mọi file khớp |
| N6 | Quy tắc nhận diện câu POSTECH và DiscoverNUS chốt sau khi viết mã phân tích, trước khi có điểm |
| N7 | Ba lượt Luna chạy song song, mỗi câu vẫn ở phiên cách ly riêng |

N3 trong sổ gốc chính là F2 ở trên.

## Quyết định khi đóng nghiên cứu

| ID | Nội dung |
|---|---|
| X1 | Human audit 30 câu trong kế hoạch **không được thực hiện**, theo quyết định của owner ngày 24/12/2026. Xem `CLOSURE_AMENDMENT_HUMAN_AUDIT.md` |
