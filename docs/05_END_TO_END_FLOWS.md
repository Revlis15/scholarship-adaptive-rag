# 05. Các luồng từ đầu đến cuối

Mỗi luồng ghi: tác nhân, điểm bắt đầu, các bước với file và hàm, dữ liệu, bảo mật, lỗi, test. Cột "Đã quan sát" cho biết luồng có được chạy thật hay chỉ đọc từ mã:

| Luồng | Đọc mã | Test với database/API giả | Đã quan sát trên bản triển khai (24–25/12/2026) |
|---|---|---|---|
| F1 Hỏi đáp | ✓ | ✓ | ✓ |
| F2 Đăng nhập | ✓ | ✓ (phiên giả) | ✓ (owner) |
| F3 Khám phá, chi tiết | ✓ | ✓ | ✓ |
| F4 Lưu chương trình | ✓ | ✓ | ✓ (owner) |
| F5 Mở lại hội thoại | ✓ | ✓ | ✓ (owner) |
| F6 Dựng index | ✓ | ✓ (PostgreSQL thật, dữ liệu tổng hợp) | ✓ |
| F7 Chuyển model dự phòng | ✓ | ✓ | Chỉ mô phỏng, chưa xảy ra thật |
| F8 Xóa tài khoản | ✓ | ✓ | – |

Trong bảng dưới, `web:` là thư mục `web/`, `api:` là `src/sarag/`.

## F1. Hỏi đáp có trích dẫn

- **Tác nhân:** khách hoặc người đăng nhập. **Bắt đầu:** ô nhập trong `web/app/r3/Chat.tsx`.
- **Điều kiện:** `CHAT_PROVIDER=rag`, database web và API hoạt động.

```mermaid
sequenceDiagram
  participant B as Trình duyệt
  participant W as Web /api/chat
  participant P as PostgreSQL ứng dụng
  participant A as API /api/v1/answer
  participant I as Index pgvector
  participant M as Model sinh
  B->>W: message, history hoặc threadId, programmeId
  W->>W: kiểm Origin, schema, chương trình
  W->>P: admit, acquireLease, reserveBudget
  W->>P: authorizeDispatch
  W->>A: body + assertion (rid, tok, hash body)
  A->>P: tiêu thụ assertion một lần
  A->>A: xác định phạm vi, kiểm tiền đề
  A->>I: tìm 50 vector gần nhất, giữ 10
  A->>I: kiểm quyền nguồn
  A->>M: một lần gọi, JSON nghiêm ngặt
  M-->>A: answer, citations
  A->>I: kiểm quyền nguồn lần hai
  A-->>W: câu trả lời, trích dẫn, usage
  W->>P: settleBudget, saveTurn, releaseLease
  W-->>B: câu trả lời
```

| Bước | File và hàm | Việc |
|---|---|---|
| 1 | `web:app/r3/controller.ts` `send`, `askProvider` | Chụp câu hỏi và phạm vi, gọi `sendChat` |
| 2 | `web:app/api/chat/route.ts` `POST` | `originGuard` → `jsonBody` → `parseChatRequest` → `publicSnapshot` → `currentViewer` |
| 3 | `web:lib/server/ratelimit.mjs` | `admit`, `acquireLease`, `reserveBudget` |
| 4 | `web:lib/server/dispatch.mjs` `runReserved` | Đánh dấu DISPATCHED rồi mới gọi |
| 5 | `web:lib/chat/rag-provider.mjs` `createRagProvider` | Ký assertion, gọi API, kiểm kết quả |
| 6 | `api:app/http.py` `answer` | Kiểm assertion, chế độ, hash body, tiêu thụ `rid` |
| 7 | `api:app/pg_rag.py` `PgRag.answer` | Phạm vi → truy hồi → context → kiểm quyền → sinh → kiểm quyền |
| 8 | `api:app/generation.py` `GroundedGenerator.generate` | Dựng prompt, gọi `LLMPort`, kiểm JSON và nhãn |
| 9 | `web:lib/server/store.mjs` `saveTurn` | Lưu cặp câu hỏi, trả lời (chỉ người đăng nhập) |

**Lỗi thường gặp**

| Mã | Khi nào |
|---|---|
| 401 | Khách gửi `threadId` |
| 403 | Origin lạ |
| 422 | Câu hỏi quá dài, chương trình không tồn tại, phần giữ chỗ không đủ |
| 429 | Hết lượt, đang có câu khác chạy, hết ngân sách |
| 502 | API từ chối assertion (`PROVIDER_AUTH`), model trả sai định dạng |
| 503, 504 | Hệ thống đang đầy (`CAPACITY`), database hoặc API không sẵn sàng; hết thời gian |

