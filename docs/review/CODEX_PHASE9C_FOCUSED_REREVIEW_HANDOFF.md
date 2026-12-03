# Bàn giao cho Codex: re-review có trọng tâm F1/F2 (Phase 9C, vòng 2)

Bạn là reviewer độc lập. Thay đổi và các kết quả tự kiểm do một agent khác (Claude) thực hiện. Hãy tự kiểm lại.

| Mục | Giá trị |
|---|---|
| Worktree | `D:\VSC\Đồ án 2026\ScholarLens-Dev`, branch `deploy/gcp-dev-v1.2` (local) |
| Phạm vi | **`75c63e3..2681071`**; tài liệu ở commit ngay sau. Vòng 1 (`ce1984b..75c63e3`) đã có kết luận của bạn |
| Yêu cầu | `docs/review/SCHOLARLENS_PHASE9C_FOCUSED_CODEX_REVIEW.md` (F1-A, F2-A, F2-B), checklist tab `87_Phase9C_Focused_Closure` |
| Báo cáo người thực hiện | `docs/review/SCHOLARLENS_PHASE9C_FOCUSED_CLOSURE.md`, mục "Vòng 2" |
| Evidence | `D:\VSC\ScholarLens-Archive\phase9c-remaining-2681071\`. `run.sh <tree> <baseline\|candidate>` chạy `test_repro_r2.py` (probe F1-A, F2-A, F2-B) trên bất kỳ tree nào; cần `pgpw.txt` của một PostgreSQL tạm, xem đầu script |

Chỉ cần re-review F1, F2, các thay đổi liên quan và hồi quy trực tiếp. F3–F6, INT-01 và SEC9C-22 vẫn là gate riêng; người thực hiện không đánh dấu chúng là đạt. Hãy review trong worktree sạch (`git worktree add --detach <dir> 2681071`), vì Dev có file chưa track của phiên khác.

## Trọng tâm

1. **F1-A: lifecycle tại ranh giới DB** (`0004_index_lifecycle_boundary.sql`, `bootstrap_runtime_roles`, `RagRepository.ensure_index/commit_index/quarantine_index`).
   - Role runtime còn đường nào để tạo, seal, đổi state, identity hay digest, hoặc thêm member, mà không qua `rag.create_index`, `rag.seal_index`, `rag.quarantine_index`? Xem cả grant, default privileges, kế thừa role (`GRANT rag TO sl_migrator`), cascade và DB đã bootstrap trước `0004`.
   - Các hàm SECURITY DEFINER: `search_path`, quyền `EXECUTE`, tham số do caller cung cấp (`p_members`, `p_binding_sha256`, `p_run`), mã lỗi `SL409`/`SL403`.
   - Trigger `index_lifecycle` tự khóa chunk set và document khi seal, và từ chối ngoài `READ COMMITTED`. Có deadlock nào ngoài ca đã nêu trong báo cáo, hoặc lối thoát nào không?
   - Ranh giới approval: chữ ký và cửa sổ hiệu lực chỉ kiểm ở job, còn revocation, binding và nội dung kiểm ở DB. Ranh giới này có chấp nhận được với role ELT là builder được tin trước seal không?
   - Admission, thu hồi và quarantine phải được giữ nguyên.
2. **F2-A: contract** (`src/sarag/app/history_contract.py` ↔ `web/lib/chat/answer-provenance.mjs`).
   - Giới hạn message, dependency, batch và byte có tách riêng và khớp nhau ở hai phía không?
   - `fitRagHistory` (BFF) và `_fit_history` (API): luôn bỏ trọn lượt, không bao giờ cắt tập dependency; `[]` khác với thiếu trường; tích lũy qua nhiều lượt.
   - Body 32 KiB chỉ áp cho `/answer` và `/provenance` (middleware và `json_body`); `/ask` giữ 4 KiB.
3. **F2-B: điểm quyết định và ràng buộc index.**
   - `PgIndexSearch.authorize`: một câu SQL cho evidence và history ở dispatch, ở response và ở endpoint provenance.
   - `index_ref` trong provenance, `deps: {index, docs}` ở BFF, `index` trong lượt history, `/api/v1/provenance {index, documents}` → `{index_ref, admitted}`.
   - Kiểm thread theo batch và theo index (fail closed theo batch); `historyFor(..., provider.name)` bỏ câu trả lời RAG khi đổi sang direct provider.
4. **Hồi quy:**
   - batch hydrate và số câu SQL (có history giảm 7 → 5);
   - parity `27ec3aa7…`;
   - hai contract retrieval; 11 case sanitized;
   - replay, provider, egress, usage và settlement.
5. **Chính sách hiển thị history** (ẩn, không xoá; bỏ câu trả lời RAG khỏi prompt của direct provider) vẫn là đề xuất chờ owner.

## Lệnh

```powershell
docker run -d --name <tên> -e POSTGRES_PASSWORD=<ngẫu nhiên> -p 127.0.0.1:<port>:5432 pgvector/pgvector:pg17
$env:SARAG_TEST_RAG_ADMIN_URL = "postgresql://postgres:<pw>@127.0.0.1:<port>/postgres"; $env:SARAG_TEST_PG_ADMIN_URL = $env:SARAG_TEST_RAG_ADMIN_URL
.venv\Scripts\python -m pytest -q tests\test_phase9c_focused.py      # 18
.venv\Scripts\python -m pytest -q                                     # người thực hiện: 590 (Dev, bỏ qua 2 file gold chưa track)
.venv\Scripts\python -m ruff check src tests scripts; .venv\Scripts\python -m mypy; .venv\Scripts\python scripts\check_repo_hygiene.py
cd web; npm ci; npm test; npm run test:e2e; npx tsc --noEmit; npm run build   # 236 / 62 (có SARAG_TEST_PG_ADMIN_URL)
```

## Giới hạn

- Không sửa hay commit code, không push, không deploy, không sửa GCP hay IAM.
- Không gọi LLM thật, không dùng embedding từ xa, không chạy ELT trên corpus thật hay đánh giá.
- Không đụng corpus, RAW, Golden, QREL, snapshot hay `web/.env.local`.
- Không sinh Submission chính thức.

## Deliverable

- Bổ sung mục "Vòng 2" vào báo cáo hiện có của bạn, `docs/review/SCHOLARLENS_PHASE9C_FOCUSED_CODEX_REVIEW.md`, không tạo hệ thống báo cáo mới.
- Kết luận `PASS`, `PASS_WITH_LIMITATIONS` hoặc `CHANGES_REQUIRED` cho **local scope** của F1 và F2.
- Ghi riêng các gate còn mở: F3–F6, INT-01, SEC9C-22.
