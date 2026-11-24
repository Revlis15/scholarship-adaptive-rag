# ScholarLens · Multi-LLM provider design

24/11/2026 · GCP dev · Checkpoint code `f14c9615d99ed08d44161749faa51ca11be26ba4`.

## Luồng application

Next.js giữ `ChatProvider` và `/api/chat` hiện có. Web lấy `CHAT_PROVIDER=gemini` từ server. Request schema từ chối trường provider, model hoặc role do browser truyền, kể cả khi người dùng có session. Config provider lạ làm Chat trả trạng thái chưa cấu hình. Cấu hình R3 cũ chỉ dùng khi chọn `r3` hoặc chưa đặt `CHAT_PROVIDER`. `/api/ask` tiếp tục nhận `{query}`.

Hai adapter dùng chung input system/messages, output text/truncation/token total và `ProviderError`. Runtime ghi provider, model yêu cầu, model trả về khi có, HTTP status, request ID có dạng được phép, latency, input, output, reasoning, total và USD ước tính. Log bỏ response body, prompt, key, cookie và metadata lỗi upstream. Timestamp và execution ID lấy từ Cloud Logging. Usage thiếu được đánh dấu null để SEC-02 áp dụng charge bảo thủ. Lỗi 429 có mã rõ ràng và Retry-After. OpenAI không có đường đi từ HTTP Chat và không có fallback tự động.

## Gemini

- Adapter tiếp tục dùng SDK `@google/genai` với Developer API, một HTTP attempt, deadline, giới hạn output theo cấu hình và không bật tools hoặc grounding.
- Cloud Run yêu cầu `GEMINI_FREE_TIER_VERIFIED=1` và stable model. Route application cũng yêu cầu RPM, TPM và RPD từ project đã xác minh. Counters toàn cục PostgreSQL áp dụng theo provider và quota. Cửa sổ cố định nhận tối đa nửa quota công bố để hạn chế burst qua hai bucket liền nhau. Quota 1 sẽ đóng admission theo chính sách này. Các application deployments khác dùng cùng project có thể tiêu thụ quota ngoài counters ScholarLens.
- Token cap ngày và global slots vẫn qua SEC-02. Thứ tự sau khi publication hợp lệ là admit → lease → provider quota → reserve → authorize dispatch → gọi SDK → settle. Khi quota đóng, trả 429. `GEMINI_FREE_TIER_VERIFIED` là xác nhận vận hành dựa trên evidence project, không phải chứng thực billing từ SDK.
- Model ứng viên `gemini-3.1-flash-lite`. Chỉ điền `GEMINI_MODEL` khi đã xác minh model đó ở Free Tier của project thực sự sở hữu key. [Gemini model](https://aistudio.google.com/docs/models/gemini-3.1-flash-lite) · [Gemini quota](https://aistudio.google.com/docs/rate-limits)

## OpenAI

Private Cloud Run Job dùng cùng interface qua Responses API với `OPENAI_ENABLED=true`, model allowlist có bảng giá, và secret version được chỉ định. Application không gắn OpenAI model hoặc key. `gpt-6-luna` hỗ trợ Responses theo catalog. Availability trên project và project limit cần kiểm chứng riêng. Không có công cụ, retry, chuyển model hay service tier đắt hơn. `store: false` tắt lưu response phục vụ truy xuất qua API. Điều khoản retention của OpenAI vẫn áp dụng. [GPT-6 Luna](https://developers.openai.com/api/docs/models/gpt-6-luna) · [Responses API](https://developers.openai.com/api/reference/resources/responses/methods/create) · [Data controls](https://developers.openai.com/api/docs/guides/your-data)

Smoke giới hạn đầu vào xấp xỉ 1.000 token bằng byte budget bảo thủ và giới hạn output 512 token gồm reasoning. Tại giá standard USD 0,10/M input và 0,50/M output, hai lượt ở biên cấu hình ước tính USD 0,000712. Tính tiền từ input/output usage khi có. Ước tính dùng giá input chưa cache. Bảng giá trong code cần đối chiếu lại khi đổi model hoặc trước khi bật live. Giới hạn smoke tại project cần được owner xác minh bên ngoài code. [OpenAI pricing](https://developers.openai.com/api/docs/pricing)

## Smoke nội bộ và Python

`node scripts/gcp-llm-smoke.mjs mock` kiểm DB và S2S từ job có quyền. Mock dùng bảng tạm cùng cấu trúc schema Cloud SQL, giữ global slot trong lúc adapter mock đang chạy, kiểm request kế tiếp bị từ chối, settle success và charge timeout. Rollback toàn bộ bảng tạm. Đây là kiểm PostgreSQL và logic của SEC-02. Bài này chạy trong một session DB, còn bộ test local kiểm cạnh tranh qua các session riêng.

Hai mode live dùng prompt hư cấu cố định và chỉ chạy trong job `scholarlens-s2s-check` với `SARAG_PHASE6_LIVE_APPROVED` khớp mode. Cả hai chạy qua reserve/dispatch/settle. Campaign counter theo provider trong `rate_counters` giới hạn hai attempt trên DB chung, kể cả job chạy lại. Attempt bị mất kết nối sau khi đã claim vẫn giữ chỗ. Counter của mock dùng bảng tạm nên không trừ allowance thật. OpenAI chỉ ở private operator smoke. Trần chi phí dành cho app traffic sẽ cần kiểm chứng riêng trước khi mở đường application.

Python mở rộng composition bằng `configured_generation_provider` trả `LLMPort`, dùng lại `OpenAICompatibleLLM` với hai base URL cố định. OpenAI gửi `max_completion_tokens` và `store: false`. Factory phục vụ việc nối offline sau này. Health-only API, demo extractive, retrieval, embedding và corpus giữ theo composition đã có.
