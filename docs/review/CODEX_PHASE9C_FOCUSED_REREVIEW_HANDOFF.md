# Bàn giao cho Codex: re-review có trọng tâm exact object key (Phase 9C, vòng 5)

Bạn là reviewer độc lập. Thay đổi và các kết quả tự kiểm do một agent khác (Claude) thực hiện. Hãy tự kiểm lại.

| Mục | Giá trị |
|---|---|
| Worktree | `D:\VSC\Đồ án 2026\ScholarLens-Dev`, branch `deploy/gcp-dev-v1.2` (local) |
| Phạm vi | **`9a25251..5506d65`**; tài liệu ở commit ngay sau. Các vòng trước đã có kết luận của bạn. F2 đã **CLOSED**; các kiểm soát F1-D khác đã nghiệm thu ở vòng 4 |
| Yêu cầu | Mục "Vòng 4" trong `docs/review/SCHOLARLENS_PHASE9C_FOCUSED_CODEX_REVIEW.md`: "Finding còn mở: F1-D, exact object-key comparison" (Medium); checklist tab `87_Phase9C_Focused_Closure` |
| Báo cáo người thực hiện | `docs/review/SCHOLARLENS_PHASE9C_FOCUSED_CLOSURE.md`, mục "Vòng 5": nguyên nhân, contract object key, thay đổi source, test, hồi quy, OPS-01 bổ sung, rủi ro còn lại |
| Evidence | `D:\VSC\ScholarLens-Archive\phase9c-objectkey-5506d65\`. `run5.ps1 -Tree <dir> -Label <tên>` chạy `test_repro_r5.py`; `runpg.ps1 -Tree <dir> -Label <tên> [-File <test>]` chạy 11 case sanitized hoặc đo thời gian seal. Cần `pgpw.txt` của một PostgreSQL tạm (cổng 55441) đặt ở thư mục cha của `repro\`; xem đầu script |

Chỉ cần xác minh exact object key binding và các hồi quy liên quan trực tiếp. F3–F6/OPS-01, INT-01 và SEC9C-22 vẫn là gate riêng; người thực hiện không đánh dấu chúng là đạt. Hãy review trong worktree sạch (`git worktree add --detach <dir> 5506d65`), vì Dev có file chưa track của phiên khác.

## Trọng tâm

1. **Contract object key** (`0007_exact_object_key.sql`, `admission.check_run`):
   - **Grammar:** `rag.is_object_key` có trùng với `admission.OBJECT_KEY` và `raw_key` của manifest không?
   - **Store root** (`rag.store_root`): root lấy từ `manifest_uri` của run, bỏ đi `'/' || manifest_key` đã ký, với điều kiện run có `manifest_sha256` đã ký. Root phải đúng dạng `gs://<bucket>` hoặc `file:///…`. Mọi trường hợp khác phải là NULL.
   - **So sánh:** mỗi member phải thỏa `raw_uri = root || '/' || input_ref` chính xác. Không còn so hậu tố hay chuỗi con, không decode, không chuẩn hóa. NULL phải fail closed.
2. **Đường seal thật:**
   - Kiểm tra có chạy trong transaction của `seal_index`, sau các khóa sẵn có (document `FOR UPDATE`) không?
   - `p_run` NULL hoặc run không phù hợp có dẫn tới `DENY_APPROVAL_SCOPE` với tập member không rỗng không?
   - Mọi ca từ chối có để index ở `BUILDING`, không membership, không digest không?
   - Index có vị trí sai có được reader phục vụ không?
3. **Phạm vi tin cậy:**
   - **GCS:** key được ràng buộc theo cấu trúc, kể cả khi role ELT tự ghi run, vì `gs://<bucket>/<prefix>` không phải store root. Bucket vẫn là cấu hình.
   - **Store local:** ranh giới root/key không suy ra được từ URI, nên root theo run (row do ELT ghi) là cấu hình, tương đương bucket. Rủi ro này đã ghi trong báo cáo. Giới hạn đó có chấp nhận được trong local scope không?
4. **Hồi quy:**
   - authority độc lập, binding và approval record của `0006`, ma trận quyền DB;
   - membership bất biến và content digest; expiry, revocation, locking, rollback;
   - F2 history provenance;
   - parity, số câu SQL và model call;
   - 11 case sanitized;
   - các test cũ trước đây gọi seal trực tiếp với `NULL`, nay truyền một run.

## Lệnh

```powershell
docker run -d --name <tên> -e POSTGRES_PASSWORD=<ngẫu nhiên> -p 127.0.0.1:<port>:5432 pgvector/pgvector:pg17
$env:SARAG_TEST_RAG_ADMIN_URL = "postgresql://postgres:<pw>@127.0.0.1:<port>/postgres"; $env:SARAG_TEST_PG_ADMIN_URL = $env:SARAG_TEST_RAG_ADMIN_URL
.venv\Scripts\python -m pytest -q tests\test_phase9c_focused.py      # 43
.venv\Scripts\python -m pytest -q -k "whole_object_key or gcs_store_seals" tests\test_phase9c_focused.py   # 2 test mới
.venv\Scripts\python -m pytest -q                                     # người thực hiện: 615 (Dev, bỏ qua 2 file gold chưa track)
.venv\Scripts\python -m ruff check src tests scripts; .venv\Scripts\python -m mypy; .venv\Scripts\python scripts\check_repo_hygiene.py
cd web; npm ci; npm test; npm run test:e2e; npx tsc --noEmit; npm run build   # 238 / 63 (có SARAG_TEST_PG_ADMIN_URL); Web không đổi
```

Để thấy hai test mới phát hiện lỗi trên baseline, đặt `PYTHONPATH=<worktree 349acb9>\src` rồi chạy hai test đó: cả hai fail ở biến thể thêm prefix.

Các file gold chưa track của workstream dataset (`tests/test_gold_*.py`) không thuộc suite tracked. Vòng này không sửa chúng.

## Giới hạn

- Không sửa hay commit code, không push, không deploy, không sửa GCP hay IAM.
- Không gọi LLM thật, không dùng embedding từ xa, không chạy ELT trên corpus thật hay đánh giá retrieval.
- Không đụng corpus, RAW, Golden, QREL, snapshot hay `web/.env.local`.
- Không sinh Submission chính thức. Không mở Phase 9D.

## Deliverable

- Bổ sung mục "Vòng 5" vào báo cáo hiện có của bạn, `docs/review/SCHOLARLENS_PHASE9C_FOCUSED_CODEX_REVIEW.md`, không tạo báo cáo mới.
- Kết luận `PASS`, `PASS_WITH_LIMITATIONS` hoặc `CHANGES_REQUIRED` cho **local scope** của F1-D.
- Nếu đạt: người thực hiện đề nghị **kết thúc Phase 9C trong phạm vi local**. Real corpus integration và deployment vẫn `BLOCKED` theo các gate riêng: F3–F6/OPS-01, INT-01, SEC9C-22, owner UI/history/D1, publication.
