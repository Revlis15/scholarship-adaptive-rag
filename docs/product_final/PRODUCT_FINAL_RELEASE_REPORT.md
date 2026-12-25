# ScholarLens: báo cáo phát hành cuối

## Bản cuối cùng: `v1.0.0-beta.4` (25/12/2026)

Owner xác nhận UAT production đạt và chọn đây là phiên bản cuối phục vụ đồ án. Không có beta.5. Sản phẩm **đóng băng**.

| Mục | Giá trị |
|---|---|
| Tag | `v1.0.0-beta.4` → `a634f10cebb0bfdf6f4b5455061a980fea49bc50` (đã push lên GitHub ngày 25/12/2026) |
| Web | `scholarlens-web-b4-a634f10`, 100 % traffic từ 05:16Z |
| Image web | `web@sha256:4495011728ba721dfd806f9fe53b2093dea687578d2bbf1348866b3f15534daa` |
| API | `scholarlens-api-oai-a139fa6`, không đổi từ beta.3 |
| Backup trước khi đổi | Cloud SQL `1798138704551` |
| Thay đổi | Giao diện V3, đơn giản hóa mã web (B01–B13), 92 tên nguồn đã duyệt |
| Không đổi | API, database, kho 92 nguồn/453 chunk, Khám phá 30/33/68, model, trần chi tiêu, hạn mức |
| Để lại, không làm | B14–B17 (DEFER) |

| Kiểm tra | Kết quả |
|---|---|
| Python / web unit / E2E | 867 / 309 / 70 đạt |
| Trình duyệt (Chromium, Firefox, WebKit) | 138/138 |
| axe WCAG 2.1 A/AA | 105 màn hình, 0 lỗi |
| Diễn tập chuyển đổi và rollback, model giả lập | 64/64 |
| LLM thật | 4 lượt OpenAI, khoảng 0,0016 USD, 0 lượt Gemini |
| Câu trả lời cũ, dữ liệu người dùng | 6/6 hiển thị như trước; số lượng và digest không đổi |
| UAT production | **Owner xác nhận đạt.** Log đến 06:25Z không có request nào ngoài các phép kiểm tra tự động, nên hệ thống không có dấu vết của lần thử này |

Hồ sơ triển khai đầy đủ: `ScholarLens-Refinement-Beta4/22_BETA4_DEPLOYMENT_RECORD.md`. So sánh trước/sau: [PRODUCT_THESIS_EVIDENCE_INDEX.md](PRODUCT_THESIS_EVIDENCE_INDEX.md) mục 3. Giới hạn: [PRODUCT_KNOWN_LIMITATIONS.md](PRODUCT_KNOWN_LIMITATIONS.md).

---

# Hồ sơ lịch sử: `v1.0.0-beta.2`

24/12/2026 · **`PRODUCT_RELEASE_CLOSED_AND_FROZEN`** · tag `v1.0.0-beta.2` (đã push ngày 25/12/2026)

> **Bổ sung cùng ngày:** sau đó là `v1.0.0-beta.3`, dùng OpenAI làm mặc định; xem [PRODUCT_RELEASE_BETA3_OPENAI.md](PRODUCT_RELEASE_BETA3_OPENAI.md). Phần dưới là hồ sơ của `v1.0.0-beta.2` và được giữ nguyên. Revision, smoke, chi phí và đích rollback ở mục 1, 3, 5 và 6 thuộc về bản đó.

Sản phẩm đang phục vụ kho dữ liệu mới, và giai đoạn triển khai kỹ thuật đã đóng. Tài liệu này là hồ sơ gốc về bản phát hành; các tài liệu còn lại nằm cùng thư mục.

## 1. Bản đang chạy

