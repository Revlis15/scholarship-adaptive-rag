# Chỉ mục bằng chứng sản phẩm cho luận văn

Dùng cho chương "Hệ thống ScholarLens", slide và demo. Kết quả thực nghiệm lấy từ gói nghiên cứu riêng `ScholarLens-Final-Research-Consolidation-20261224`, luôn kèm nhãn `PROVISIONAL_NOT_HUMAN_VALIDATED`.

Ký hiệu thư mục: **[D]** `ScholarLens-Product-Deploy-20261224`, **[C]** `ScholarLens-Product-Corpus-Refresh-20261224`, **[O]** `ScholarLens-Product-OpenAI-20261224` (bản `v1.0.0-beta.3`), **[R]** `ScholarLens-Refinement-Beta4` (bản cuối `v1.0.0-beta.4`).

## 1. Luận điểm và bằng chứng

| Có thể viết | Bằng chứng |
|---|---|
| Hệ thống đã chạy công khai trên cloud, web tách khỏi API riêng tư | [D] `evidence/prod_infra_final.jsonl`, `closure/checks/infra.jsonl` |
| Kho dữ liệu có 92 nguồn, 453 chunk, niêm phong và kiểm được bằng digest | [D] `closure/checks/index_*.jsonl` |
| Khám phá phục vụ 30 chương trình, 33 kỳ, 68 nguồn, không lộ nguồn chưa duyệt | [D] `closure/checks/explore.json` |
| Mỗi nguồn trong Chat phải nằm trong allowlist owner đã ký | [C] `index_package/allowlist-v2.signed.json`; `src/sarag/jobs/admission.py` |
| Câu hỏi có tiền đề sai bị từ chối trước khi gọi model | [D] `evidence/prod_gate_final.jsonl`, `evidence/r2_live_index.jsonl`; `src/sarag/app/product_scope.py` |
| Câu trả lời thật dẫn tới nguồn chính thức (hai bản: Gemini và OpenAI) | [O] `evidence/live.jsonl`, `evidence/live_job.jsonl`; [D] `evidence/smoke_new.jsonl`, `evidence/smoke_retry.jsonl`, `evidence/prod_answer_final.jsonl` |
| Sản phẩm dùng OpenAI `gpt-6-luna` làm mặc định, có trần chi tiêu cứng | [O] `evidence/live_job.jsonl`, `evidence/ledger_final.json`, `evidence/live_cap.jsonl`; `src/sarag/app/llm_budget.py` |
| Đổi nhà cung cấp model mà không đổi index, truy hồi hay dữ liệu người dùng | [O] `evidence/index_*.txt`, `evidence/db_before.json`, `evidence/db_after.json`, `evidence/stored_answers.jsonl` |
| Dữ liệu chỉ gửi tới OpenAI từ trang đã công bố điều đó | [O] `evidence/live.jsonl` (dòng G0); `web/tests/rag-history.e2e.test.mjs` |
| Đổi kho dữ liệu mà vẫn giữ được câu trả lời cũ | [D] `closure/checks/stored_answers.jsonl`; `src/sarag/app/history_indexes.py` |
| Thu hồi nguồn làm câu trả lời liên quan bị ẩn | [D] `evidence/cutover_rehearsal.jsonl` (**diễn tập trên máy**) |
| Dữ liệu người dùng không đổi khi triển khai và khi dọn | [D] `evidence/db_before.json`, `evidence/db_after.json`, `closure/checks/db_state.json` |
| Đổi giao diện mà không đổi API, dữ liệu và câu trả lời cũ | [R] `deploy/evidence/db_before.json`, `db_after.json`, `stored_answers_after.jsonl`, `service_api_after.json` |
| Số trích dẫn trong câu trả lời mở đúng nguồn, trên production | [R] `deploy/evidence/ui_question.txt`, `shots_production/390-answer-source.png` |
| Chuyển đổi và rollback web được diễn tập trước | [R] `metrics/web_cutover_rehearsal.jsonl` (**trên máy, model giả lập**) |
| Dọn dữ liệu có bản sao, dry-run và transaction | [D] `closure/export.jsonl`, `closure/dryrun.jsonl`, `closure/apply.jsonl` |

## 2. Số liệu vận hành

**Bản OpenAI:** 10 lượt, xem [PRODUCT_RELEASE_BETA3_OPENAI.md](PRODUCT_RELEASE_BETA3_OPENAI.md) mục 3.

**Bản Gemini `v1.0.0-beta.2`:** thời gian trả lời đo từ máy kiểm thử, tính trên 12 câu trả lời thành công của web mới với API đã khởi động: thấp nhất 2,0 giây, trung vị 3,1 giây, cao nhất 5,4 giây. Đây là mẫu nhỏ, **không** phải benchmark, và không so sánh được với độ trễ trong nghiên cứu (chỉ tính đến bước dựng prompt, chạy trên CPU).

**Bản beta.4:** 4 lượt OpenAI, 9.930 token vào, 633 token ra, khoảng 0,0016 USD. Câu đầu sau khi nghỉ mất 54 giây, các câu sau khoảng 2 đến 5 giây. Mẫu nhỏ, **không** phải benchmark.

