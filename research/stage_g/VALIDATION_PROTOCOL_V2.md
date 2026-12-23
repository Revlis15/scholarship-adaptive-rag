# Validation V001: giao thức V2 · 23/12/2026

`SL26-RP1-STAGE-G-PROTOCOL-V2` · thay `VALIDATION_PROTOCOL_V1.md` · PROVISIONAL_NOT_HUMAN_VALIDATED

Validation (30 câu) và Test (36 câu) **đang đóng**. Chưa đọc câu hỏi, nhãn hay kết quả nào của hai tập.

**Judge độc lập:** `gpt-6-luna` medium thay Sol từ F1 trở đi, theo yêu cầu của owner ngày 23/12, trước khi mở điểm F1 (`stage_f/judge_luna/LUNA_AMENDMENT.md`). Sonnet vẫn là judge chính. Không đổi judge nữa sau khi xem kết quả. Điểm Luna không ghép với điểm Sol của Stage C, D, E.

## 1. Thay đổi chính so với V1

V1 có mâu thuẫn: vừa cho loại Adaptive theo GAS ở Validation, vừa gộp Validation với Test để xác nhận. Nếu việc chạy tiếp phụ thuộc điểm Validation thì p gộp bị lệch do chọn lọc.

**Giải pháp: chỉ xem điểm một lần.**

1. Validation là **cổng kỹ thuật**. Không chấm và không tính GAS ở bước này.
2. Test chỉ được mở khi cổng kỹ thuật đạt và owner duyệt riêng.
3. Sinh xong cả hai tập mới chấm, **trong một đợt trộn chung 66 câu × các nhánh**. Mở nhãn nhánh một lần.
4. Không có quyết định trung gian dựa trên điểm, nên phân tích gộp không cần hiệu chỉnh nhiều lần xem. Chấm chung một đợt cũng tránh lệch giữa các đợt judge.

Bỏ cổng an toàn theo GAS. Đây là nghiên cứu offline, không có người dùng chịu ảnh hưởng.

**Nếu owner muốn xem điểm Validation trước khi mở Test,** dùng phương án B, phải chọn trước khi mở: phân tích xác nhận **chỉ dùng 36 câu Test**; kết quả gộp chỉ mô tả; nếu Adaptive bị loại ở Validation thì báo cáo âm và không có phân tích gộp cho Adaptive.

## 2. Nhánh và tái sử dụng

C00, G024, G024R, và Adaptive nếu qua cổng F1. Nếu không có Adaptive thì còn ba nhánh, H1 và H3 không được kiểm định, H2 là giả thuyết chính duy nhất.

**Sau F1:** Adaptive đủ điều kiện, nên có bốn nhánh và đủ H1, H2, H3. Ngưỡng khóa ở `stage_f/FINAL_ADAPTIVE_POLICY.json`: `margin12` < 0,0089153.

Adaptive dùng lại kết quả của G024 hoặc G024R khi trùng toàn bộ: hash prompt, model và trọng số, image, tham số sinh, tokenizer. Câu chấm chỉ dùng lại khi trùng câu hỏi, đoạn trích, câu trả lời, trong cùng đợt. Không sinh hay chấm bản sao.

## 3. Giả thuyết

| | Nội dung | Loại |
|---|---|---|
| H1 | Adaptive có GAS cao hơn G024 | chính |
| H2 | G024 có GAS cao hơn C00 | chính |
| H3 | Adaptive không kém G024R quá 0,05 GAS và rerank ít hơn | phụ |

**Lịch sử G007.** Bản gốc trong matrix V2 (12/2026): "Adaptive RAG matches best fixed RAG at lower cost", quy tắc "Non-inferior quality with lower cost", với Best Fixed lấy từ kết quả truy hồi tốt nhất của B4/B5, khi đó chưa biết là cấu hình nào. Sau đó Stage E chọn G024, không dùng reranker. Mọi Adaptive thêm rerank đều tốn hơn G024, nên vế chi phí không thể đúng. Ngày 23/12, trước khi có output F1, giả thuyết được thay bằng H1; ý "rẻ hơn" chuyển sang H3, so với luôn rerank. Không tuyên bố Adaptive rẻ hơn G024.

## 4. Thống kê

**Kết quả chính:** GAS Sonnet, ghép cặp theo câu hỏi, trên 66 câu. Luna là judge độc lập.

**Khoảng tin cậy:** bootstrap ghép cặp 10.000 lần, seed 1103, percentile (thứ tự 249 và 9.749).

**Kiểm định đổi dấu (sign-flip)**

- Với mỗi câu, dᵢ = GAS nhánh A − GAS nhánh B. Bỏ các câu dᵢ = 0; còn m câu.
- Thống kê T = |Σ dᵢ|.
- m ≤ 20: liệt kê đủ 2ᵐ cách đổi dấu; p = tỷ lệ cách cho |Σ ±dᵢ| ≥ T. Hai phía.
- m > 20: 10.000 lần ngẫu nhiên, seed 1103; p = (1 + số lần ≥ T) / 10.001.
- m = 0: p = 1. Với m < 6 thì p không thể ≤ 0,05.