| Mục | Giá trị |
|---|---|
| URL | https://scholarlens-web-799956999127.asia-southeast1.run.app |
| Môi trường | GCP `scholarlens-dev`, `asia-southeast1`; Public Beta |
| API | `scholarlens-api-r2-2145e46`, 100 % traffic, private |
| Image API | `api@sha256:d8c7b35787ff463f9fe3f8a82b63d2af3fe6ea6398e2e63af127af4a60eaeb76` (commit `2145e46`) |
| Web | `scholarlens-web-r2f-161537a`, 100 % traffic, công khai |
| Image web | `web@sha256:145f4a671c0791a02ef6943a9572b27ea2d72fc5b4e56c5191cf56b20a165edc` (commit `161537a`) |
| Chuyển traffic | 24/12/2026: API 13:06:57Z, web 13:08:49Z |

Image nằm trong `asia-southeast1-docker.pkg.dev/scholarlens-dev/scholarlens/`. Hai image có commit khác nhau vì thay đổi `2145e46` chỉ thuộc API. Các commit sau `2145e46` chỉ sửa tài liệu.

## 2. Dữ liệu

| Mục | Giá trị |
|---|---|
| Khám phá | 30 chương trình, 33 kỳ, 68 nguồn; snapshot `HUST-R3-META-2.2.1` |
| Index Chat | `sl-product-hust-rolling92-bgem3-v1`: 92 nguồn, 453 chunk, SEALED |
| Identity | `6279fd4829f9471eb7ce05ef0e38a4053c3f41b4473edf023213b31fb6173eea` |
| `binding_sha256` | `86ef13138c0f11e4f02c619ada77af9a1d6c49125c188507ecd631d167dab993` |
| `member_digest` | `4ecde7ce65ce7d22064b2c0ec4c5c6a474196d80bd3dec2659efb0924471f9db` |
| `content_digest` | `5eddc3552ebca6d2d1f6191ca20dc8d480ae37676066e8e64d08c3aa6a6a0936` |
| Source manifest (sha256) | `7805cfb32cd95d531cd7dea2e67d1709b78bd03cfe2a7ee573a8d24aee195a94` |
| Allowlist: payload / bản đã ký | `452245100eafff0ffd310c6ef3105e1ebf191d774f26f58280e766fa0e2143de` / `ddc4781efc8758835f2cb89782cc348b928b4b939c8798cf0033bce72bcb840b` |
| Cấu hình pipeline (hash) | `c71be4c96a3fbb6d05f40626d08aabddc50bd1438786da8bb99ce4f6d3ae7c8c` |
| Index lịch sử | `sl-product-hust-strict79-bgem3-v1`: 79 nguồn, 378 chunk, SEALED; identity `5f81f7edccf68cf6896dc6ec9257a1b7756738d4967b506ab9e5a04803863378` |

**Tách database** trên cùng instance `sl-dev-pg`:
- `scholarlens`: tài khoản, hội thoại, chương trình đã lưu, hạn mức và index lịch sử.
- `scholarlens_r2`: chỉ index đang phục vụ. Vai trò của web không kết nối được tới đây.

## 3. Bằng chứng QA

| Kiểm tra | Kết quả |
|---|---|
| Test Python, trên commit `2145e46` | 826 đạt, 0 lỗi |
| Test web | 293 unit và 68 e2e đạt |
| Index trên production: đủ nguồn, không thừa | 92/92 nguồn, 453 chunk, digest khớp |
| Bộ chức năng, trên index production | 20/20 |
| Bộ tiền đề sai, trên index production | 47/47 về kỹ thuật; về ngữ nghĩa 29 đạt, 18 **chưa kiểm** |
| Smoke với Gemini thật | 11/11 câu đạt; hai câu lỗi `PROVIDER_ERROR` ở lần đầu và đạt khi thử lại |
| Câu hỏi cuối trên production | Đạt, trích đúng nguồn |
| Khám phá ở 1440 và 390 px | 30/33/68; không lộ nguồn chưa công bố, nguồn HOLD, tên hay e-mail đã che |
| Bảo vệ truy cập | API ẩn danh 403; dữ liệu cá nhân không có phiên 401; origin lạ 403 |
| Đăng nhập Google | Owner xác nhận UAT đạt |

