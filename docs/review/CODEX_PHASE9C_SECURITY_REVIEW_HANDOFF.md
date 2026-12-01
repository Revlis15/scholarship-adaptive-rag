# Bàn giao cho Codex: review độc lập Phase 9C (Security & AI Safety)

Bạn là reviewer độc lập. Mọi thay đổi trong phạm vi này, kể cả các kết quả tự kiểm, đều do một agent khác (Claude) thực hiện. Đừng coi kết luận của agent đó là bằng chứng: hãy tự kiểm lại.

## Đầu vào

| Mục | Giá trị |
|---|---|
| Worktree | `D:\VSC\Đồ án 2026\ScholarLens-Dev` (branch `deploy/gcp-dev-v1.2`, local, chưa push) |
| Phạm vi | `b33e422..c64193f` (code); tài liệu ở commit sau `c64193f` |
| Yêu cầu | Workbook "DATN 20261 - RAG Research & Decision Log", tab `83_Phase9C_Security_Plan` (SEC9C-00…22), `84_Phase9C_Security_Refs` |
| Spec ELT | `D:\VSC\Đồ án 2026\SCHOLARLENS_CODEX_HANDOFF_20261123\local_execution_20261123\dataset_final_acceptance\ELT_INTEGRATION_SPEC.md`, `ELT_SYNTHETIC_ACCEPTANCE_CASES.jsonl` (chỉ đọc) |
| Báo cáo của người thực hiện | `docs/review/SCHOLARLENS_PHASE9C_SECURITY_REPORT.md`, `docs/review/PHASE9C_SECURITY_TEST_RESULTS.json` |
| Evidence | `D:\VSC\ScholarLens-Archive\phase9c-security-c64193f\`: proof baseline/candidate, pip-audit, npm audit, gitleaks đã che giá trị |
| Phase 9B còn mở | `CODEX_PHASE9B_INDEPENDENT_REVIEW_HANDOFF.md` (`b5107bf..b33e422`) vẫn chưa được review; có thể gộp thành một vòng `b5107bf..c64193f` |

Trước khi review, xác minh HEAD và commit candidate, rồi ghi rõ commit mà bạn đã review.

**Lưu ý:** worktree Dev có các file chưa track không thuộc candidate (`src/sarag/adapters/gold*.py`, `tests/test_gold_adapter.py`, `tests/fixtures/`, `scripts/verify_gold_adapter.py`, `.serena/`). Hãy review trong một worktree sạch tại `c64193f`:

```
git worktree add --detach <dir> c64193f
uv sync --offline --frozen --all-extras
```

## Trọng tâm

1. **F9C-01, allowlist ELT** (`src/sarag/jobs/admission.py`, `src/sarag/jobs/elt.py`):
   - Có đường nào đọc bytes, tra cache parse, ghi dòng `rag.documents` hoặc ghi artifact trước khi `allowlist.check` đạt không?
   - Có thể giả chữ ký, dùng lại allowlist của cấu hình khác, đi đường vòng qua namespace hoặc fallback sang RAW không?
   - Đối chiếu với 11 case của `ELT_SYNTHETIC_ACCEPTANCE_CASES.jsonl`.
   - Thiết kế: khóa Ed25519 của owner, job chỉ giữ khóa công khai. Nhận xét tính phù hợp của epoch, thời hạn và cách thu hồi.
2. **F9C-02, F9C-07: thu hồi và ràng buộc index** (`src/sarag/storage/postgres.py` `PgIndexSearch.chunk`, `src/sarag/app/pg_rag.py`):
   - Còn đường nào khác (title cache, df/weights, dense, citation anchor) làm lộ tài liệu đã thu hồi hoặc thuộc cấu hình khác không?
   - Quy tắc nhận diện "synthetic" theo corpus label có đủ chặt không?
3. **Egress** (`src/sarag/adapters/egress.py`, `llm.py`, `pipeline/embedding.py`, `web/app/api/ask/route.ts`): redirect, kích thước, phê duyệt embedding từ xa, và mọi đường gọi mạng khác (`@google/genai` của BFF, `gcp-id-token`).
4. **Replay và giới hạn tài nguyên:**
   - `rid` chỉ dùng một lần (`auth.py`);
   - đọc body có giới hạn (`http.py`, `web/lib/server/body.mjs`);
   - không tính phí hai lần; không còn reservation hay lease mở.
5. **Prompt injection và output:**
   - đánh giá xem phân tách cấu trúc cộng các cổng tất định đã đủ cho phạm vi hiện tại chưa;
   - rủi ro R-04 (lịch sử khách do trình duyệt gửi);
   - render text phía UI.
6. **Ánh xạ SEC9C-00…22:** kiểm từng trạng thái `VERIFIED`, `PARTIAL` hoặc `BLOCKED` với mã và test. Xác minh ID ASVS 5.0.0 / AISVS 1.0 nếu bạn có nguồn (R-09).
7. **Quét secret** trên `b33e422..c64193f` và trên cây file tại candidate. Không in giá trị.

## Lệnh kiểm

```powershell
# PostgreSQL tạm trên loopback (không dùng DB GCP)
docker run -d --name <tên> -e POSTGRES_PASSWORD=<ngẫu nhiên> -p 127.0.0.1:<port>:5432 pgvector/pgvector:pg17
$env:SARAG_TEST_RAG_ADMIN_URL = "postgresql://postgres:<pw>@127.0.0.1:<port>/postgres"
$env:SARAG_TEST_PG_ADMIN_URL = $env:SARAG_TEST_RAG_ADMIN_URL
.venv\Scripts\python -m pytest -q            # kỳ vọng của người thực hiện: 505 pass, 0 skip
.venv\Scripts\python -m ruff check src tests scripts; .venv\Scripts\python -m ruff format --check src tests scripts; .venv\Scripts\python -m mypy
cd web; npm ci; npm test; npm run test:e2e; npx tsc --noEmit; npm run build
```

`D:\VSC\ScholarLens-Archive\phase9c-security-c64193f\proof_baseline.py <src> <pg admin url> <out>` tái hiện F9C-01…05 trên `b33e422` (worktree riêng) và trên candidate. Cần đặt biến `TMP_PROOF` trỏ tới một thư mục tạm.

## Giới hạn

- Không sửa code, không commit code, không push, không deploy, không sửa GCP hay IAM.
- Không gọi Gemini/OpenAI thật; không chạy embedding, ELT trên corpus thật hay đánh giá RAG.
- Không đụng vào corpus, RAW, Golden Dataset, QREL hay snapshot; manifest HUST giữ PENDING.
- Không đụng worktree `scholarship-adaptive-rag` (dataset) và `scholarship-adaptive-rag-r3` (D1).
- Không đọc, sao chép hay xóa `web/.env.local` hay bất kỳ file secret nào.
- Không sinh bản Submission chính thức. `ScholarLens-Submission` (`ed3f4fb`) vẫn là **SUPERSEDED — DO NOT DISTRIBUTE**.

## Deliverable

- `docs/review/SCHOLARLENS_PHASE9C_CODEX_SECURITY_REVIEW.md`: mỗi finding có mức độ, file và dòng, bằng chứng, ảnh hưởng, cách tái hiện, điều kiện đóng.
- Kết luận `PASS`, `PASS_WITH_LIMITATIONS` hoặc `CHANGES_REQUIRED`.
- Liệt kê riêng các gate không xác minh được (SEC9C-22, OAuth thật, model thật, cloud).
