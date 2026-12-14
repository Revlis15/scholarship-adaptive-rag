# Lần theo một thao tác trong ScholarLens

Dùng đường dẫn tính từ gốc repo. Trong phần web, `app/` và `lib/` nằm dưới `web/`. Trong Python, các module nằm dưới `src/sarag/`. Mỗi mục kết thúc ở một kết quả quan sát được.

## Khởi động

1. Python nạp `app/http.py:create_app`. `ApiSettings.from_env` đọc cấu hình. Khi tắt demo, `/healthz` cho biết tiến trình sống và `/readyz` trả trạng thái cùng môi trường. Ứng dụng trả về trước khi đăng ký route hỏi đáp. Khi bật demo, cấu hình chưa đủ có thể chặn khởi động.
2. Với backend fixture, `app/bootstrap.py` dựng service sandbox. Với PostgreSQL, `PgRag` sử dụng index đã chỉ định. Có thể có bước preload nền. Endpoint sinh câu trả lời còn phụ thuộc generator và nơi chống replay.
3. Khi tải trang, `web/app/page.tsx` lấy `currentViewer`, quyền preview, mục đã lưu và cấu hình chat. `loadSnapshot` trả metadata được phép xem. Nếu publication chưa sẵn sàng, `pendingSnapshot` giữ khung trang và không đưa chương trình bị chặn xuống client.
4. `R3App` tạo model và `Controller`. `mount` và `apply` đồng bộ hash với state. `Screen` dựng view. Khi rời trang, `unmount` hủy các lượt đọc đang theo dõi.

## Khám phá → chi tiết → lưu

- `#/explore` → `Learner.tsx:Explore` → lọc trên snapshot theo `S.ex` → `Card`. Khi đổi bộ lọc, kiểm state trước khi tìm request mạng. Danh sách đã có ở client.
- Mở thẻ → `controller.ts` cập nhật ID chương trình, chuyển hash qua `hashFor("detail")` → `Detail` đọc model. Chọn kỳ bằng `pick-cycle` cập nhật `S.c`. `ScopeBar` cho biết phạm vi khi sang Chat. Không dùng ID kỳ của chương trình khác.
- Lưu → `toggleSaved` cập nhật giao diện trước → `/api/saved` kiểm phiên và thao tác theo owner → `lib/server/store.mjs` ghi PostgreSQL. Nếu lỗi, controller khôi phục danh sách và báo trạng thái. Tải lại trang để đối chiếu với `listSaved`.

## Đăng nhập

`Controller.signIn` nạp `next-auth/react` và yêu cầu Google với URL quay lại có hash. `app/api/auth/[...nextauth]/route.ts` dùng `lib/auth.ts:authOptions`. Callback `signIn` kiểm profile, `upsertGoogleUser` ghi tài khoản, `jwt` gắn định danh nội bộ. Lần render tiếp theo, `currentViewer` tra lại user. Đăng xuất dùng `signOut`. Thiếu cấu hình Google hoặc DB có thể khiến nút đăng nhập không khả dụng. Không dùng phiên thật trong test.

## Một câu hỏi đi đâu?

`Chat.tsx` → `Controller.ask` → `makeCtx` chụp câu hỏi cùng chương trình và kỳ. Có thể cần làm rõ phạm vi ngay trên giao diện. Khi gửi, `send` quản lý pending và chọn một trong hai nhánh.

### Nhánh r3

`lib/r3/ask-client.mjs:askBackend` gửi `{query}` tới `app/api/ask/route.ts`. BFF kiểm origin và người dùng, dùng `lib/assertion.mjs` để xác thực với `/api/v1/ask`. Python kiểm người gọi, giới hạn tần suất, loại và kích thước body rồi validate `AskRequest`. `run_in_threadpool` gọi `demo.service.ask` hoặc `PgRag.ask`. Nhánh PostgreSQL trích xuất từ context. Kết quả quay về client dưới dạng nội dung, hành động và citation hoặc lỗi đã lọc.

### Nhánh provider

