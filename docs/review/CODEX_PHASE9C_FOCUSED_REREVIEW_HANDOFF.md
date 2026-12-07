# Bàn giao cho Codex: re-review có trọng tâm F1 (Phase 9C, vòng 4)

Bạn là reviewer độc lập. Thay đổi và các kết quả tự kiểm do một agent khác (Claude) thực hiện. Hãy tự kiểm lại.

| Mục | Giá trị |
|---|---|
| Worktree | `D:\VSC\Đồ án 2026\ScholarLens-Dev`, branch `deploy/gcp-dev-v1.2` (local) |
| Phạm vi | **`2dd8b0b..349acb9`**; tài liệu ở commit ngay sau. Các vòng trước đã có kết luận của bạn; F2 đã **CLOSED** ở vòng 3 |
| Yêu cầu | Mục "Vòng 3" trong `docs/review/SCHOLARLENS_PHASE9C_FOCUSED_CODEX_REVIEW.md` (F1-D, High: approval chưa ràng buộc dữ liệu thật của index); checklist tab `87_Phase9C_Focused_Closure` |
| Báo cáo người thực hiện | `docs/review/SCHOLARLENS_PHASE9C_FOCUSED_CLOSURE.md`, mục "Vòng 4": bảng đối chiếu contract, cách enforcement, test, hồi quy, OPS-01 bổ sung |
| Evidence | `D:\VSC\ScholarLens-Archive\phase9c-binding-349acb9\`. `run4.ps1 -Tree <dir> -Label <tên>` chạy `test_repro_r4.py`; `runpg.ps1 -Tree <dir> -Label <tên> [-File <test>]` chạy 11 case sanitized trên PostgreSQL, thời gian seal hoặc quy mô scope. Cần `pgpw.txt` của một PostgreSQL tạm (cổng 55441), xem đầu script |

Chỉ cần xác minh F1-D và các hồi quy liên quan. F3–F6/OPS-01, INT-01 và SEC9C-22 vẫn là gate riêng; người thực hiện không đánh dấu chúng là đạt. Hãy review trong worktree sạch (`git worktree add --detach <dir> 349acb9`), vì Dev có file chưa track của phiên khác.

## Trọng tâm

1. **Approval ràng buộc dữ liệu được seal** (`0006_seal_binding_verification.sql`, `src/sarag/jobs/approve.py`).
   - **Bản ghi authority:**
     - `binding` có đúng là bản ghi mà `binding_sha256` được tính từ đó không?
     - `build` (chunking, embedding profile không có `batch_size`) có đúng không?
     - Danh sách tài liệu có chỉ gồm những gì hàm `check` của job sẽ admit, kèm title, URL và metadata của manifest đã ràng buộc không?
     - Trigger có từ chối bản ghi thiếu, NULL, sai kiểu, trùng tài liệu hay lệch cột không?
   - **`rag.seal_index`:**
     - JSON binding (bằng nhau theo cấu trúc jsonb), cột chunking, model, corpus label và row `embedding_models` (`rag.approval_binds_index`);
     - mỗi member và row document (`rag.approval_covers_members`): digest ở cả chunk set lẫn document, edition, parser theo MIME, chunking hash và strategy, MIME, title, URL, metadata, object key trong namespace, ADMITTED, một chunk set mỗi document;
     - NULL bị coi là không khớp.
   - **Ranh giới và lock:**
     - Còn trường nào thuộc contract đã ký mà role ELT đổi được mà vẫn seal không?
     - Các kiểm tra có nằm trong cùng transaction, sau các khóa sẵn có không?
     - Có state của session nào caller chuẩn bị trước được không? (`seal_index` không dùng temp table; `search_path` có `pg_temp` ở cuối.)
   - **Phần nằm ngoài, đã ghi trong báo cáo:** text chunk và vector so với bytes nguồn (F5); bucket hoặc thư mục chứa key.
2. **Nâng cấp:** bản ghi dạng 0005 không còn seal; `approve-seal` cùng allowlist trả `DENY_APPROVAL_OUTDATED`; ký lại thì seal. Ghi nhận probe upgrade của bạn (index seal trước `0005` vẫn được phục vụ) đã được đưa thành yêu cầu OPS-01.
3. **Hồi quy:**
   - parity `27ec3aa7…`; số câu SQL và provider call không đổi;
   - expiry, revocation, membership bất biến, content digest, publication gate;
   - concurrency writer/seal; rollback; role và bootstrap (ma trận vòng 3);
   - 11 case sanitized trên PostgreSQL với hai role thật;
   - chi phí `seal_index` và quy mô kiểm scope (tuyến tính theo số member).

## Lệnh

```powershell
docker run -d --name <tên> -e POSTGRES_PASSWORD=<ngẫu nhiên> -p 127.0.0.1:<port>:5432 pgvector/pgvector:pg17
$env:SARAG_TEST_RAG_ADMIN_URL = "postgresql://postgres:<pw>@127.0.0.1:<port>/postgres"; $env:SARAG_TEST_PG_ADMIN_URL = $env:SARAG_TEST_RAG_ADMIN_URL
.venv\Scripts\python -m pytest -q tests\test_phase9c_focused.py      # 41
.venv\Scripts\python -m pytest -q                                     # người thực hiện: 613 (Dev, bỏ qua 2 file gold chưa track)
.venv\Scripts\python -m ruff check src tests scripts; .venv\Scripts\python -m mypy src; .venv\Scripts\python scripts\check_repo_hygiene.py
cd web; npm ci; npm test; npm run test:e2e; npx tsc --noEmit; npm run build   # 238 / 63 (có SARAG_TEST_PG_ADMIN_URL); Web không đổi
```

Các file gold chưa track của workstream dataset (`tests/test_gold_*.py`) không thuộc suite tracked. Vòng này không đổi `tests/elt_allowlist.py`.

## Giới hạn

- Không sửa hay commit code, không push, không deploy, không sửa GCP hay IAM.
- Không gọi LLM thật, không dùng embedding từ xa, không chạy ELT trên corpus thật hay đánh giá retrieval.
- Không đụng corpus, RAW, Golden, QREL, snapshot hay `web/.env.local`.
- Không sinh Submission chính thức.

## Deliverable

- Bổ sung mục "Vòng 4" vào báo cáo hiện có của bạn, `docs/review/SCHOLARLENS_PHASE9C_FOCUSED_CODEX_REVIEW.md`, không tạo báo cáo mới.
- Kết luận `PASS`, `PASS_WITH_LIMITATIONS` hoặc `CHANGES_REQUIRED` cho **local scope** của F1.
- Ghi riêng các gate còn mở: F3–F6/OPS-01, INT-01, SEC9C-22.
