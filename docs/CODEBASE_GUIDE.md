# Đọc và sửa ScholarLens

Hãy bắt đầu bằng một thao tác nhìn thấy được. Chọn một kỳ tuyển, mở Chat rồi quay lại lịch sử. Có ba loại dữ liệu dễ nhầm. Snapshot trả lời câu hỏi “được hiển thị gì”, `TurnCtx` ghi lại “người dùng hỏi trong phạm vi nào”, còn nguồn do API trả về nói “câu trả lời dựa trên tài liệu nào”. Thay một bộ lọc giao diện không thay đổi chỉ mục.

Các đường dẫn dưới đây tính từ gốc repo. Trong từng bảng, đường dẫn ngắn tính từ thư mục ghi ở đầu mục. Dùng **Go to Definition** để đi xuôi, **Find All References** để tìm bên gọi. Riêng route Next.js, hãy tìm chuỗi URL vì framework đăng ký theo tên thư mục.

## 1. Đọc một màn hình từ ngoài vào trong

Mở [web/app/page.tsx](../web/app/page.tsx) trước. Đây là phía server của trang chính. Ghi ra giấy các props truyền cho `R3App`, đặc biệt là `snapshot`, `viewer`, `chat` và `initialSaved`. Chúng là ranh giới giữa dữ liệu server đã chọn và tương tác trình duyệt.

| Trong web/ | Đọc để trả lời câu hỏi nào? | Dòng dữ liệu và nơi sửa |
|---|---|---|
| [lib/r3/snapshot.ts](../web/lib/r3/snapshot.ts) | Vì sao không thấy chương trình? | `loadSnapshot` nhận quyền xem trước, phối hợp với `publication.mjs` và metadata. Trang xử lý `PublicationUnavailable` bằng `pendingSnapshot`. Không sửa file nội dung sinh tự động để làm hiện thẻ. |
| [app/r3/App.tsx](../web/app/r3/App.tsx) | Màn hình được chọn ở đâu? | `R3App` giữ model và controller qua ref, liên kết callback render với React. `Screen` chọn view. Khi sửa listener, đối chiếu mount và cleanup để tránh xử lý hai lần. |
| [lib/r3/model.ts](../web/lib/r3/model.ts) | Một ID trỏ tới bản ghi nào? | `createModel(snapshot)` lập bảng tra `byProg`, `byCycle` và cung cấp `makeCtx`. Bắt đầu ở đây khi hai màn hình hiểu khác nhau về cùng một kỳ. |
| [app/r3/Learner.tsx](../web/app/r3/Learner.tsx) | Sửa thẻ, bộ lọc, chi tiết ở đâu? | `Explore` đọc `S.ex`, chọn các chương trình và dựng `Card`. Màn đã lưu dùng lại view với `savedOnly`. `Detail` và `ScopeBar` đọc chương trình cùng kỳ hiện tại. Thay nhãn ngay tại view nếu chỉ liên quan hiển thị. |
| [app/r3/controller.ts](../web/app/r3/controller.ts) | Nút bấm thay đổi gì? | Tìm giá trị `data-a` của nút. Theo nhánh xử lý đến `go`, `hashFor`, `apply` hoặc lời gọi mạng. `S` là trạng thái phiên. `ret` giúp trả focus sau render. Kiểm tra cả nút Back và đường dẫn mở trực tiếp. |
| [app/r3/Chat.tsx](../web/app/r3/Chat.tsx) và [Dialogs.tsx](../web/app/r3/Dialogs.tsx) | Sửa bong bóng hoặc ngăn nguồn ở đâu? | `TurnView` đọc union `Turn`. `GeminiBody` là tên lịch sử, provider thực nằm ở `gen.provider`. `Drawer` phân biệt `ApiCitationBody` và `SourceBody`. Giữ nhãn nguồn và trạng thái thiếu bằng chứng. |

Thành phần trình bày dùng chung ở `app/r3/ui.tsx`, style toàn trang ở `app/globals.css`. Khi kiểm tra quyền preview, đối chiếu `app/r3/Admin.tsx` với `isAdminPreview` và dữ liệu đã lọc ở server.

