# SL26-RP1-STAGE-D-CONTEXT-PROTOCOL-V1 · 23/12/2026

Khóa trước khi có output C01/C11. Hash ở `SHA256SUMS_STAGE_D_FREEZE.txt`. Nguồn: 02_STAGE_B_SYNTHESIS §5, STAGE_D_E_APPROVAL, 07_STAGE_C_EXECUTION_AMENDMENT_AND_FREEZE, brief của owner ngày 23/12.

## Câu hỏi nghiên cứu
Với G010B cố định, context C01 hoặc C11 có cho câu trả lời có căn cứ tốt hơn C00 trên 73 câu Dev không?

## Ba cấu hình
| | Chunk | Xếp hạng | Nguồn ranking |
|---|---|---|---|
| C00 | E004M, 1.200 ký tự | dense | B-R1 `7512a14d…` |
| C01 | E004M, 1.200 ký tự | dense rồi rerank 30 | B-R2 `f53bd350…` |
| C11 | TOK512, overlap 64 | dense rồi rerank 30 | B-R6 `374b695e…` |

Chung cho cả ba: preprocessing P00, prompt grounded-v2, top-5, nhãn E1–E5 theo hạng. P02 vẫn là ứng viên riêng, không vào khối này.

**Đóng gói:** lấy tiền tố dài nhất của top-5 theo thứ hạng mà evidence đã render không quá 4.096 token Qwen3. Dừng trước passage đầu tiên vượt trần. Không cắt giữa passage, không bỏ qua để lấy passage sau, không đệm, không khử trùng lặp, không đổi thứ tự.

**Đã đo:** trần không loại passage nào ở cả ba cấu hình.

| | Evidence TB | Lớn nhất | Phần trần còn trống TB | Prompt lớn nhất | Passage |
|---|---:|---:|---:|---:|---:|
| C00 | 1.569,15 | 2.206 | 2.526,85 | 2.523 | 5 |
| C01 | 1.693,42 | 2.284 | 2.402,58 | 2.600 | 5 |
| C11 | 2.517,49 | 3.192 | 1.578,51 | 3.513 | 5 |

Prompt lớn nhất cộng 512 token output là 4.025, vừa cửa sổ 8.192.

**Hệ quả phải công bố:** cùng trần không có nghĩa cùng độ dài. C11 nhận evidence dài hơn C00 khoảng 60%. Chênh lệch C11−C00 gộp cả chunking, rerank và độ dài, không tách được. TOK512 còn có overlap nên hai passage có thể trùng một phần.

## Sinh
Như Stage C G010B: Qwen3-8B BF16 `b968826d…`, vLLM CPU 0.34.0 `b14c3a46…`, temperature 0, top_p 1, seed 20261209, 512 token, thinking tắt. Mỗi cấu hình một engine mới, 73 main theo thứ tự đã khóa rồi 10 câu đầu lặp lại. Mới: 146 main + 20 lặp = 166. C00 dùng lại, xem STAGE_D_C00_REUSE_VERIFICATION.md. Không sinh lại vì chất lượng. Lỗi hạ tầng: tiếp tục đúng phần thiếu, một lần cho mỗi cấu hình, trong trần 1,50 USD.

## Chấm
Prompt V2.1 `44b77007…`, schema V2 `94952a7f…`, scorer GAS V1, J000 V1 giữ nguyên. Sonnet `claude-sonnet-5-5` medium là judge chính, theo packet 25 mục. Sol `gpt-6.2-sol` medium là judge độc lập, mỗi mục một phiên, chỉ chạy sau khi có seal Sonnet.

**Không hiệu chuẩn lại:** prompt, schema, rubric, model, effort, CLI, loại bài chấm và số nhãn tối đa đều không đổi. Bộ hiệu chuẩn không có passage dài như TOK512; ghi là hạn chế.

**Khối lượng mỗi judge:** 146 main + 30 lặp = 176. Mẫu lặp `judge/REPEAT_SAMPLE_D_V1.json`, seed 20261223, mỗi cấu hình 10 mục (5 DIRECT, 2 MULTI_SOURCE, 2 ABSTENTION, 1 SOURCE_CONFLICT). 10 mục C00 là câu trả lời Stage C được chấm lại để đo độ trôi giữa hai đợt chấm. Mục lặp không vào điểm chính.

**Judgment C00:** dùng lại 73 judgment chính của mỗi judge từ seal Stage C. Hạn chế: C00 được chấm hôm 22/12 trong packet trộn với các generator khác. Nếu trung bình |ΔGAS| của 10 mục C00 lặp vượt 0,05 ở một judge thì phải nêu nổi bật; không dùng để sửa điểm.

**Lỗi:** theo 07 §1. J000 INVALID nhận GAS 0 và không gửi judge. JUDGE_FAILURE chấm lại một lần. Rationale trên 60 từ chỉ ghi nhận, như hai seal Stage C.

## Phân tích
GAS theo từng judge, không gộp. Ghép theo câu, 73 cặp, bootstrap 10.000 lần, seed 1103, CI95 percentile. Đối chiếu khai báo: C01−C00, C11−C00, C11−C01. Không hiệu chỉnh đa so sánh. Metric thành phần, J000, độ lặp, đồng thuận, token và thời gian chỉ mô tả. CI chứa 0 là "chưa xác lập", không phải tương đương.

## Quy tắc chọn context (ĐỀ XUẤT, cần owner duyệt trước khi mở điểm)
Protocol cũ không có quy tắc riêng cho Stage D. Đề xuất dùng lại quy tắc của Stage C:

1. Điều kiện: đủ 73 điểm mỗi cấu hình ở cả hai judge, hai seal hợp lệ.
2. C01 hoặc C11 đủ điều kiện thay C00 khi CI95 của chênh GAS theo Sonnet nằm hoàn toàn trên 0, và CI95 theo Sol không nằm hoàn toàn dưới 0.
3. Không ứng viên nào đủ: giữ C00.
4. Đúng một ứng viên đủ: chọn ứng viên đó.
5. Cả hai đủ: chọn C11 chỉ khi CI95 của C11−C01 theo Sonnet nằm hoàn toàn trên 0; nếu không thì chọn C01, vì dùng cùng index với C00 và ít token hơn.
6. Không dùng metric phụ, chi phí hay trung bình cao hơn để đổi kết quả.

## Trần chi phí
Tối đa 1,50 USD tất cả. VM tự xóa sau 6.000 giây; cận trên 1,126 + 0,30 dự phòng = 1,43 USD.

PROVISIONAL_NOT_HUMAN_VALIDATED. Validation và Test vẫn đóng.
