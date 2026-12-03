# Bàn giao cho Codex: re-review có trọng tâm F1/F2 (Phase 9C, vòng 3)

Bạn là reviewer độc lập. Thay đổi và các kết quả tự kiểm do một agent khác (Claude) thực hiện. Hãy tự kiểm lại.

| Mục | Giá trị |
|---|---|
| Worktree | `D:\VSC\Đồ án 2026\ScholarLens-Dev`, branch `deploy/gcp-dev-v1.2` (local) |
| Phạm vi | **`2681071..2dd8b0b`**; tài liệu ở commit ngay sau. Các vòng trước đã có kết luận của bạn |
| Yêu cầu | Mục "Vòng 2" trong `docs/review/SCHOLARLENS_PHASE9C_FOCUSED_CODEX_REVIEW.md` (F1-A authority, High; F2-C, Low); checklist tab `87_Phase9C_Focused_Closure` |
| Báo cáo người thực hiện | `docs/review/SCHOLARLENS_PHASE9C_FOCUSED_CLOSURE.md`, mục "Vòng 3" (ma trận quyền DB, yêu cầu vận hành OPS-01) |
| Evidence | `D:\VSC\ScholarLens-Archive\phase9c-authority-2dd8b0b\`. `run3.sh <tree> <baseline\|candidate>` chạy `test_repro_r3.py` và `probe_f2c.mjs` trên bất kỳ tree nào; cần `pgpw.txt` của một PostgreSQL tạm, xem đầu script |

Chỉ cần xác minh ba phần: approval authority, empty-evidence provenance và các hồi quy liên quan. F3–F6, INT-01 và SEC9C-22 vẫn là gate riêng; người thực hiện không đánh dấu chúng là đạt. Hãy review trong worktree sạch (`git worktree add --detach <dir> 2dd8b0b`), vì Dev có file chưa track của phiên khác.

## Trọng tâm

1. **F1-A: authority độc lập** (`0005_seal_approval_authority.sql`, `src/sarag/jobs/approve.py`, `sarag-job approve-seal`, `bootstrap_runtime_roles(approver_role=...)`).
   - **Đường seal của credential ELT:** còn đường nào seal mà không cần bản ghi của authority không? Xem grant, default privileges (trước và sau `0005`), sequence, membership, PUBLIC, các hàm SECURITY DEFINER và trigger.
   - **Ghi approval:** role ELT có tạo, sửa, giả mạo hay chuyển được bản ghi sang index khác không? `recorded_by` có bị ghi đè được không?
   - **Tính đầy đủ của authority:** có xác minh đủ chữ ký, trusted key, digest manifest, cấu hình, binding index, epoch, cửa sổ hiệu lực và revocation không?
   - **Kiểm khi seal:** đúng index, binding, allowlist và epoch; cửa sổ mở tại `clock_timestamp()` sau khi chờ khóa; phạm vi tài liệu (ID, digest, edition).
   - **Đặc quyền của approver:** chỉ đọc revocation và ghi thêm approvals, không gì khác.
   - **Ranh giới tin cậy:** owner key, credential approver và owner DB. Ranh giới này có chấp nhận được không?
2. **F2-C: provenance của tập rỗng.**
   - `index_ref` có mặt ở mọi kết quả RAG, kể cả ABSTAIN không có evidence.
   - `_fit_history`: `[]` không kèm index chỉ là câu trả lời direct; lượt có index phải khớp index đang phục vụ.
   - BFF: `verifiable`, `fitRagHistory`, `withholdRevoked` (batch rỗng cho mỗi index), `createProvenanceCheck`.
   - Phân biệt bốn loại: RAG rỗng hợp lệ, provenance thiếu hoặc sai, legacy, direct.
3. **Hồi quy:**
   - parity `27ec3aa7…`;
   - số câu SQL không đổi;
   - quyết định chung cho evidence và history; follow-up 7 nguồn; giới hạn UTF-8;
   - cách ly người dùng; ghi nhận provider; token budget và settlement;
   - 11 case sanitized, lúc này đã đi qua authority.
4. **Yêu cầu vận hành OPS-01:** xem mục "Yêu cầu vận hành" trong báo cáo. Script GCP chưa được sửa (gate F6).

## Lệnh

```powershell
docker run -d --name <tên> -e POSTGRES_PASSWORD=<ngẫu nhiên> -p 127.0.0.1:<port>:5432 pgvector/pgvector:pg17
$env:SARAG_TEST_RAG_ADMIN_URL = "postgresql://postgres:<pw>@127.0.0.1:<port>/postgres"; $env:SARAG_TEST_PG_ADMIN_URL = $env:SARAG_TEST_RAG_ADMIN_URL
.venv\Scripts\python -m pytest -q tests\test_phase9c_focused.py      # 34
.venv\Scripts\python -m pytest -q                                     # người thực hiện: 606 (Dev, bỏ qua 2 file gold chưa track)
.venv\Scripts\python -m ruff check src tests scripts; .venv\Scripts\python -m mypy; .venv\Scripts\python scripts\check_repo_hygiene.py
cd web; npm ci; npm test; npm run test:e2e; npx tsc --noEmit; npm run build   # 238 / 63 (có SARAG_TEST_PG_ADMIN_URL)
```

Các file gold chưa track của workstream dataset (`tests/test_gold_*.py`) import `elt_allowlist`; vòng này chỉ **thêm** hàm `approve`, không đổi API có sẵn.

## Giới hạn

- Không sửa hay commit code, không push, không deploy, không sửa GCP hay IAM.
- Không gọi LLM thật, không dùng embedding từ xa, không chạy ELT trên corpus thật hay đánh giá.
- Không đụng corpus, RAW, Golden, QREL, snapshot hay `web/.env.local`.
- Không sinh Submission chính thức.

## Deliverable

- Bổ sung mục "Vòng 3" vào báo cáo hiện có của bạn, `docs/review/SCHOLARLENS_PHASE9C_FOCUSED_CODEX_REVIEW.md`, không tạo báo cáo mới.
- Kết luận `PASS`, `PASS_WITH_LIMITATIONS` hoặc `CHANGES_REQUIRED` cho **local scope** của F1 và F2.
- Ghi riêng các gate còn mở: F3–F6/OPS-01, INT-01, SEC9C-22.
