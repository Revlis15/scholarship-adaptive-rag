# Stage E: giao thức khóa trước khi sinh · 23/12/2026

`SL26-RP1-STAGE-E-PROTOCOL-V1` · PROVISIONAL_NOT_HUMAN_VALIDATED

**Phê duyệt:** owner duyệt phương án A, trần mới 2,30 USD gồm VM, disk, staging, ancillary. Không dùng phần dư Stage D.

## Điều kiện

Chung: G010B Qwen3-8B BF16, greedy, seed 20261209, cửa sổ 8.192, output 512, thinking tắt, vLLM CPU `b14c3a46…`, 73 câu Dev, 5 đoạn đầu, trần evidence 4.096 trừ G021.

| ID | Khác C00 | Câu sinh mới | Lặp |
|---|---|---:|---:|
| G021 | trần evidence 1.500, giữ tiền tố theo hạng | 46 | 10 |
| G023 | citation tùy chọn | 73 | 10 |
| G024 | từ chối hẹp, **thăm dò, gợi ý từ lỗi trên Dev** | 73 | 10 |
| G001 | dense E5 (E000) | 73 | 10 |
| G002 | BM25 (E001L) | 73 | 10 |
| G003 | hybrid RRF (E002R) | 73 | 10 |
| G005 | dense Qwen3 (E004Q) | 73 | 10 |
| **Tổng** | | **484** | **70** |

- 27 câu G021 có prompt giống hệt C00 dùng lại bản ghi C00 và bản chấm C00 của Stage E, nên chênh lệch đúng bằng 0.
- C00 không sinh lại: fingerprint còn hợp lệ (`REUSE_E.json`).
- Chỉ chạy lại khi lỗi kỹ thuật, không theo chất lượng câu trả lời.

## Chấm

- 587 mục mỗi judge: 484 mới + 73 C00 + 30 lặp. C00 nhận mã mới và được trộn ngẫu nhiên với mục khác trong gói chính, seed 20261224.
- 30 mục lặp đã bốc trước khi có đầu ra: 9 C00, 3 mỗi điều kiện mới.
- Sonnet `claude-sonnet-5-5` medium là chính, niêm phong trước. Sau đó Sol `gpt-6.2-sol` medium. Prompt V2.1, schema V2 không đổi. Không mở điểm trước khi đủ hai seal.
- Đối chứng chính: C00 chấm lại ở Stage E. Báo độ lệch so với bản Stage C, không ghi đè bản cũ. Ngưỡng nêu bật: trung bình |ΔGAS| > 0,05.

## Quality gate (như Stage D)

- Q1: đủ 73 câu; hash prompt và số token khớp.
- Q2: đủ điểm ở hai judge cho điều kiện và C00, hai seal hợp lệ.
- Q3: không lỗi sinh; không citation trỏ nhãn không tồn tại.
- Q4: judge nhận đủ nội dung; không đổi model hay cấu hình.

Gate giống nhau cho mọi điều kiện, gồm G023. Tỷ lệ câu không có citation của G023 được báo riêng.

## Quy tắc chọn Best Fixed (`scripts/select_e.py`)

1. Đủ điều kiện khi đạt mọi gate, cận dưới CI95 của GAS − C00 theo Sonnet > 0, và CI95 theo Sol không hoàn toàn dưới 0.
2. Không ai đủ: giữ C00. Điều kiện đạt thống kê nhưng hỏng gate: dừng, owner quyết định.
3. Điều kiện có GAS trung bình Sonnet cao nhất được chọn nếu CI95 của nó trừ từng ứng viên đủ điều kiện khác đều trên 0.
4. Nếu không, nhóm hòa gồm nó và các ứng viên nó chưa vượt. Phân xử lần lượt:
   - số lượt lặp sinh giống hệt token trên 10, cao hơn thắng;
   - token evidence trung bình trên 73 câu, thấp hơn thắng;
   - thứ tự đơn giản cố định: G002, G021, G024, G023, G001, G005, G003. Căn cứ: số model neural và chỉ mục khi truy vấn, rồi mức thay đổi so với C00. Thứ tự này không có hòa.

Lưu ý: 10 lượt lặp là thước đo thô, và lặp của G021 lấy từ tập 46 câu.

Thống kê: bootstrap ghép cặp 10.000 mẫu, seed 1103, percentile, chỉ số 249 và 9749. Bảy phép so sánh **không hiệu chỉnh** đa so sánh; kết quả để phát triển cấu hình, không phải xác nhận. CI chứa 0 không có nghĩa tương đương. Chỉ chọn cấu hình đã chạy; không tự ghép.

## Báo cáo bắt buộc riêng cho G024 (và mọi điều kiện)

Từ chối nhầm, từ chối đúng, trả lời sai ở câu cần từ chối, độ đúng một phần, citation hỗ trợ, claim không có căn cứ. Giảm từ chối không được coi là cải thiện nếu câu trả lời thiếu căn cứ tăng.

## Kết luận không cần sinh

G021 mức 3.000/6.000: prompt giống hệt C00 ở 73/73. G028 mức 256/400/800: C00 greedy, 73/73 dừng do EOS, dài nhất 213 token. Chỉ đúng cho C00 với generator, prompt và runtime này.

## Trần chi phí

VM tối đa 10.500 s, tự xóa. Chặn trên 1,97 + 0,30 dự phòng = 2,27 USD. Ước tính khoảng 1,5 USD.
