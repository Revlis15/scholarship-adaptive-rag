# Bàn giao cho Codex: re-review có trọng tâm ingestion run binding (Phase 9C, vòng 6)

> **Đã hoàn tất (07/12/2026).** Codex đã review vòng 6 (mục "Vòng 6" của `SCHOLARLENS_PHASE9C_FOCUSED_CODEX_REVIEW.md`): local codebase **`PASS_WITH_LIMITATIONS`**, F1-D **`CLOSED`**, F2 **`CLOSED`**, real corpus integration và deployment **`BLOCKED`**. Baseline code local được chấp nhận là `e50dce2`. Phase 9C kết thúc ở trạng thái `PHASE9C_LOCAL_ACCEPTED_WITH_LIMITATIONS`. Không còn re-review nào mở. Tóm tắt kết luận, evidence độc lập/kế thừa và OPS-01 hợp nhất: mục "Đóng Phase 9C" của `SCHOLARLENS_PHASE9C_FOCUSED_CLOSURE.md`. Việc tiếp theo: mục "Phase 9C: đóng local và bàn giao" của `SCHOLARLENS_RELEASE_READINESS_CHECKPOINT.md`. Phần dưới giữ nguyên làm hồ sơ.

Bạn là reviewer độc lập. Thay đổi và các kết quả tự kiểm do một agent khác (Claude) thực hiện. Hãy tự kiểm lại.