**Bài tập đọc đầu tiên.** Tìm `"pick-cycle"` trong controller, lần theo `S.c` đến `makeCtx`. Thử giải thích vì sao đổi kỳ sau khi hỏi không được thay phạm vi của lượt trước. Đọc [test lịch sử](../web/tests/history-lifecycle.test.mjs) để thấy tình huống kỳ không còn thuộc chương trình.

## 2. Từ trình duyệt qua ranh giới server

Từ `Controller.send`, mở tab Network để biết mình đang đi nhánh nào. Hai URL nhận hai dạng payload khác nhau.

| Trong web/ | Bên gọi → nơi xử lý → kết quả |
|---|---|
| `lib/r3/ask-client.mjs` | `askBackend` gửi câu hỏi tới [api/ask](../web/app/api/ask/route.ts). Route xác thực, tạo assertion cho API Python và trả dữ liệu để client phân loại câu trả lời hoặc lỗi. |
| `lib/chat/chat-client.mjs` | `sendChat` gửi message, phạm vi và thông tin hội thoại tới [api/chat](../web/app/api/chat/route.ts). `classifyChatResponse` phân biệt kết quả provider, RAG và lỗi. `account` dùng cho lịch sử và mục lưu. |
| `lib/chat/policy.mjs` và `provider.mjs` | Route dùng `parseChatRequest` và `trimHistory` trước khi gọi provider. Xem `chatMode` và `getChatProvider` để biết nhánh đang chạy. `rag-provider.mjs` chuyển tiếp sang Python. OpenAI phía web có công cụ smoke riêng, không suy ra có selector HTTP chỉ từ tên class hoặc biến môi trường. |
| `lib/auth.ts` và `lib/server/api.ts` | `authOptions` xử lý Google và JWT. `currentViewer` tìm lại người dùng. Các route dùng `originGuard` cho thao tác cần bảo vệ, `jsonBody` đọc body, `ok` và `fail` tạo phản hồi. ID từ client không chứng minh quyền sở hữu. |
| `lib/server/ratelimit.mjs` và `dispatch.mjs` | Route chat dùng `admit`, lease, dự trù token và `runReserved`. Khi debug lỗi quota, phân biệt bị từ chối trước dispatch với lỗi sau khi đã gọi provider. Không retry mù. |
| [lib/server/store.mjs](../web/lib/server/store.mjs) | `getDb` trong `db.ts` trả pool hoặc null. `saveTurn` nhận owner, thread và cặp tin nhắn. `listThreads` trả danh sách, `getThread` đọc nội dung theo owner. SQL khởi tạo nằm ở `netlify/database/migrations/`. Đọc cùng `tests/v12-store.test.mjs`. |

**Ví dụ cần sửa lỗi mục đã lưu.** Đặt breakpoint trong `toggleSaved`, so sánh `S.ex.saved` trước khi gửi và sau phản hồi. Nếu UI đổi rồi trở lại, xem [route saved](../web/app/api/saved/route.ts) và kết quả kiểm phiên trước khi sửa JSX. Sau reload, xem `listSaved` trong `page.tsx`.

## 3. Đọc Python theo điểm vào

Xem `[project.scripts]` trong [pyproject.toml](../pyproject.toml). Ba lệnh vào cùng package [src/sarag](../src/sarag/). Từ đây dùng đường dẫn tương đối trong package.

- `sarag` → `app/cli.py`. `verify_fixtures` kiểm dữ liệu đầu vào, `run_case` theo một fixture. `app/bootstrap.py` lắp các đối tượng và adapter. Đọc đường này đầu tiên để hiểu luồng không cần DB.
- `sarag-api` → [app/http.py](../src/sarag/app/http.py). `main` gọi uvicorn. `create_app` lắp service, middleware và các route theo cấu hình. Tìm `authenticate_dispatch`, `json_body` rồi `ask` hoặc `answer`. HTTP xử lý request bất đồng bộ, phần đồng bộ tốn thời gian được đưa sang `run_in_threadpool`. Lỗi hợp đồng và lỗi nội bộ có cách công bố khác nhau. Test gần nhất là `tests/test_http_api.py` ở gốc.
- `sarag-job` → `jobs/cli.py`. Đây là lệnh vận hành có thể ghi database hoặc artifact. Đọc bộ phân tích đối số và [jobs/elt.py](../src/sarag/jobs/elt.py) thay vì chạy job để học luồng.

