# Bàn giao cho Codex: re-review có trọng tâm F1/F2 (Phase 9C)

Bạn là reviewer độc lập. Thay đổi và các kết quả tự kiểm do một agent khác (Claude) thực hiện. Hãy tự kiểm lại.

| Mục | Giá trị |
|---|---|
| Worktree | `D:\VSC\Đồ án 2026\ScholarLens-Dev`, branch `deploy/gcp-dev-v1.2` (local) |
| Phạm vi | **`ce1984b..75c63e3`**; tài liệu ở commit ngay sau |
| Yêu cầu | `docs/review/SCHOLARLENS_PHASE9C_CODEX_REREVIEW.md` (F1, F2), checklist tab `87_Phase9C_Focused_Closure` |
| Báo cáo người thực hiện | `docs/review/SCHOLARLENS_PHASE9C_FOCUSED_CLOSURE.md` |
| Evidence | `D:\VSC\ScholarLens-Archive\phase9c-focused-75c63e3\`. Script `repro_f1_f2.py` chạy được trên cả `ce1984b` và `75c63e3`; cần biến `TMP_PROOF`. Script `parity.py` cần `TMP_PERF` |

Chỉ cần re-review F1, F2, các thay đổi liên quan và hồi quy. F3–F6 và INT-01 vẫn là gate kích hoạt hoặc cutover; người thực hiện không đánh dấu chúng là đạt. Hãy review trong worktree sạch (`git worktree add --detach <dir> 75c63e3`), vì Dev có file chưa track của phiên khác.

## Trọng tâm

1. **F1: inventory dữ liệu được phục vụ và các bất biến trong `0003_sealed_content_integrity.sql`.**
   - Còn dữ liệu nào ảnh hưởng tới retrieval, context hay citation mà vẫn sửa được sau seal không?
   - Có đường nào khác ngoài trigger không: quyền của role `rag`, quyền chủ bảng, `SECURITY DEFINER` `ensure_model_hnsw`, cascade, TRUNCATE?
   - Thứ tự khóa giữa writer trigger (`FOR SHARE`) và `commit_index` (`FOR UPDATE` trên index, chunk set, document): có deadlock không, có lối thoát nào không?
   - Bước kiểm nội dung khi seal; `content_digest`; reader cold và warm.
   - Tương tác với admission, thu hồi và quarantine.
   - Index lịch sử không có digest phải bị giữ lại.
2. **F2: điểm quyết định response trên toàn bộ evidence đã dispatch cùng các phụ thuộc trong history** (`pg_rag.answer`, `_still_allowed`, `_admitted_history`).
   - `provenance` do server ghi, độc lập với citation.
   - BFF lưu `deps`, `historyTurn` và `withholdRevoked` khi đọc thread.
   - Endpoint `/api/v1/provenance`: xác thực, giới hạn, fail closed.
   - Usage và settlement khi câu trả lời bị ẩn.
   - Cách ly giữa người dùng.
   - Race giữa response, lưu và đọc (xem phần rủi ro còn lại của báo cáo).
3. **Hồi quy:**
   - batch hydrate và số câu SQL;
   - parity (digest `27ec3aa7…`);
   - hai contract retrieval;
   - 11 case sanitized;
   - replay, provider và egress không bị ảnh hưởng.
4. **Chính sách hiển thị history** (ẩn, không xóa) là đề xuất, chờ owner nghiệm thu.

## Lệnh

```powershell
docker run -d --name <tên> -e POSTGRES_PASSWORD=<ngẫu nhiên> -p 127.0.0.1:<port>:5432 pgvector/pgvector:pg17
$env:SARAG_TEST_RAG_ADMIN_URL = "postgresql://postgres:<pw>@127.0.0.1:<port>/postgres"; $env:SARAG_TEST_PG_ADMIN_URL = $env:SARAG_TEST_RAG_ADMIN_URL
.venv\Scripts\python -m pytest -q tests\test_phase9c_focused.py      # 10
.venv\Scripts\python -m pytest -q                                     # người thực hiện: 582 (Dev, bỏ qua 2 file gold chưa track)
.venv\Scripts\python -m ruff check src tests scripts; .venv\Scripts\python -m mypy; .venv\Scripts\python scripts\check_repo_hygiene.py
cd web; npm ci; npm test; npm run test:e2e; npx tsc --noEmit; npm run build   # 231 / 58
```

## Giới hạn

- Không sửa hay commit code, không push, không deploy, không sửa GCP hay IAM.
- Không gọi LLM thật, không dùng embedding từ xa, không chạy ELT trên corpus thật hay đánh giá.
- Không đụng corpus, RAW, Golden, QREL, snapshot hay `web/.env.local`.
- Không sinh Submission chính thức.

## Deliverable

- `docs/review/SCHOLARLENS_PHASE9C_CODEX_FOCUSED_REREVIEW.md`.
- Kết luận `PASS`, `PASS_WITH_LIMITATIONS` hoặc `CHANGES_REQUIRED` cho **local scope** của F1 và F2.
- Ghi riêng các gate còn mở: F3–F6, INT-01, SEC9C-22.