| Mục | Giá trị |
|---|---|
| Worktree | `D:\VSC\Đồ án 2026\ScholarLens-Dev`, branch `deploy/gcp-dev-v1.2` (local) |
| Phạm vi | **`22737ff..e50dce2`**; tài liệu ở commit ngay sau. Các vòng trước đã có kết luận của bạn. F2 đã **CLOSED**; exact object key đã đạt ở vòng 5 |
| Yêu cầu | Mục "Vòng 5" trong `docs/review/SCHOLARLENS_PHASE9C_FOCUSED_CODEX_REVIEW.md`: "Finding còn mở — F1-D, ràng buộc run khi seal" (Medium); checklist tab `87_Phase9C_Focused_Closure` |
| Báo cáo người thực hiện | `docs/review/SCHOLARLENS_PHASE9C_FOCUSED_CLOSURE.md`, mục "Vòng 6": nguyên nhân, bảng đối chiếu contract, tái hiện, thay đổi source, quyền DB, test, hồi quy, OPS-01 bổ sung; rủi ro còn lại ở mục chung |
| Evidence | `D:\VSC\ScholarLens-Archive\phase9c-runbinding-e50dce2\`. `run6.ps1 -Tree <dir> -Label <tên>` chạy `test_repro_r6.py`; `runpg.ps1 -Tree <dir> -Label <tên> [-File <test>]` chạy 11 case sanitized, đo thời gian seal (`test_seal_timing6.py`) hoặc probe quyền (`test_priv_r6.py`). Cần `pgpw.txt` của một PostgreSQL tạm (cổng 55441) đặt ở thư mục cha của `repro\`; xem đầu script |

Chỉ cần xác minh ràng buộc ingestion run, tính đầy đủ của contract seal và các hồi quy liên quan trực tiếp. F3–F6/OPS-01, INT-01 và SEC9C-22 vẫn là gate riêng; người thực hiện không đánh dấu chúng là đạt. Hãy review trong worktree sạch (`git worktree add --detach <dir> e50dce2`), vì Dev có file chưa track của phiên khác.

## Trọng tâm

1. **Contract run khi seal** (`0008_seal_run_binding.sql`):
   - **`rag.approved_run_root(a, p_run)`:** trả root chỉ khi run tồn tại, `index_id = a.index_id`, `manifest_sha256` và `pipeline_config_hash` bằng binding của approval, `manifest_uri` là `<root>/<manifest_key đã ký>` với root hợp lệ (`rag.store_root`, `0007`), và run đang `RUNNING`, chưa có `finished_at`. Mọi trường hợp khác trả NULL.
   - **`rag.seal_index`:** trong nhánh `BUILDING`, sau binding và cửa sổ hiệu lực, có trả `DENY_APPROVAL_RUN` cho **mọi** tập member, kể cả tập rỗng, không? Member có được định vị dưới root của chính run đó không?
   - **Tính đầy đủ:** bảng đối chiếu trong mục "Vòng 6" có bỏ sót trường nào của chuỗi signed approval → verified approval → run → index → membership → seal mà seal dùng nhưng chưa kiểm không?
2. **Khóa và transaction:**
   - Run có bị khóa `FOR SHARE` ngay sau `lock_index_for_seal` và trước bước kiểm revocation, cửa sổ hiệu lực và binding không?
   - Một writer của row run có phải chờ seal không, và seal có thấy giá trị đã commit sau khi chờ không?
   - Mọi ca từ chối có để index ở `BUILDING`, không membership, không digest không?
3. **Bất biến của run** (trigger `rag.ingestion_runs_lifecycle`):
   - Run mới phải `RUNNING`.
   - Định danh không đổi: `run_id`, `started_at`, `manifest_uri`, `manifest_sha256`, `pipeline_config_hash`, `index_id`.
   - Run kết thúc đúng một lần, rồi không đổi nữa.
   - Xóa run mà ledger đã seal tham chiếu bị từ chối (qua `index_members_frozen` của `0003`).
   - Có đủ để ELT không vô hiệu hóa được binding, trước, trong và sau seal không?
4. **Phạm vi tin cậy:**
   - Row run do ELT ghi: DB so giá trị, không chứng minh ELT đã thật sự chạy run đó. Tác dụng của cấu hình được kiểm ở index và member (F5).
   - Run `RUNNING` còn sót từ job bị ngắt vẫn dùng được cho chính index đó.
   - Index rỗng không có row member nên ledger không ghi run.
   - Giới hạn local store root vẫn thuộc OPS-01.
   - Các giới hạn này có chấp nhận được trong local scope không?
5. **Hồi quy:**
   - exact object key (hai test vòng 5; ca manifest dưới prefix trên store local giờ trả `DENY_APPROVAL_SCOPE`, các run không hợp lệ khác trả `DENY_APPROVAL_RUN`);
   - authority độc lập, binding authoritative, ma trận quyền DB;
   - membership bất biến và content digest; expiry, revocation, locking, rollback;
   - F2; parity, số câu SQL và model call; 11 case sanitized;
   - retry của job (run mới, rồi `REUSED`);
   - các test cũ gọi seal trực tiếp, nay truyền một run mới của job (`_rerun`).

## Lệnh

```powershell
docker run -d --name <tên> -e POSTGRES_PASSWORD=<ngẫu nhiên> -p 127.0.0.1:<port>:5432 pgvector/pgvector:pg17
$env:SARAG_TEST_RAG_ADMIN_URL = "postgresql://postgres:<pw>@127.0.0.1:<port>/postgres"; $env:SARAG_TEST_PG_ADMIN_URL = $env:SARAG_TEST_RAG_ADMIN_URL
.venv\Scripts\python -m pytest -q tests\test_phase9c_focused.py      # 47
.venv\Scripts\python -m pytest -q -k "running_run or identity_and_finishes or holds_the_run or retry_seals" tests\test_phase9c_focused.py   # 4 test mới
.venv\Scripts\python -m pytest -q                                     # người thực hiện: 619 (Dev, bỏ qua 2 file gold chưa track)
.venv\Scripts\python -m ruff check src tests scripts; .venv\Scripts\python -m mypy; .venv\Scripts\python scripts\check_repo_hygiene.py
cd web; npm ci; npm test; npm run test:e2e; npx tsc --noEmit; npm run build   # 238 / 63 (có SARAG_TEST_PG_ADMIN_URL); Web không đổi
```

Để thấy các test mới phát hiện lỗi trên baseline, đặt `PYTHONPATH=<worktree 5506d65>\src` rồi chạy 4 test đó. Ba test phòng thủ fail; test retry đạt trên cả hai tree vì nó là test hồi quy.

Các file gold chưa track của workstream dataset (`tests/test_gold_*.py`) không thuộc suite tracked. Vòng này không sửa chúng.

## Giới hạn

- Không sửa hay commit code, không push, không deploy, không sửa GCP hay IAM.
- Không gọi LLM thật, không dùng embedding từ xa, không chạy ELT trên corpus thật hay đánh giá retrieval.
- Không đụng corpus, RAW, Golden, QREL, snapshot hay `web/.env.local`.
- Không sinh Submission chính thức. Không mở Phase 9D.

## Deliverable

- Bổ sung mục "Vòng 6" vào báo cáo hiện có của bạn, `docs/review/SCHOLARLENS_PHASE9C_FOCUSED_CODEX_REVIEW.md`, không tạo báo cáo mới.
- Kết luận `PASS`, `PASS_WITH_LIMITATIONS` hoặc `CHANGES_REQUIRED` cho **local scope** của F1-D.
- Nếu đạt: người thực hiện đề nghị **đóng F1-D và kết thúc Phase 9C trong phạm vi local**. Real corpus integration và deployment vẫn `BLOCKED` theo các gate riêng: F3–F6/OPS-01, INT-01, SEC9C-22, owner UI/history/D1, publication.