**Giả định:** (a) dưới giả thuyết không, phân phối của dᵢ đối xứng quanh 0, tức là đổi nhãn hai nhánh trong cùng câu không làm đổi phân phối; (b) các câu độc lập. Giả định (b) **không đúng hẳn** ở đây, xem mục 5.

**Đa so sánh:** Holm trên p của H1 và H2, mức 5 % hai phía. Không có Adaptive thì chỉ còn H2, không cần hiệu chỉnh.

**Được nói "tốt hơn"** khi đủ cả ba: p hiệu chỉnh ≤ 0,05; cận dưới CI95 Sonnet > 0; cận trên CI95 Luna ≥ 0. Nếu dấu của Luna ngược với Sonnet thì phải nêu ngay cạnh kết luận.

**Báo cáo riêng** Validation và Test: ước lượng và CI, không kiểm định riêng.

## 5. Phụ thuộc theo nguồn

Câu hỏi chung tài liệu nguồn không độc lập. Trên Dev, nối các câu có chung tài liệu đúng, trực tiếp hoặc qua chuỗi, thì **73 câu chỉ còn 15 cụm**; cụm lớn nhất có 17 câu. Số thông tin độc lập ít hơn số câu.

Phân tích độ nhạy, định trước:

1. **Theo cụm:** cùng cách nối trên 66 câu; bootstrap lấy lại cả cụm và đổi dấu theo tổng cụm.
2. **Nguồn dùng chung đã biết:** bỏ các câu POSTECH (Validation/Test) và DiscoverNUS (Test/Dev); chạy lại.

Kết quả chính đạt mà CI theo cụm chứa 0 thì phải viết: "chưa vững khi tính phụ thuộc nguồn". Với ít cụm, khoảng bootstrap theo cụm không ổn định và có thể **hẹp giả tạo**. Trên Dev nó chỉ rộng bằng khoảng 0,5–0,6 khoảng theo câu. Vì vậy nó chỉ được dùng để hạ mức kết luận, không dùng để nâng.

## 6. Non-inferiority (H3)

- Biên độ 0,05 GAS, một phía 5 %, khóa trước.
- Cận dưới = phân vị 5 % của bootstrap ghép cặp trên (thứ tự 499) cho Adaptive − G024R.
- Tuyên bố khi: cận dưới Sonnet > −0,05; chênh lệch Luna > −0,05; tỷ lệ rerank của Adaptive < 100 %.
- Không tăng biên độ sau khi xem kết quả. CI chứa 0 không có nghĩa là tương đương hay không kém.
- **Biên độ này chưa được xác nhận là mức giảm có ý nghĩa với người dùng.** Căn cứ duy nhất là lớn hơn nhiễu khi chấm lại của Sonnet ở Stage E (0,035). Ở F1, nhiễu từng câu là 0,050 với Sonnet và 0,168 với Luna, nên căn cứ này yếu hơn dự kiến.

## 7. Cổng kỹ thuật ở Validation (không dùng GAS)

| Cổng | Điều kiện |
|---|---|
| T1 | đủ 30 câu ở mọi nhánh; câu lặp giống từng token ≥ 9/10 |
| T2 | không lỗi định dạng; không trích dẫn nhãn không tồn tại |
| T3 | hash model, image, prompt, mã, ngưỡng đúng bản khóa |
| T4 | mỗi tuyến khớp quy tắc margin12 với ngưỡng đã khóa |
| T5 | prompt trong trần 4.096 token evidence và cửa sổ 8.192 |

Lỗi hạ tầng: chạy tiếp từ checkpoint. Lỗi mã: dừng, sửa, ghi phiên bản mới; Validation khi đó không còn là dữ liệu chưa dùng và phải nêu rõ. Không sửa vì chất lượng câu trả lời.

**Tỷ lệ rerank:** báo cáo số thật trên từng tập. Ngưỡng học với trần 50 % trên Dev **không bảo đảm** dưới 50 % ở dữ liệu mới. Vượt 50 % không phải lỗi và không được chỉnh ngưỡng; chỉ báo cáo.

## 8. Độ chắc

Theo độ lệch trên Dev và coi các câu là độc lập, 66 câu chỉ phát hiện được chênh lệch khoảng 0,07 với công suất 80 %. Hiệu ứng G024 trên Dev là 0,043. H3 chỉ có khoảng 41 % cơ hội đạt nếu hai nhánh thật sự bằng nhau. Phụ thuộc nguồn làm các con số này còn lạc quan. "Chưa xác lập" là kết quả dễ gặp và phải được báo cáo như vậy.

## 9. Chưa làm

Danh sách câu, cấu hình và bộ nạp dữ liệu của hai tập chỉ được tạo sau khi owner mở. Mã phân tích `scripts/analyze_g.py` đã test bằng dữ liệu giả. Prompt judge có chữ "Dev split"; giữ nguyên để cùng thước đo và nêu trong giới hạn.