Đây là mã trình duyệt nhìn thấy. Mã riêng của API Python ở [tham chiếu API](12_API_REFERENCE.md).

**Test:** `web/tests/phase8.test.mjs`, `web/tests/v12.e2e.test.mjs`, `tests/test_phase8_unified_answer.py`, `tests/test_phase9c_focused.py`.

## F2. Đăng nhập Google

`controller.ts` `signIn` → NextAuth → `web/lib/auth.ts` `authOptions` (PKCE và state) → `signin.mjs` `maySignIn` → `store.mjs` `upsertGoogleUser`. Cookie phiên mã hóa, sống 8 giờ. Mỗi request, `currentViewer` đọc lại tài khoản từ database, nên tài khoản đã xóa mất hiệu lực ngay.

Web chỉ xin quyền `openid email profile`. Test không dùng tài khoản Google thật: `web/tests/v12-unit.test.mjs`, `web/tests/phase9c-security.test.mjs`.

## F3. Khám phá và chi tiết

`web/app/page.tsx` → `loadSnapshot` → `publicProjection` chỉ giữ dữ liệu được duyệt → `R3App` → `Explore` lọc ngay trên trình duyệt theo tên (bỏ dấu), quốc gia, bậc học, loại → `Detail`. Không có request mạng khi đổi bộ lọc. Hạn nộp trong Khám phá ghi là chưa xác minh (`CATALOGUE_DEADLINE_NOTE`).

Test: `web/tests/metadata.test.mjs`, `web/tests/v12-publication.test.mjs`, `web/tests/r3.e2e.test.mjs`.

## F4. Lưu chương trình

`toggleSaved` cập nhật giao diện trước → `POST` hoặc `DELETE /api/saved` → `saveProgramme` / `unsaveProgramme`. Lỗi thì giao diện trả lại trạng thái cũ. Cần đăng nhập. Test: `web/tests/v12-store.test.mjs`.

## F5. Mở lại hội thoại

`openThread` → `GET /api/threads/[id]` → `getThread` theo đúng chủ sở hữu (sai chủ trả 404) → `withholdRevoked` gọi `/api/v1/provenance` để hỏi từng nguồn còn được dùng không → câu trả lời có nguồn bị thu hồi được thay bằng thông báo. Bản ghi trong database không bị sửa.

Câu trả lời sinh từ index cũ được kiểm bằng đúng index đó: `src/sarag/app/history_indexes.py`. Test: `tests/test_history_indexes.py`, `web/tests/rag-history.e2e.test.mjs`.

## F6. Dựng index (offline)

```mermaid
flowchart LR
  M[Manifest nguồn] --> V{Allowlist có chữ ký hợp lệ?}
  V -- không --> X[Từ chối, không đọc tài liệu]
  V -- có --> F[Đọc object, đối chiếu SHA-256 và MIME]
  F --> P[Parse hoặc nhập JSON đã làm sạch] --> Q[Kiểm kỹ thuật] --> C[Chia chunk] --> E[Embedding] --> S{Không lỗi và còn hiệu lực?}
  S -- có --> K[Niêm phong index]
  S -- không --> N[Không phục vụ]
```

`src/sarag/jobs/cli.py` `main` → `src/sarag/jobs/elt.py` `run_elt` → `_admit_run` → `_fetch` → `_parse` → `_commit`. Test: `tests/test_gcp_storage_elt.py`.

## F7. Chuyển model dự phòng

`src/sarag/app/llm_budget.py` `FallbackLLM`: gọi OpenAI trước, giữ chỗ chi phí tối đa trong `replay.llm_spend`. Chạm trần chi tiêu hoặc OpenAI lỗi thì gọi Gemini **một** lần với thời gian còn lại. Test: `tests/test_openai_provider.py`.

## F8. Xóa tài khoản

`DELETE /api/account` → `deleteUser`. Khóa ngoại `ON DELETE CASCADE` xóa hội thoại và chương trình đã lưu. Bộ đếm và bản ghi giữ chỗ hạn mức không bị xóa theo. Chúng không chứa email hay IP, nhưng với người đăng nhập vẫn còn mã tài khoản nội bộ (`u:<id>`, một UUID ngẫu nhiên).
