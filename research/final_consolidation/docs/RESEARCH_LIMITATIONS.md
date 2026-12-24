# Giới hạn của nghiên cứu

`PROVISIONAL_NOT_HUMAN_VALIDATED`

| Nhóm | Giới hạn | Hệ quả khi diễn giải |
|---|---|---|
| **Cỡ mẫu** | 66 câu giữ kín; chỉ phát hiện được chênh lệch khoảng 0,07 GAS. H1 dựa trên 9 câu khác điểm | Không kết luận được với chênh lệch nhỏ; p có thể đổi khi một hai câu đổi điểm |
| **Nguồn dùng chung** | 48 cụm nguồn ở tập giữ kín, 15 cụm trên Dev. POSTECH và DiscoverNUS nằm ở nhiều tập | CI theo câu có thể quá hẹp; H1 không vững khi tính theo cụm |
| **Chọn trên Dev** | Nhiều so sánh trên cùng 73 câu, phần lớn không hiệu chỉnh | Kết quả Dev có thể lạc quan; G024 là ví dụ cụ thể |
| **Judge là LLM** | Không có human audit. Sonnet và Luna cho cùng GAS ở 124/168 câu; ba lượt Luna trùng nhau ở 136/168 câu | Hai judge có thể cùng thiên lệch. Đồng thuận không chứng minh đúng |
| **Đổi judge** | Sol (C–E) được thay bằng Luna (F1–G) | Không so điểm tuyệt đối giữa hai giai đoạn |
| **Tái lập khi sinh** | G024 và G024R lặp giống 8/10 câu ở Validation, dưới ngưỡng 9/10 | Có thêm nhiễu mà CI không phản ánh. Nguyên nhân chưa được xác minh |
| **Tái lập embedding** | Qwen3-Embedding chưa khớp giữa hai phần cứng | Không dùng để kết luận hơn hay bằng BGE-M3 |
| **Giao thức** | Có sai lệch và sửa đổi, xem sổ sai lệch | Không mô tả nghiên cứu là tuân thủ hoàn toàn giao thức ban đầu |
| **Biên H3** | 0,05 chọn theo nhiễu của judge, không theo tác động với người dùng | Ngay cả khi đạt cũng cần xác nhận ý nghĩa thực tế |
| **Độ trễ** | Đo từ câu hỏi đến prompt, tuần tự, trên CPU 8 vCPU | Không suy ra độ trễ end-to-end hoặc trên GPU |
| **Phạm vi** | Một corpus, một ngôn ngữ chính, một generator ở Stage G | Không khái quát sang trường, miền hoặc model khác |
| **Dữ liệu cũ dần** | Corpus dừng ở 16/11/2026 | Không phản ánh học bổng công bố sau đó |

## Human audit

`NOT_CONDUCTED — OWNER DECISION`. Phiếu chấm được giữ làm tài liệu lưu trữ. Không có điểm người chấm nào tồn tại, và không dùng AI để thay thế. Trạng thái xác nhận của con người là `NOT_ESTABLISHED`.
