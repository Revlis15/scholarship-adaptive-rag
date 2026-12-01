# Bàn giao cho Codex: re-review độc lập lượt remediation cuối của Phase 9C

Bạn là reviewer độc lập. Mọi thay đổi và kết quả tự kiểm trong phạm vi này do một agent khác (Claude) thực hiện. Hãy tự kiểm lại; báo cáo của người thực hiện không phải là bằng chứng.

## Đầu vào

| Mục | Giá trị |
|---|---|
| Worktree | `D:\VSC\Đồ án 2026\ScholarLens-Dev`, branch `deploy/gcp-dev-v1.2` (local, chưa push) |
| Phạm vi code | `c64193f..ce1984b` (commit `bc57e84`, `5520112`, `ce1984b`); tài liệu ở commit ngay sau |
| Kết luận trước | `docs/review/SCHOLARLENS_PHASE9C_CODEX_REVIEW.md` (`CHANGES_REQUIRED`, C1–C7); workbook tab `85_Phase9C_Codex_Closure` (C1–C7, RLS-01, OPT-01/02, QA-01, GATE-01) |
| Báo cáo người thực hiện | `docs/review/SCHOLARLENS_PHASE9C_REMEDIATION_REPORT.md`, `docs/review/PHASE9C_REMEDIATION_TEST_RESULTS.json` |
| Evidence | `D:\VSC\ScholarLens-Archive\phase9c-remediation-ce1984b\` (perf, coverage, survey, inventory gói, gitleaks đã che, npm audit) |
| Acceptance cases | `fixtures/sanitized_synthetic/acceptance/ELT_SYNTHETIC_ACCEPTANCE_CASES.json`. File giữ từng dòng của jsonl trong handoff; test kiểm SHA-256 `b6ed1f25…` với `SHA256SUMS.txt` của handoff |

Ghi rõ commit bạn review. Worktree Dev có các file chưa track không thuộc candidate (`src/sarag/adapters/gold*.py`, `src/sarag/jobs/gold_pilot.py`, `tests/test_gold_*.py`, `tests/fixtures/`, `scripts/verify_gold_adapter.py`, `.serena/`), nên hãy review trong một worktree sạch:

```
git worktree add --detach <dir> ce1984b
uv sync --offline --frozen --all-extras
```

## Trọng tâm: đối chiếu từng điều kiện đóng của tab 85

1. **C1 identity:**
   - Có cách nào gắn nhãn synthetic cho bytes không phải fixture không (`synthetic_registry`, `verify_allowlist`, `PgRag._verify`)?
   - Index đã SEALED có còn bị đổi member, binding hay trạng thái không (trigger `0002`), kể cả bởi role `rag`?
   - Định dạng `<index_id>@<identity>` có bind đúng binding và member set không?
   - LEGACY có bị phục vụ hay append không?
2. **C6 lifecycle:**
   - Thứ tự `assert_active` trước mỗi lần đọc và trong commit, `LOCK … IN SHARE MODE`.
   - Floor epoch chỉ tăng; fail closed.
   - Quarantine khi bị thu hồi; hết hạn thì dừng mà không commit.
   - Khóa trùng hoặc alias.
   - Binding manifest, config và index.
   - Ký lại cùng phê duyệt → `REUSED`.
3. **C3 import:**
   - Có đường nào tra cache hoặc ghi dòng tài liệu trước khi digest và lineage được kiểm trên bytes vừa đọc không?
   - Artifact bị sửa có bị dùng lại không?
   - Chunk set có tách theo document và edition không?
   - Locator round trip (`rag.chunks.source_locators`).
   - Lần lượt 11 case.
   - Giới hạn của schema `synthetic-json-v1`.
4. **C2 replay:**
   - Thứ tự verify → digest → validate → consume → retrieval.
   - Nhiều instance, restart, chạy đồng thời.
   - Quyền của role `replay`.
   - BFF settle một lần, không còn reservation treo (`dispatch.mjs` không đổi; mã 409 được map về `PROVIDER_AUTH`).
5. **C4 thu hồi khi đang chạy:**
   - Ngữ nghĩa 4 điểm quyết định, cách invalidate cache theo generation, title chỉ trong index.
   - Lọc history có `sources`.
   - Rủi ro còn lại đã ghi trong báo cáo.
6. **C5 egress:**
   - Adapter REST Gemini (header khóa, không theo redirect, giới hạn kích thước, timeout).
   - Allowlist đích của Python và BFF; helper metadata.
   - Phê duyệt và ngân sách embedding từ xa.
   - Không còn đường gọi mạng nào khác: tìm `fetch(` trong `web/lib` và `web/app`.
7. **C7:** route, client, controller, Chat.tsx; mở lại history; survey tính kết quả theo JSON.
8. **RLS-01:** gate publication chế độ deploy cho `-IncludeHustSnapshot`; `check_package.py` (inventory dương, binary, lockfile, PII). Hai gói từ cùng commit.
9. **OPT-01/02, QA-01:** số câu SQL, đồ thị import, coverage theo module (xem báo cáo). Xác nhận không thêm framework, service hay cache.
10. **SEC9C-00…22:** đối chiếu bảng trạng thái trong báo cáo với mã và test.

## Lệnh kiểm

```powershell
docker run -d --name <tên> -e POSTGRES_PASSWORD=<ngẫu nhiên> -p 127.0.0.1:<port>:5432 pgvector/pgvector:pg17
$env:SARAG_TEST_RAG_ADMIN_URL = "postgresql://postgres:<pw>@127.0.0.1:<port>/postgres"
$env:SARAG_TEST_PG_ADMIN_URL = $env:SARAG_TEST_RAG_ADMIN_URL
.venv\Scripts\python -m pytest -q                       # người thực hiện: 572 pass (Dev: bỏ qua 2 file gold chưa track)
.venv\Scripts\python -m ruff check src tests scripts; .venv\Scripts\python -m ruff format --check src tests scripts; .venv\Scripts\python -m mypy
.venv\Scripts\python scripts\check_repo_hygiene.py
cd web; npm ci; npm test; npm run test:e2e; npx tsc --noEmit; npm run build   # 226 / 58
.\scripts\release\make-submission.ps1 -Commit ce1984b -Out <thư mục rỗng>      # chạy 2 lần, so SHA256SUMS.txt
```

**UI survey:**
- Lệnh: `node web/tests/ui-survey.mjs <dir có puppeteer và axe-core> <base> <out> <label>`, chạy trên bản build synthetic.
- Cách người thực hiện chạy: build từ gói thử với `SARAG_CONTENT_PROFILE=dev-synthetic` và `CHAT_PROVIDER=synthetic-double`, DB test đã migrate web; chi tiết trong `survey.sh` ở thư mục evidence.
- Exit code khác 0 nếu JSON có lỗi.

**Perf:** chạy `perf.py <tree> <pg admin url> <out>` (thư mục evidence; cần biến `TMP_PERF`) trên cả `c64193f` và `ce1984b`.

## Giới hạn

- Không sửa code, không commit code, không push, không deploy, không sửa GCP hay IAM.
- Không gọi Gemini/OpenAI thật; không chạy embedding từ xa, ELT trên corpus thật hay đánh giá.
- Không đụng corpus, RAW, Golden, Ground Truth, QREL hay snapshot; manifest HUST giữ PENDING.
- Không đọc hay sao chép `web/.env.local` hay bất kỳ file secret nào.
- Không sinh Submission chính thức. `ScholarLens-Submission` (`ed3f4fb`) vẫn là **SUPERSEDED — DO NOT DISTRIBUTE**.

## Deliverable

- `docs/review/SCHOLARLENS_PHASE9C_CODEX_REREVIEW.md`. Mỗi finding còn mở cần có: mức độ, file và dòng, bằng chứng, cách tái hiện, điều kiện đóng.
- Kết luận `PASS`, `PASS_WITH_LIMITATIONS` hoặc `CHANGES_REQUIRED`. Theo yêu cầu của owner, đây là lượt remediation cuối: chỉ yêu cầu sửa tiếp khi vấn đề có ảnh hưởng thực tế.
- Liệt kê riêng các gate chưa xác minh được (SEC9C-22, OAuth thật, model thật, cloud).