**Index lịch sử.** Cả 6 câu trả lời cũ trong 4 hội thoại hiển thị đúng trên API mới và trên API rollback. Việc xác minh dựa vào identity lưu cùng câu trả lời. Các tình huống dưới đây được diễn tập trên máy bằng đúng image production, với tài khoản giả:
- nguồn bị thu hồi ở index cũ hoặc index mới đều bị ẩn;
- câu trả lời mới lưu và mở lại được;
- không xem được hội thoại của người khác;
- chuyển đổi và rollback.

## 4. Dọn lần dựng index thất bại

Lần dựng đầu tiên trong database `scholarlens` dừng ở `PARTIAL`: 13 tài liệu mới xong, 79 tài liệu cũ bị từ chối vì metadata của chúng đã bị khóa cùng index cũ. Owner cho phép dọn, và việc dọn hoàn tất ngày 24/12/2026 lúc 13:27Z.

| Bước | Kết quả |
|---|---|
| Phạm vi | Index `sl-product-hust-rolling92-bgem3-v1` trạng thái `BUILDING` **trong database `scholarlens`**; run `7d1c6ca3-bfe1-4b18-bc6d-ed5d32fd341d`; 13 tài liệu |
| Tham chiếu | 0 thành viên index, 0 câu trả lời đã lưu, 0 khóa ngoại từ ngoài schema `rag`, 0 tài liệu dùng chung với index lịch sử |
| Bản sao | 414 dòng, `sha256 15326b19c07416614a826e8f5c2279fefbf669a843dde492aebb88dbf82f1e18` |
| Dry-run | Xóa đúng 414 dòng rồi hoàn tác |
| Thực hiện | Một transaction; xóa 414 dòng; mọi dòng khác giống hệt trước đó |

Các dòng đã xóa: 75 embedding, 75 chunk, 13 bộ chunk, 13 kết quả parse, 13 tài liệu, 223 bước xử lý, 1 run, 1 index.

**Giữ lại có chủ đích:**
- Dòng seal approval số 2. Đây là nhật ký chỉ ghi thêm, và trigger của database chặn xóa. Không tắt lớp bảo vệ này.
- `SYN-BROKEN`, `SYN-HTML-PENDING` và index `dev-synthetic-smoke`: dữ liệu mẫu cũ, không thuộc lần dựng lỗi.
- File đầu vào và kết quả parse trong bucket.

**Kiểm tra sau khi dọn:**
- traffic, số lượng Khám phá và hai index không đổi;
- 6/6 câu trả lời cũ hiển thị;
- dữ liệu người dùng giống hệt trước;
- 0 lỗi mức ERROR và 0 lỗi 5xx kể từ khi chuyển traffic.

## 5. Chi phí và hạn mức

| Khoản | Giá trị |
|---|---|
| Triển khai, một lần | Ước tính khoảng 0,11 USD theo giá niêm yết; mức duyệt là 0,15 USD |
| Đợt đóng phát hành | Ước tính dưới 0,02 USD |
| Gemini | 15/15 lượt đã dùng, Free Tier; đợt đóng không gọi thêm |
| Lưu image mới | Ước tính tối đa khoảng 0,24 USD mỗi tháng cho một cặp API và web |

Các số trên **chưa đối chiếu với hóa đơn**. Không có instance Cloud SQL mới.

## 6. Rollback

Rollback chỉ chuyển traffic, xem [PRODUCT_ROLLBACK_RUNBOOK.md](PRODUCT_ROLLBACK_RUNBOOK.md). Đích là web `scholarlens-web-beta-9b306dd` và API `scholarlens-api-fuat-8854561`. Backup Cloud SQL trước triển khai: `1798101999913`.

## 7. Phạm vi đóng băng

Không thêm tính năng, không mở rộng kho dữ liệu, không deploy revision mới nếu owner chưa mở lại. Nghiên cứu Stage A–G đã đóng riêng, giữ nhãn `PROVISIONAL_NOT_HUMAN_VALIDATED`, và không bị thay đổi trong đợt này.
