# Validation V001: giao thức V3 · 24/12/2026

`SL26-RP1-STAGE-G-PROTOCOL-V3` · thay V2 · khóa trước khi mở Validation · PROVISIONAL_NOT_HUMAN_VALIDATED

Khi khóa bản này, Validation (30 câu) và Test (36 câu) đang đóng. Owner đã duyệt mở **Validation**, trần 0,90 USD. **Test chưa được duyệt.**

**Khác V2:** (a) Luna chấm ba lượt, lấy trung vị GAS, xem mục 4a; (b) chốt phương án A; (c) kiểm chính sách cuối với model thật trên Dev trước khi mở; (d) sinh theo hai cấu hình, vì C00 và G024 có system prompt khác nhau. Giả thuyết, ngưỡng, kiểm định và T1–T5 không đổi.

**Judge độc lập:** `gpt-6-luna` medium thay Sol từ F1 trở đi, theo yêu cầu của owner ngày 23/12, trước khi mở điểm F1 (`stage_f/judge_luna/LUNA_AMENDMENT.md`). Sonnet vẫn là judge chính. Không đổi judge nữa sau khi xem kết quả. Điểm Luna không ghép với điểm Sol của Stage C, D, E.

## 1. Thay đổi chính so với V1

V1 có mâu thuẫn: vừa cho loại Adaptive theo GAS ở Validation, vừa gộp Validation với Test để xác nhận. Nếu việc chạy tiếp phụ thuộc điểm Validation thì p gộp bị lệch do chọn lọc.

**Giải pháp: chỉ xem điểm một lần.**

1. Validation là **cổng kỹ thuật**. Không chấm và không tính GAS ở bước này.
2. Test chỉ được mở khi cổng kỹ thuật đạt và owner duyệt riêng.
3. Sinh xong cả hai tập mới chấm, **trong một đợt trộn chung 66 câu × các nhánh**. Mở nhãn nhánh một lần.
4. Không có quyết định trung gian dựa trên điểm, nên phân tích gộp không cần hiệu chỉnh nhiều lần xem. Chấm chung một đợt cũng tránh lệch giữa các đợt judge.

Bỏ cổng an toàn theo GAS. Đây là nghiên cứu offline, không có người dùng chịu ảnh hưởng.

**Owner chọn phương án A.** Không chấm, không tính GAS, không đọc chất lượng câu trả lời Validation trước khi Test sinh xong. Kết quả chất lượng không được dùng để quyết định có chạy Test hay không.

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

**Kết quả chính:** GAS Sonnet (chấm một lần), ghép cặp theo câu hỏi, trên 66 câu. **GAS Luna chính thức là trung vị ba lượt**, dùng làm kiểm tra độc lập ở mọi chỗ ghi "Luna" dưới đây.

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

## 4a. Luna chấm ba lượt

Lý do: ở F1, Luna chấm lại cùng đầu vào chỉ trùng 14/20 câu, lệch trung bình 0,168. Đây là thay đổi cách gộp, không phải thay judge. Mã: `scripts/luna3.py`.

1. Ba lượt độc lập cho mọi câu, kể cả 20 câu lặp. Mỗi lượt là một phiên cách ly mới, cùng đầu vào từng byte. Không lượt nào thấy kết quả lượt khác.
2. Tính GAS riêng cho từng lượt. **Điểm chính thức là trung vị của ba GAS.** Không gộp nhãn hay thành phần trước khi tính điểm.
3. Chỉ chấm lại theo chính sách lỗi kỹ thuật đã khóa: tối đa một lần cho đầu ra không hợp lệ. Không chấm lại vì bất đồng hay điểm thấp. Không có lượt thứ tư.
4. Thiếu một trong ba lượt sau khi đã thử lại: câu đó không có điểm Luna chính thức, được báo cáo và bị bỏ ở phía Luna. Phía Sonnet không bị ảnh hưởng.
5. Nhãn phân loại (từ chối, đủ ngữ cảnh, xử lý mâu thuẫn, độ dễ dùng tiếng Việt): báo cáo phân bố ba lượt và đa số 2/3; ba lượt khác nhau thì ghi `NO_MAJORITY`. Không ảnh hưởng tới GAS.
6. Báo cáo thêm: chỉ lượt đầu; trung bình ba lượt; độ phân tán trong câu; tỷ lệ ba lượt trùng nhau; bất đồng về từ chối; mức khớp Sonnet–Luna. **Các kết quả này không thay kết luận chính thức.**