| Mối quan tâm | Theo dữ liệu qua module nào? | Điều cần giữ |
|---|---|---|
| Danh tính và dữ liệu vào | `contracts/ids.py` cung cấp định danh và hash. `domain/source/` quản lý registry, intake và kiểu dữ liệu. `adapters/blobstore.py` xử lý đọc object. | Cùng tên file chưa đủ nhận diện cùng nội dung. Kiểm cả edition, digest và quyền đọc. |
| Parse | `domain/knowledge/pipeline.py` với `IngestionPipeline` điều phối parsing và quality trong sandbox. Đối chiếu `adapters/parsers/`, `domain/knowledge/footnotes.py` và `quality.py` khi thiếu bảng hoặc chú thích. | Kiểm segment và locator trước khi xem UI. Gold có `adapters/gold.py` với `GoldLoader` và `gold_release.py`, không đồng nhất Gold với file PDF cần parse lại. |
| Xây index | `jobs/elt.py` phối hợp admission, parse, chunk, embedding và commit. `pipeline/config.py` định nghĩa `PipelineConfig`, `pipeline/profiles/` giữ cấu hình. Xem `pipeline/chunkers.py`, `pipeline/embedding.py` và `adapters/embeddings.py`. | Tách phần tạo dữ liệu khỏi phần truy vấn. Ghi và seal có điều kiện. Không tự sửa profile khi thấy index không khớp. |
| PostgreSQL | [storage/postgres.py](../src/sarag/storage/postgres.py) chứa truy vấn và `PgIndexSearch`. Đọc SQL theo thứ tự trong `storage/migrations/`, sau đó quay lại `PgRag._open` và `_current`. | Kết nối đọc, quyền ghi job và quyền duyệt độc lập. Một cache còn dữ liệu không bảo đảm dữ liệu vẫn được phép dùng. |
| Truy xuất | `app/bootstrap.py` dựng `SandboxRAG` với `domain/retrieval/service.py` và `domain/answer/service.py`. Đường PostgreSQL dùng [app/pg_rag.py](../src/sarag/app/pg_rag.py) → `pipeline/retrieval.py` (`Retriever`) → `pipeline/context.py` (`assemble_context_batch`). | Đọc đúng backend. Cả hai có khái niệm hit nhưng adapter dữ liệu và cách dựng câu trả lời khác nhau. |
| Gọi model | `app/generation.py` chọn `configured_generator`, `GroundedGenerator` dùng context và history. Xem `adapters/llm.py` cho I/O provider, `adapters/egress.py` cho giới hạn gửi đi. Sandbox có `domain/answer/llm.py` và `BaselineAnswerService`. | Tách lỗi của model, lỗi bằng chứng và lỗi transport. Không log prompt, cookie hay tài liệu để debug. |

## 4. Phần nào nằm ngoài request?

- [research/stage_a_harness](../research/stage_a_harness/) có `driver.py`, `exp_config.py`, `admission_gate.py` và `ckpt.py`. Đọc theo thứ tự cấu hình → điều kiện vào → điều phối → khôi phục. Đây là ranh giới nghiên cứu có binding riêng. Test UI không cần đọc checkpoint hoặc nhãn đánh giá.
- [scripts](../scripts/) chứa kiểm tra repo, sinh fixture, so manifest, kiểm Gold và các công cụ đóng gói, vận hành. [web/scripts](../web/scripts/) phụ trách metadata, migration và kiểm tra build. [DEVELOPMENT.md](DEVELOPMENT.md) chỉ rõ nhóm nào nên chạy local.
- [Quyết định thiết kế](decisions/), [ghi chú hợp đồng](CONTRACT_NOTES.md) và [điểm mở rộng](EXTENSION_POINTS.md) giải thích lý do. Khi biên bản cũ khác source, hãy xác định commit và profile mà biên bản mô tả.

Để tự kiểm tra việc đọc hiểu, hãy vẽ lại hai đường đi của một câu hỏi, đánh dấu bước đầu tiên có thể ghi DB và chỉ ra nơi loại bỏ phản hồi đến muộn. So với [SYSTEM_FLOWS.md](SYSTEM_FLOWS.md) trước khi sửa.
