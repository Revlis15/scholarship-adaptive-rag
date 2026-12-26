# ScholarLens

ScholarLens giúp sinh viên Đại học Bách khoa Hà Nội (HUST) tìm học bổng và chương trình trao đổi quốc tế, và hỏi đáp về chúng bằng tiếng Việt. Câu trả lời dẫn tới đoạn thông báo chính thức làm căn cứ.

Đây là mã nguồn của đồ án tốt nghiệp *A Question Answering System on Scholarships and International Exchange Programmes for Students at Hanoi University of Science and Technology* (2026). *English summary at the [end](#english-summary).*

**Dùng thử:** [scholarlens-web-799956999127.asia-southeast1.run.app](https://scholarlens-web-799956999127.asia-southeast1.run.app). Câu hỏi đầu tiên sau lúc nghỉ có thể chờ 40–55 giây. ScholarLens là nguyên mẫu học thuật, không phải dịch vụ chính thức của HUST.

| Khám phá | Câu trả lời kèm nguồn (điện thoại) |
|---|---|
| ![Danh sách 30 chương trình với tìm kiếm và bộ lọc](docs/assets/beta4-explore.png) | <img src="docs/assets/beta4-answer-source-mobile.png" alt="Câu trả lời về hạn nộp, mở kèm đoạn nguồn" width="300"> |

## Bài toán và mục tiêu

Thông báo học bổng nằm rải rác trong trang web và file PDF. Điều kiện, quyền lợi, hạn nộp ở nhiều nơi; thông báo cũ trông giống thông báo mới. Một chatbot đa dụng có thể trả lời trôi chảy mà không cho biết hạn nộp lấy từ đâu.

1. Xây dựng ứng dụng tìm trong tập nguồn đã duyệt, trích dẫn được, và từ chối khi thiếu bằng chứng.
2. Đánh giá có kiểm soát các cách truy hồi, rerank và sinh câu trả lời trên câu hỏi tiếng Việt.

**Phạm vi:** thông báo liên quan đến sinh viên HUST, dữ liệu sản phẩm mốc 24/12/2026. Hệ thống không nộp hồ sơ thay và không kết luận ai đủ điều kiện.

## Sản phẩm và nghiên cứu là hai phần khác nhau

| | Sản phẩm (`web/`, `src/`) | Nghiên cứu (`research/`) |
|---|---|---|
| Truy hồi | Dense BGE-M3, cố định | Dense, BM25, hybrid, rerank, Adaptive |
| Model sinh | `gpt-6-luna`, dự phòng `gemini-3.5-flash-lite` | Qwen3-8B và các model so sánh |
| Dữ liệu | 92 nguồn, 453 chunk | 105 tài liệu, 438 chunk, 139 câu hỏi |

Điểm nghiên cứu **không** mô tả chất lượng sản phẩm. Sản phẩm không dùng Adaptive RAG, reranker hay Qwen3-8B.

## Chức năng

- **Hỏi đáp** trên toàn bộ nguồn hoặc một chương trình, có trích dẫn đánh số.
- **Xem nguồn:** đoạn trích, ngày công bố, liên kết tới thông báo gốc.
- **Khám phá** 30 chương trình theo tên, quốc gia, bậc học, loại.
- **Đăng nhập Google** (không bắt buộc) để giữ hội thoại và chương trình đã lưu; xóa được tài khoản cùng dữ liệu.
- **Kiểm tra phạm vi:** từ chối nhiều tiền đề sai trước khi gọi model.

## Phương pháp

1. Nguồn được owner ký duyệt, che dữ liệu cá nhân, chia chunk 1.200 ký tự, mã hóa bằng BGE-M3, rồi niêm phong thành index.
2. Câu hỏi được xác định phạm vi, mã hóa, tìm 50 chunk gần nhất và giữ 10.
3. Tối đa 8 đoạn được đưa cho model trong một lần gọi.
4. Hệ thống chỉ nhận trích dẫn trỏ tới đoạn đã đưa, và kiểm lại quyền dùng nguồn trước khi trả lời.

## Kiến trúc

```mermaid
flowchart LR
  U[Trình duyệt] --> W["Web: Next.js + BFF"]
  W -->|assertion dùng một lần| A["API: FastAPI"]
  A --> L[OpenAI, dự phòng Gemini]
  W --> D[("PostgreSQL: tài khoản,<br/>hội thoại, hạn mức")]
  A -->|chỉ đọc| I[("PostgreSQL + pgvector:<br/>index niêm phong")]
  J[Job ELT, nguồn đã ký] --> I
```

| Phần | Công nghệ |
|---|---|
| Web | Next.js 16, React 19, TypeScript, NextAuth |
| API, xử lý dữ liệu | Python 3.12, FastAPI, Pydantic, pdfplumber, lxml |
| Truy hồi | `BAAI/bge-m3`, PostgreSQL 17, pgvector |
| Triển khai | Cloud Run, Cloud SQL, Cloud Storage, Secret Manager |

Chi tiết: [kiến trúc hệ thống](docs/02_SYSTEM_ARCHITECTURE.md).

## Cấu trúc thư mục

| Đường dẫn | Nội dung |
|---|---|
| [`web/`](web/) | Ứng dụng Next.js, route server, test |
| [`src/sarag/`](src/sarag/) | API, truy hồi, dựng index |
| [`research/`](research/) | Mã, cấu hình và báo cáo nghiên cứu Stage A–G |
| [`tests/`](tests/), [`fixtures/`](fixtures/) | Test Python và tài liệu tổng hợp |
| [`deploy/`](deploy/), [`scripts/`](scripts/) | Triển khai, script chạy cục bộ và bảo trì |
| [`docs/`](docs/) | Tài liệu |

## Bắt đầu nhanh

**Cần có:** Git, [uv](https://docs.astral.sh/uv/) (tự tải Python 3.12), Node.js 22, PowerShell 7. Không cần API key, tài khoản cloud, và không tốn phí.

```powershell
git clone --branch main https://github.com/Revlis15/scholarship-adaptive-rag.git ScholarLens
cd ScholarLens
pwsh scripts/setup.ps1
pwsh scripts/start-local.ps1
```

Mở <http://127.0.0.1:4402>. Đây là giao diện và BFF thật với database nhúng; **câu trả lời là mẫu cố định**, không phải thông tin học bổng. Dừng bằng Ctrl+C hoặc `scripts/stop-local.ps1`.

### Chạy từng phần (mọi hệ điều hành)

```sh
uv sync --locked --extra gcp
npm --prefix web ci

# Frontend, chế độ phát triển: Khám phá dùng được, chat chưa cấu hình
npm --prefix web run dev -- --hostname 127.0.0.1 --port 18372

# Backend: http://127.0.0.1:18371/readyz trả "ready":true
uv run --no-sync python -m uvicorn sarag.app.http:create_app --factory --host 127.0.0.1 --port 18371

# Pipeline hỏi đáp trên tài liệu tổng hợp, model giả
uv run --no-sync sarag verify-fixtures
uv run --no-sync sarag ask-sandbox "Hồ sơ cần nộp gồm những gì?" --embedder test-hashing --llm test-extractive
```

### Cấu hình môi trường và dữ liệu

Tên biến ở [`.env.example`](.env.example) và [`web/.env.example`](web/.env.example). Chat thật cần PostgreSQL, API key của model (**OpenAI tính phí**) và một index tự dựng. Hướng dẫn: [cài đặt](docs/14_INSTALLATION_AND_SETUP.md), [dữ liệu](docs/10_DATASET_GUIDE.md).

Repository **không có** tài liệu nguồn, index, câu hỏi và đáp án nghiên cứu, điểm chấm thô, dữ liệu người dùng và secret. Vì vậy không thể dựng lại đầy đủ sản phẩm hay chạy lại toàn bộ phép đo chỉ từ đây.

## Kiểm thử

```powershell
pwsh scripts/verify-local.ps1          # lint, kiểu, test Python và web
pwsh scripts/verify-local.ps1 -Full    # thêm build và E2E
```

92 test Python và 3 test web cần PostgreSQL thử; chúng bị bỏ qua nếu chưa cấu hình. Xem [hướng dẫn kiểm thử](docs/16_TESTING_GUIDE.md).

## Đánh giá

> **`PROVISIONAL_NOT_HUMAN_VALIDATED`.** Mọi điểm trong bảng do hai model ngôn ngữ chấm. Không có đánh giá độc lập của người.

**Câu hỏi:** chỉ rerank những câu mà bước tìm đầu còn lưỡng lự (Adaptive) có tốt hơn pipeline cố định không? Cấu hình được chọn trên 73 câu phát triển, rồi kiểm định một lần trên 66 câu giữ kín. GAS là tỷ lệ ý bắt buộc được trả lời đúng và có căn cứ (0–1).

| Cấu hình | GAS, Sonnet / Luna | Tỷ lệ rerank | Thời gian đến khi có prompt (CPU) |
|---|---:|---:|---:|
| C00: dense gốc | 0,423 / 0,380 | 0 % | không đo ở đây |
| G024: cố định tốt nhất trên tập phát triển | 0,419 / 0,380 | 0 % | 0,13 s |
| G024R: luôn rerank | 0,491 / 0,452 | 100 % | 15,81 s |
| Adaptive | 0,487 / 0,451 | 19,7 % | 3,20 s |

| Giả thuyết | Chênh lệch GAS (Sonnet, CI 95 %) | Kết luận |
|---|---|---|
| H1: Adaptive tốt hơn G024 | +0,068 [+0,011; +0,134], p Holm 0,086 | Chưa xác lập |
| H2: G024 tốt hơn C00 | −0,004 [−0,044; +0,043], p Holm 0,908 | Chưa xác lập |
| H3: Adaptive kém G024R không quá 0,05 | −0,003, cận dưới một phía −0,071 | Chưa xác lập |

Nghiên cứu không cho thấy Adaptive tốt hơn, và cũng không cho thấy hai bên tương đương. Phân vị 95 của thời gian gần bằng nhau (15,95 s và 16,76 s). Một kiểm tra lặp lại trên tập Validation không đạt, nên nghiên cứu không hoàn toàn theo giao thức ban đầu.

Bằng chứng: [báo cáo đánh giá](research/stage_g/FINAL_EVALUATION_REPORT.md), [ma trận thí nghiệm](research/final_consolidation/docs/EXPERIMENT_MATRIX_FINAL.md), [sổ sai lệch](research/final_consolidation/docs/PROTOCOL_DEVIATION_REGISTER.md).

## Giới hạn chính

- Chất lượng câu trả lời của sản phẩm chưa được chấm trên bộ câu hỏi có đáp án.
- Dữ liệu là ảnh chụp, không tự cập nhật. Hãy xem thông báo chính thức trước khi nộp hồ sơ.
- Khám phá không hiển thị hạn nộp đã xác minh; chat có thể trích hạn nộp nhưng không biết hôm nay là ngày nào.
- Hạn mức mỗi ngày: 20 câu mỗi tài khoản; 30 câu dùng chung cho mọi khách.
- Hạ tầng tối thiểu, không dự phòng.

Đầy đủ: [giới hạn đã biết](docs/18_KNOWN_LIMITATIONS.md).

## Tài liệu

| Muốn | Đọc |
|---|---|
| Hiểu dự án | [Tổng quan](docs/01_PROJECT_OVERVIEW.md) · [Kiến trúc](docs/02_SYSTEM_ARCHITECTURE.md) · [Thuật ngữ](docs/19_GLOSSARY.md) |
| Học mã nguồn | [Lộ trình 18 chặng](docs/04_LEARNING_ROADMAP.md) · [Bản đồ mã nguồn](docs/03_CODEBASE_MAP.md) · [Luồng đầu cuối](docs/05_END_TO_END_FLOWS.md) |
| Đi sâu từng phần | [Frontend](docs/06_FRONTEND_GUIDE.md) · [Backend](docs/07_BACKEND_GUIDE.md) · [Pipeline RAG](docs/08_RAG_PIPELINE.md) · [Thuật toán](docs/09_ALGORITHM_GUIDE.md) |
| Tra cứu | [API](docs/12_API_REFERENCE.md) · [Mô hình dữ liệu](docs/13_DATA_MODEL.md) · [Sơ đồ](docs/diagrams/) |
| Dữ liệu, đánh giá | [Dữ liệu](docs/10_DATASET_GUIDE.md) · [Đánh giá](docs/11_EVALUATION_GUIDE.md) · [Đối chiếu đồ án](docs/17_THESIS_CODE_MAPPING.md) |
| Vận hành | [Triển khai](docs/15_DEPLOYMENT_ARCHITECTURE.md) · [Hồ sơ phát hành](docs/product_final/PRODUCT_FINAL_RELEASE_REPORT.md) |

| Tag | Nội dung |
|---|---|
| `v1.0.0-thesis` | Mã nguồn đi cùng đồ án: sản phẩm beta.4, mã nghiên cứu chính, tài liệu. Script Stage A–C được đưa vào Git sau khi nộp quyển |
| `v1.0.0-beta.4` | Bản sản phẩm đang triển khai |
| `v1.0.0-beta.1` đến `beta.3` | Các bản trước |

Chưa chọn giấy phép mã nguồn mở. Thông báo học bổng thuộc về đơn vị ban hành.

## English summary

ScholarLens is a 2026 graduation thesis at Hanoi University of Science and Technology. It has two separate parts: a public web application that answers Vietnamese questions about scholarships and exchange programmes with citations to approved notices, and a controlled study of fixed and adaptive retrieval-augmented generation. The product uses fixed dense retrieval; research scores do not describe it. None of the study's three hypotheses was established, and scores come from LLM judges without human validation. To run the interface locally with sample answers, use the four commands under [Bắt đầu nhanh](#bắt-đầu-nhanh).