Lưu cả ba bản gốc, biên nhận phiên, hash và điểm thành phần. Điểm trung vị ba lượt không so trực tiếp với điểm Luna một lượt ở F1.

**Khối lượng tối đa:** 66 × 3 nhánh + 20 lặp = 218 câu. Sonnet 218 lượt, Luna 654 lượt, tổng 872. Giảm nếu có câu trùng hoàn toàn. 20 câu lặp được rút bằng seed 20261226, sau khi sinh xong và trước khi chấm: 7 C00, 7 G024, 6 G024R, ngẫu nhiên đều theo câu hỏi.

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
| T1 | đủ 30 câu ở mọi nhánh; câu lặp giống từng token ≥ 9/10 ở **từng** cấu hình sinh |
| T2 | không lỗi định dạng; không trích dẫn nhãn không tồn tại |
| T3 | hash model, image, prompt, mã, ngưỡng đúng bản khóa |
| T4 | mỗi tuyến khớp quy tắc margin12 với ngưỡng đã khóa |
| T5 | prompt trong trần 4.096 token evidence và cửa sổ 8.192 |

**Rủi ro đã biết ở T1, ghi trước khi mở:** ngưỡng 9/10 lấy từ V2 và được giữ nguyên theo yêu cầu. Trên Dev, cùng model và cách chạy này đạt 9/10 (G024R), 8/10 (G024) và 6–9/10 ở các nhánh khác, do vLLM gộp lô động. Vì vậy T1 có thể không đạt dù không có lỗi. Nếu không đạt: ghi là không đạt, không chạy lại, không đổi ngưỡng, báo owner quyết định. T1 không chứa thông tin chất lượng.

T1–T5 được tính bằng `exec/check_g.py`, không đọc nhãn, đáp án hay QREL.

Lỗi hạ tầng: chạy tiếp từ checkpoint. Lỗi mã: dừng, sửa, ghi phiên bản mới; Validation khi đó không còn là dữ liệu chưa dùng và phải nêu rõ. Không sửa vì chất lượng câu trả lời.

**Tỷ lệ rerank:** báo cáo số thật trên từng tập. Ngưỡng học với trần 50 % trên Dev **không bảo đảm** dưới 50 % ở dữ liệu mới. Vượt 50 % không phải lỗi và không được chỉnh ngưỡng; chỉ báo cáo.

## 8. Độ chắc

Theo độ lệch trên Dev và coi các câu là độc lập, 66 câu chỉ phát hiện được chênh lệch khoảng 0,07 với công suất 80 %. Hiệu ứng G024 trên Dev là 0,043. H3 chỉ có khoảng 41 % cơ hội đạt nếu hai nhánh thật sự bằng nhau. Phụ thuộc nguồn làm các con số này còn lạc quan. "Chưa xác lập" là kết quả dễ gặp và phải được báo cáo như vậy.

## 9. Trình tự và ngân sách của Validation

| Bước | Nội dung | Dừng cứng |
|---|---|---:|
| A | Chính sách cuối trên Dev, model thật: 73 câu, chỉ Adaptive. Không sinh, không chấm. Phải trùng 73 tuyến, thứ tự và prompt | 14 phút |
| – | Khóa hồ sơ, rồi mở 30 câu Validation: chỉ mã câu và câu hỏi | – |
| B | Truy hồi, định tuyến, rerank, đóng gói. Ba chế độ trên cùng 30 câu, xoay thứ tự; bỏ 3 lượt khởi động | 25 phút |
| C | Sinh: C00 (30 câu), rồi G024 và G024R xen kẽ (≤ 60 câu); mỗi cấu hình lặp 10 câu đầu | phần còn lại của trần |

Trần tổng 0,90 USD theo giá niêm yết. Trước bước C, tính số đã dùng; nếu thời gian còn lại không đủ thì dừng và báo cáo.

**Độ trễ:** báo cáo riêng số đo thật (truy hồi đến đóng gói), số tính lại từ số đo, và thời gian sinh theo lô. Không gọi số nào là độ trễ end-to-end.

## 10. Giới hạn đã biết

- Human audit 30 câu kiểm Sonnet và Sol trên mẫu Stage E, **không kiểm Luna**. Không được coi là xác nhận trực tiếp cho Luna.
- Prompt judge có chữ "Dev split"; giữ nguyên để cùng thước đo.
- Bộ nạp Test, câu Test và bộ chạy chấm Stage G chỉ được tạo sau khi owner duyệt Test. Mã gộp và phân tích đã khóa cùng bản này.