## 3. Trước và sau khi tinh chỉnh giao diện

Bố cục được đo trên ứng dụng thật với cùng màn hình và cùng câu hỏi, ở `1039ef2`; nguồn: [R] `10_IMPLEMENTATION_SUMMARY.md`.

| Bố cục | beta.3 | beta.4 |
|---|---:|---:|
| Khung đọc câu trả lời, 1440 px | 698 px | 803 px |
| Khung đọc câu trả lời, 390 px | 456 px | 679 px |
| Vùng ô nhập, 390 px | 218 px | 113 px |
| Chương trình thấy ngay ở Khám phá, 1440 px | 5 | 10 |

| Mã web (`app`, `lib`), tính lại từ Git | beta.3 `7e4fdf5` | beta.4 `a634f10` |
|---|---:|---:|
| Dòng TS/JS | 7.316 | 6.761 |
| Dòng CSS / KB | 856 / 57,4 | 516 / 36,8 |
| `!important` | 7 | 1 |
| API route | 8 | 7 |

| Kiểm thử | beta.3 | beta.4 |
|---|---:|---:|
| Python / web unit / E2E | 865 / 293 / 70 | 867 / 309 / 70 |
| Kịch bản trình duyệt | chưa có bộ này | 138/138 (23 kịch bản × 6 cấu hình) |
| axe WCAG 2.1 A/AA | chưa đo | 105 màn hình, 0 lỗi |

Đây là số đo bố cục và mã. **Không** có khảo sát người dùng, nên không viết "dễ dùng hơn" như một kết quả đã đo.

## 4. Không được viết

- "Sản phẩm dùng Adaptive RAG", hoặc "dùng Qwen3-8B".
- "GPT-6 Luna của sản phẩm đã được đánh giá trong Stage A–G", hoặc "Luna tốt hơn Gemini": không có phép so sánh nào.
- "Sản phẩm đạt GAS …": GAS chỉ đo cấu hình nghiên cứu.
- "Adaptive tốt hơn cấu hình cố định": cả ba giả thuyết H1, H2, H3 đều chưa được xác lập.
- "Đã được chuyên gia hoặc người chấm kiểm định": human audit không được thực hiện.
- "Hệ thống không bao giờ trả lời sai": bộ kiểm tra có giới hạn, xem [PRODUCT_KNOWN_LIMITATIONS.md](PRODUCT_KNOWN_LIMITATIONS.md).
- "Đã có đủ mọi học bổng của HUST".

`PRODUCT_IMPLEMENTATION_NARRATIVE.md` trong gói nghiên cứu ghi sản phẩm có 79 nguồn và bản cập nhật chưa triển khai. Nội dung đó đúng lúc viết và được giữ nguyên. Khi viết luận văn, dùng số liệu trong thư mục này.

## 5. Hình và demo

Ảnh giao diện beta.4, trong **[R]**:

| Hình | Tệp |
|---|---|
| Trang đầu, máy tính / điện thoại | `screenshots/final/1440-01-landing.png`, `390-01-landing.png` |
| Câu trả lời có trích dẫn | `screenshots/final/1440-05-answer.png`, `390-05-answer.png` |
| Bảng nguồn | `screenshots/final/1440-06-source.png`, `390-06-source.png` |
| Khám phá, chi tiết | `screenshots/final/1440-20-explore.png`, `1440-25-detail.png` |
| So sánh trước và sau | `screenshots/COMPARE_*.png` |
| Chụp trên production, câu trả lời thật | `deploy/evidence/shots_production/390-answer.png`, `390-answer-source.png` |

`screenshots/final` chụp trên máy với câu trả lời beta.3 phát lại; tài khoản trong ảnh là tài khoản mẫu. Chú thích hình nên ghi điều này. Nguồn vẽ sơ đồ: [R] `tools/product_architecture.html`.


- Sơ đồ kiến trúc và bảng so với nghiên cứu: [PRODUCT_ARCHITECTURE_AS_BUILT.md](PRODUCT_ARCHITECTURE_AS_BUILT.md).
- Câu đã kiểm trên production, phù hợp để demo:

| Câu hỏi | Chọn trước | Kết quả mong đợi |
|---|---|---|
| Hạn nộp hồ sơ là ngày nào? | NCKU, `HUST-048` | 28/02/2027 hoặc khi đủ chỉ tiêu, có nguồn |
| Fulbright VSR ở Canada có học bổng không? | Không | Từ chối vì quốc gia trong câu hỏi không khớp chương trình (không gọi model) |
| Học bổng trao đổi với Harvard yêu cầu gì? | Không | Từ chối vì kho không có tài liệu về trường này |

**Trước buổi demo:**
- Tải lại trang, không dùng tab đã mở từ trước ngày 25/12/2026.
- Gửi một câu để đánh thức API; câu này có thể mất gần một phút.
- Nên đăng nhập: mọi khách dùng chung 30 câu mỗi ngày (đính chính 26/12/2026), tài khoản có 20 câu riêng.
- Xem sổ chi tiêu và số dư OpenAI.

 Kỳ đang mở có thể đã hết hạn vào ngày bảo vệ.
