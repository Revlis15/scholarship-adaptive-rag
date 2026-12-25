# Bản phát hành `v1.0.0-beta.3`: OpenAI là nhà cung cấp mặc định

24/12/2026 · **`PRODUCT_OPENAI_DEFAULT_DEPLOYED_AND_VERIFIED`** · tag đã push ngày 25/12/2026

> **25/12/2026:** web đã chuyển sang `v1.0.0-beta.4`; API và cách dùng model vẫn là bản mô tả ở đây. Phần dưới giữ nguyên như lúc phát hành.

Bổ sung cho [PRODUCT_FINAL_RELEASE_REPORT.md](PRODUCT_FINAL_RELEASE_REPORT.md) (bản `v1.0.0-beta.2`). Kho dữ liệu, index, truy hồi, embedding, chính sách trả lời và dữ liệu người dùng **không đổi**; phần đó của báo cáo cũ vẫn đúng.

## 1. Bản đang chạy

| Mục | Giá trị |
|---|---|
| URL | https://scholarlens-web-799956999127.asia-southeast1.run.app |
| Model mặc định, khách và người đăng nhập | OpenAI `gpt-6-luna`, effort `none`, Standard, Responses API, tối đa 1.024 token đầu ra, `store=false` |
| Dự phòng | `gemini-3.5-flash-lite`, Free Tier |
| API | `scholarlens-api-oai-a139fa6`, private, `api@sha256:650c20d15f37af38eaea4c5f7ff3f52f51ee7c9093375382af4cfca5d50d2eb4` |
| Web | `scholarlens-web-oai-a139fa6`, công khai, `web@sha256:b60e556f5b3479dbb09506665ecb82843726f1fed6029940d33f914b621a4c7f` |
| Chuyển traffic | API 14:55:28Z, web 14:55:37Z |
| Mã | commit `a139fa6`; các commit sau chỉ sửa tài liệu |
| Database | thêm một bảng `replay.llm_spend` (migration `0009`) |
| Backup trước khi đổi | Cloud SQL `1798122300835` |

Cách chọn nhà cung cấp, trần chi tiêu và xử lý sự cố: [PRODUCT_LLM_PROVIDER_AND_COST_RUNBOOK.md](PRODUCT_LLM_PROVIDER_AND_COST_RUNBOOK.md).

## 2. Kiểm tra

| Kiểm tra | Kết quả |
|---|---|
| Python | 865 đạt |
| Web unit / e2e | 293/293 và 70/70, không bỏ qua test nào |
| Diễn tập trên máy bằng image thật, model giả lập | 39/39: API cũ trên database đã có bảng mới, chuyển đổi, rollback riêng API, rollback cả hai |
| Tình huống thật | 10/10; 8 câu được model trả lời, 2 câu bị từ chối trước khi gọi model |
| Đối chiếu nguồn | Con số và nhận định chính có trong nguồn; không có trích dẫn ngoài phạm vi |
| Trần chi tiêu trên hạ tầng thật | Chặn trước khi gọi, không phát sinh dòng chi phí |
| Hội thoại cũ | 6/6 giống hệt trên API cũ và mới |
| Index | 92/453 và 79/378, digest khớp |
| Khám phá | 30/33/68 |
| Tài khoản, hội thoại, chương trình đã lưu | Giống hệt trước khi triển khai |

Dự phòng Gemini chỉ được kiểm bằng mô phỏng, theo yêu cầu không gọi Gemini thật. Một câu gọi thật đi qua web công khai; các câu còn lại gọi thẳng API riêng tư bằng mã của web, vì hạn mức khách trong ngày đã hết.

## 3. Số đo, 10 lượt gọi

| | Giá trị |
|---|---|
| Token | 18.713 đầu vào, 1.063 đầu ra, 0 reasoning |
| Chi phí OpenAI theo sổ | 0,00249 USD; trung bình 0,00025 USD mỗi câu |
| Thời gian gọi model | trung vị 1,3 giây; 0,8 đến 3,8 giây |
| Thời gian cả câu, API đã khởi động | trung vị 1,8 giây; 1,3 đến 6,2 giây |
| Chi phí GCP một lần | ước tính 0,03–0,05 USD, chưa đối chiếu hóa đơn |

Mẫu nhỏ, **không** phải benchmark.

## 4. Quan hệ với các bản trước và với nghiên cứu

- Đến hết `v1.0.0-beta.2`, sản phẩm dùng Gemini. Smoke và UAT của các bản đó là trên Gemini.
- `gpt-6-luna` là model sinh câu trả lời của sản phẩm từ bản này. Cấu hình sản phẩm này **không** được đánh giá trong Stage A–G.
- Nghiên cứu giữ model đã đóng băng và nhãn `PROVISIONAL_NOT_HUMAN_VALIDATED`.