1. `askProvider` → `sendChat` → `POST /api/chat` với `message`, `programmeId`, `cycleId` và `threadId` nếu có. Khách có thể gửi history giới hạn. Với tài khoản, server tự đọc thread thuộc owner.
2. `app/api/chat/route.ts:POST` kiểm origin, đọc body, xác định viewer và subject. `admit` kiểm hạn mức, `acquireLease` giới hạn đồng thời. Server lập ngữ cảnh từ dữ liệu được phép, giới hạn history và kiểm ngân sách.
3. `runReserved` điều phối dispatch, timeout và quyết toán. Provider trực tiếp đi qua `provider.mjs`. Khi `CHAT_PROVIDER=rag`, `rag-provider.mjs` gửi payload gắn với reservation đến `/api/v1/answer`.
4. Trong `app/http.py:answer`, kiểm assertion, mode và hash của body trước khi tiêu reservation chống replay. Chỉ sau đó mới gọi `PgRag.answer`. Đừng phát lại HTTP đã ký để debug.
5. `PgRag._current` kiểm index. `_retrieve` dùng `Retriever` và `assemble_context_batch` để lấy bằng chứng từ `PgIndexSearch.hydrate`. `GroundedGenerator` nhận câu hỏi, lịch sử và context. Kết quả đi qua kiểm tra nguồn và quyền sử dụng trước khi trả nội dung, citation và usage. BFF xử lý chi phí của lượt đã dispatch.
6. Route lưu cặp tin nhắn nếu có viewer, trả trạng thái lưu và kết quả cho client. Lease được giải phóng ở bước dọn dẹp. `send` cập nhật turn và trả focus khi phù hợp.

## Hiển thị nguồn

`Chat.tsx:TurnView` phân biệt turn có `api` và turn có `gen`. Với citation từ API, theo nhãn vào `Dialogs.tsx:Drawer` rồi `ApiCitationBody`. Với tham chiếu metadata của chương trình, xem `SourceBody`. Hai nguồn có thể khác nhau. Không lấy nhãn metadata để bù cho citation vắng mặt. Khi mở lịch sử, `gen.sources` có thể chỉ còn danh sách nguồn rút gọn.

## Ghi và mở lại hội thoại

- Sau khi có kết quả, route giữ scope và provenance cần thiết. `store.mjs:saveTurn` mở transaction ngắn, tạo hoặc khóa thread đúng owner, ghi user trước assistant và cập nhật thread. Lỗi ghi dẫn tới rollback. `saved=false` có thể đi cùng một câu trả lời hợp lệ.
- `loadThreads` → `GET /api/threads` → `listThreads`. `openThread` → `GET /api/threads/[id]` → `getThread` theo viewer. Thread không tồn tại hoặc thuộc tài khoản khác đều trả 404.
- `withholdRevoked` trong `lib/chat/answer-provenance.mjs` dùng `createProvenanceCheck` để đối chiếu tài liệu với `/api/v1/provenance`. Nếu không xác nhận được nguồn RAG, phản hồi thay nội dung bằng thông báo. Bản ghi không bị sửa.
- `openThread` bỏ phản hồi đã hủy. `restoreTurns` ghép cặp user và assistant liền nhau, đối chiếu ID với snapshot hiện tại, khôi phục provider và nhãn. Đổi thread khi request đang chờ được kiểm trong `history-lifecycle.test.mjs`. Lịch sử tạm của khách chỉ sống trong trang.

## Đưa tài liệu vào index

Đây là luồng offline. Chỉ đọc code khi tìm hiểu.

`jobs/cli.py` → `jobs/elt.py:run_elt` → `_admit_run` và kiểm Gold khi áp dụng → `_fetch` đọc có giới hạn và đối chiếu bytes → `_parse` lấy segment kèm locator → QA, chunk và embedding theo profile → `_commit` và lớp storage. Xem `jobs/admission.py` để hiểu điều kiện trước đọc. Đối chiếu `rag.ingestion_runs` với trạng thái từng bước. Một lượt có tài liệu đã xử lý chưa đồng nghĩa index được seal. Đọc [kiến trúc mục 6 và 7](ARCHITECTURE.md) cho schema và điều kiện seal.

## Khi có lỗi

Kiểm URL và mã HTTP trước. Với 401/403, tách phiên web khỏi assertion nội bộ. Với 422, so payload với schema ở đúng endpoint. Với 429, xem giới hạn và thời gian chờ. Với 503, kiểm pool, lease và cấu hình provider trước khi thử lại. Dùng trace ID khi có để đối chiếu log đã lọc. Không đưa header, token hay câu hỏi cá nhân vào log.
