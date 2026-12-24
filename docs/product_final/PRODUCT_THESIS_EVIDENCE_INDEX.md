# Chỉ mục bằng chứng sản phẩm cho luận văn

Dùng cho chương "Hệ thống ScholarLens", slide và demo. Kết quả thực nghiệm lấy từ gói nghiên cứu riêng `ScholarLens-Final-Research-Consolidation-20261224`, luôn kèm nhãn `PROVISIONAL_NOT_HUMAN_VALIDATED`.

Ký hiệu thư mục: **[D]** `ScholarLens-Product-Deploy-20261224`, **[C]** `ScholarLens-Product-Corpus-Refresh-20261224`, **[O]** `ScholarLens-Product-OpenAI-20261224` (bản `v1.0.0-beta.3`).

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
| Dọn dữ liệu có bản sao, dry-run và transaction | [D] `closure/export.jsonl`, `closure/dryrun.jsonl`, `closure/apply.jsonl` |

## 2. Số liệu vận hành

**Bản OpenAI:** 10 lượt, xem [PRODUCT_RELEASE_BETA3_OPENAI.md](PRODUCT_RELEASE_BETA3_OPENAI.md) mục 3.

**Bản Gemini `v1.0.0-beta.2`:** thời gian trả lời đo từ máy kiểm thử, tính trên 12 câu trả lời thành công của web mới với API đã khởi động: thấp nhất 2,0 giây, trung vị 3,1 giây, cao nhất 5,4 giây. Đây là mẫu nhỏ, **không** phải benchmark, và không so sánh được với độ trễ trong nghiên cứu (chỉ tính đến bước dựng prompt, chạy trên CPU).

## 3. Không được viết

- "Sản phẩm dùng Adaptive RAG", hoặc "dùng Qwen3-8B".
- "GPT-6 Luna của sản phẩm đã được đánh giá trong Stage A–G", hoặc "Luna tốt hơn Gemini": không có phép so sánh nào.
- "Sản phẩm đạt GAS …": GAS chỉ đo cấu hình nghiên cứu.
- "Adaptive tốt hơn cấu hình cố định": cả ba giả thuyết H1, H2, H3 đều chưa được xác lập.
- "Đã được chuyên gia hoặc người chấm kiểm định": human audit không được thực hiện.
- "Hệ thống không bao giờ trả lời sai": bộ kiểm tra có giới hạn, xem [PRODUCT_KNOWN_LIMITATIONS.md](PRODUCT_KNOWN_LIMITATIONS.md).
- "Đã có đủ mọi học bổng của HUST".

`PRODUCT_IMPLEMENTATION_NARRATIVE.md` trong gói nghiên cứu ghi sản phẩm có 79 nguồn và bản cập nhật chưa triển khai. Nội dung đó đúng lúc viết và được giữ nguyên. Khi viết luận văn, dùng số liệu trong thư mục này.

## 4. Hình và demo

- Sơ đồ kiến trúc và bảng so với nghiên cứu: [PRODUCT_ARCHITECTURE_AS_BUILT.md](PRODUCT_ARCHITECTURE_AS_BUILT.md).
- Câu đã kiểm trên production, phù hợp để demo:

| Câu hỏi | Chọn trước | Kết quả mong đợi |
|---|---|---|
| Hạn nộp hồ sơ là ngày nào? | NCKU, `HUST-048` | 28/02/2027 hoặc khi đủ chỉ tiêu, có nguồn |
| Fulbright VSR ở Canada có học bổng không? | Không | Từ chối vì quốc gia trong câu hỏi không khớp chương trình (không gọi model) |
| Học bổng trao đổi với Harvard yêu cầu gì? | Không | Từ chối vì kho không có tài liệu về trường này |

**Trước buổi demo:**
- Tải lại trang, không dùng tab đã mở từ trước ngày 25/12/2026.
- Gửi một câu để đánh thức API.
- Nên đăng nhập: khách dùng chung 30 câu mỗi ngày, tài khoản có 20 câu riêng.
- Xem sổ chi tiêu và số dư OpenAI.

 Kỳ đang mở có thể đã hết hạn vào ngày bảo vệ.
