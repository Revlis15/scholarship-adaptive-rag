# ScholarLens UI/UX v1.1 — Pre-commit preparation

**Trạng thái: OWNER_APPROVED_STAGED_GATES_PASSED_PENDING_LOCAL_COMMIT.** Owner đã xác nhận ngày 06/11/2026: chấp thuận local UI với limitations, selective staging và một local commit đúng 15 file sau staged gates. Quyết định `UI-V1.1-LOCAL-ACCEPTANCE` đã là `OWNER_APPROVED`. Push/merge/deploy/production release vẫn NOT_GRANTED. Đã stage đúng 15 file và chạy các gate lần đầu; tại thời điểm ghi hồ sơ này commit chưa xảy ra.

## 1. Candidate và kết quả chuẩn bị

Branch `feat/staging-app`, HEAD `9363329dce44dca148ad8ec430beab23854e9109`; tracked diff SHA-256 `aaa5fc58f728526319f30d58f9cd7f76d4249e082447ac335e42528ecb29713d`; file matrix untracked SHA-256 `0f9d195c4276ce6f2d8f279fe2b73b7bf290ec2e64ac1490cbb7af3f2b5afd02`.

Đối chiếu raw bytes và Git blob của cả 10 file với evidence nghiệm thu không có mismatch; snapshot và protected paths không đổi. Index rỗng ở preflight, sau selective staging có đúng 15 file. Các check của lần chuẩn bị (`git diff --check`, metadata/worktree hygiene, integrity evidence) được giữ riêng với staged gates hiện tại.

Không chạy lại toàn bộ build/browser/Python: nghiệm thu đã PASS trên đúng source/test và lockfile hiện tại; kết quả được gắn bằng identity/hash, không nhận lại lời tác giả làm bằng chứng. Giữ 91 unit, 23 E2E, build/typecheck, 34 acceptance, 43 corrective, 392 Python và security/data checks của nghiệm thu độc lập. Nếu bytes hoặc dependency thay đổi sau đây, kiểm theo delta; không tự coi kết quả cũ còn áp dụng.

`source_manifest.json` giữ nguyên SHA-256 và expected Git blob của 10 file, `recommendedCommitPaths` nay gồm đúng 15 đường dẫn owner đã cho phép. `preparation_checks.json` phân biệt checks của lần chuẩn bị, approval mới, preflight hiện tại và staged checks thực sự đã chạy. `artifact_inventory.csv` là inventory local, không thuộc allowlist.

## 2. Đúng 10 file source/test bắt buộc

```text
web/app/globals.css
web/app/r3/App.tsx
web/app/r3/Chat.tsx
web/app/r3/Dialogs.tsx
web/app/r3/Learner.tsx
web/app/r3/controller.ts
web/lib/r3/model.ts
web/tests/r3-tables.test.mjs
web/tests/r3.browser.mjs
web/tests/classifier-audit-cases.mjs
```

`r3-tables.test.mjs:168` import trực tiếp `./classifier-audit-cases.mjs`; `npm test` hiện chạy r3-tables. Matrix không cần dependency npm mới nhưng bắt buộc tồn tại trong checkout commit. `audit_compare.mjs` cũng sử dụng các exports của matrix để tái lập audit. Không bỏ file thứ 10 vì nó đang untracked.

## 3. Gói selective commit owner đã duyệt: 15 file

Gồm 10 source/test trên, **4 file hồ sơ** và **1 báo cáo nghiệm thu độc lập**:

```text
docs/decisions/UI_V1_1_OWNER_ACCEPTANCE.md
docs/review/UI_V1_1_PRECOMMIT_CHECKLIST.md
docs/review/ui_v1_1_precommit/source_manifest.json
docs/review/ui_v1_1_precommit/preparation_checks.json
docs/review/CODEX_UI_V1_1_FINAL_ACCEPTANCE_VERIFICATION.md
```

Approval nguyên văn đã được ghi vào decision. Báo cáo nghiệm thu được đưa vào commit với SHA-256 `e1be6b7c4aa019d01811a4ddf0c81756327192c1a39d0166c8767204d756231a`, không chỉnh nội dung. Source identity giữ nguyên; cập nhật hồ sơ/check results không thay candidate ứng dụng. Manifest không tự hash chính nó; commit SHA thực tế chỉ được báo sau khi commit xảy ra, không tự amend để ghi SHA vào chính commit đó.

Danh sách chính xác 15 đường dẫn đã được owner cho phép; không thêm file thứ 16. Không hỏi lại quyền đã được cấp, không tự mở rộng sang report/evidence khác.

### Phân loại artifact ngoài gói mặc định

| Nhóm | Xử lý đề xuất |
|---|---|
| Final acceptance report | Được owner chỉ định trong 15 file, đưa vào commit nguyên byte |
| `codex_ui_v1_1_acceptance_evidence/` | Giữ nguyên local, không stage JSON/ảnh/scripts/manifest evidence vào commit này |
| Báo cáo implementation/corrective/F-07/F-08 và evidence tác giả | Giữ audit trail; không phải runtime/test dependency, không tự stage cả thư mục |
| Các review/evidence Codex vòng trước | Lịch sử đóng findings, giữ nguyên; không tự đưa tất cả vào commit cuối |
| ZIP review/signoff/staging/bundle R3 ở gốc và `ui_v1_1_evidence.zip` | Loại khỏi gói UI mặc định; không giải nén rồi stage, không xóa hoặc ghi đè |
| `artifact_inventory.csv` | Inventory local, không thuộc 15 đường dẫn đã duyệt |

Gói đã duyệt có báo cáo nghiệm thu nhưng **không phải archive đầy đủ của evidence**. Một số liên kết evidence trong báo cáo vẫn trỏ artifact local ngoài commit; không sửa báo cáo đã pin hash để thay liên kết. Lưu evidence đầy đủ hoặc commit audit khác cần quyền riêng, không thực hiện trong lượt này.

Local Git hook `C:/Users/admin/.codex/git-hooks/pre-commit` quét added lines cho credential patterns. Không tắt hoặc bypass hook. Các script evidence cũ có credential giả cố định cho test và có thể bị pattern checker gắn cờ khi được thêm như file mới; vì vậy không tự gom scripts evidence vào gói source. Nếu hook chặn một tập audit đã được owner chọn, phân loại/chuẩn bị artifact an toàn riêng thay vì vô hiệu hóa hook hoặc sửa source/test đã nghiệm thu.

## 4. Checklist hiện tại và sau owner approval

### Đã kiểm ở bước chuẩn bị

- [x] Branch/HEAD và tracked diff hash khớp nghiệm thu.
- [x] Cả 10 file source/test khớp SHA; matrix có đủ 40 cases và exports cần thiết.
- [x] Acceptance evidence manifest và báo cáo được đối chiếu hash.
- [x] Snapshot/data policy và protected paths không đổi; fresh metadata và worktree hygiene gate qua.
- [x] Lần chuẩn bị trước không stage; preflight lượt commit này bắt đầu với index rỗng.
- [x] Kiểm whitespace và LF attributes; expected Git blobs được tính read-only, không ghi index/object bằng `hash-object -w`.
- [x] Các kết quả nghiệm thu/build/security đã có được ràng buộc với bytes hiện tại.
- [x] Phân loại artifact hiện có; các file ngoài allowlist không được tự động stage.
- [x] Owner xác nhận local acceptance, limitations và đúng 15 đường dẫn ngày 06/11/2026.
- [x] Owner cho phép selective staging và một local commit sau staged gates; không cho phép push/merge/deploy.

### Chỉ thực hiện sau khi có quyền staging/commit

1. Kiểm lại HEAD và raw source SHA trong manifest. Nếu khác, dừng và xác định delta; không tự apply acceptance cũ.
2. Ghi owner confirmation thật vào decision; giữ nguyên phạm vi dữ liệu/API và limitations. Không dùng sự tồn tại của file để giả approval.
3. Stage đúng danh sách đã được owner chọn bằng đường dẫn file cụ thể; không `git add -A`, `git add .` hoặc stage nguyên thư mục.
4. Kiểm staged paths khớp allowlist; 10 Git blob source/test khớp manifest; source không còn unstaged delta và không thiếu matrix.
5. Đọc `git diff --cached`, `--stat`, `--name-status`, `--check`; xác nhận không có secret, corpus, metadata hoặc artifact ngoài phạm vi.
6. Chạy gate index `scripts/check_repo_hygiene.py` không có `--r3-worktree`, vì gate worktree không chứng minh index tương lai. Kiểm lại metadata gate. Git pre-commit hook và CI phải được giữ nguyên, không bypass.
7. Dùng build/typecheck/unit/E2E đã nghiệm thu nếu 10 file/base/lockfile không đổi. Nếu chính sách CI yêu cầu chạy lại, dùng checkout/bản sao sạch của **tập staged** không chứa `.env.local`; đừng build bản working tree có thay đổi ngoài staged rồi coi là kiểm staged. Browser nghiệm thu không cần chạy lại chỉ vì cập nhật hồ sơ owner.
8. Chỉ commit khi staged checks qua và quyền commit còn đúng phạm vi. Sau đó đọc `git show --stat --oneline HEAD` và status để bảo đảm không mất công việc còn lại; không push/merge/deploy nếu chưa được phép riêng.

Các ô kiểm bước chuẩn bị ở trên là lịch sử lần chuẩn bị, không phải xác nhận staged index của lần commit này. Kết quả staged thực tế được ghi riêng trong `preparation_checks.json` sau khi chạy. Hook lúc commit và post-commit verification chưa xảy ra thì vẫn NOT_RUN; CI remote không được khởi chạy vì không có quyền push.

### Staged checks thực sự đã chạy trước khi ghi hồ sơ này

- [x] Selective stage đúng 15 paths; không có file thứ 16, không thiếu matrix test.
- [x] 10 staged source/test raw SHA và Git blob khớp manifest; báo cáo nghiệm thu giữ nguyên SHA; không có unstaged source delta.
- [x] `git diff --cached --name-status`, `--stat`, `--check` và full `git diff --cached`: exit 0; staged contents được kiểm theo source/report identity và đọc trực tiếp hồ sơ kiểm soát.
- [x] **Index hygiene** không dùng `--r3-worktree`: 196 tracked files, 0 problem(s), exit 0.
- [x] Metadata gate: snapshot đã pin, 0 problem(s), exit 0.
- [x] Gitleaks 8.24.3 `git --pre-commit --staged --redact=100`: no leaks found, exit 0; không thay ignore/rules.
- [x] `git hook run pre-commit` qua Git: exit 0, không bypass. Commit thật vẫn phải chạy hook bình thường.
- [x] 356 artifact untracked ngoài allowlist giữ nguyên hash; mọi file untracked ban đầu vẫn tồn tại.
- [ ] Restage đúng ba hồ sơ vừa ghi kết quả và chạy lại các staged checks chịu ảnh hưởng trước commit. Kết quả recheck cuối được lưu trong execution transcript ngoài tree để không tạo vòng tự tham chiếu.
- [ ] `git commit` thật, hook lúc commit và post-commit verification: chưa xảy ra tại thời điểm ghi snapshot hồ sơ này; kết quả phải được báo sau thực thi, không tự amend để chèn SHA vào chính commit.

## 5. Quy trình đã được cho phép

Chạy từ worktree theo quyền owner đã cấp. `$stagePaths` lấy đúng **15 file cụ thể**, không có wildcard/thư mục.

```powershell
$manifest = Get-Content -LiteralPath 'docs/review/ui_v1_1_precommit/source_manifest.json' -Raw | ConvertFrom-Json
if ((git branch --show-current) -ne $manifest.branch) { throw 'Branch mismatch' }
if ((git rev-parse HEAD) -ne $manifest.baseHead) { throw 'HEAD mismatch' }
foreach ($file in $manifest.sourceFiles) {
    $rawHash = (Get-FileHash -LiteralPath $file.path -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($rawHash -ne $file.sha256) { throw "Source changed: $($file.path)" }
}
$stagePaths = @($manifest.recommendedCommitPaths)
if ($stagePaths.Count -ne 15) { throw 'Approved allowlist mismatch' }
git add -- $stagePaths
if ($LASTEXITCODE -ne 0) { throw 'Selective staging failed' }
$stagedPaths = @(git diff --cached --name-only)
if (Compare-Object ($stagePaths | Sort-Object) ($stagedPaths | Sort-Object)) { throw 'Staged path mismatch' }
foreach ($file in $manifest.sourceFiles) {
    $blob = git rev-parse (':' + $file.path)
    if ($blob -ne $file.expectedGitBlob) { throw "Staged source differs: $($file.path)" }
}
git diff --cached --name-status
git diff --cached --stat
git diff --cached --check
git diff --cached
.venv/Scripts/python.exe scripts/check_repo_hygiene.py
node web/scripts/check-r3-metadata.mjs
# Sau khi từng lệnh kiểm tra thành công và staged contents đã được duyệt:
git commit -m "feat(web): simplify ScholarLens explore and chat UI v1.1"
```

Mỗi check/gate phải trả exit code 0; phải đọc toàn bộ staged patch và kiểm path/blob trước commit. Chạy cả Gitleaks staged scan và để pre-commit hook chạy bình thường; không `--no-verify`, không thay cấu hình ignore/gate. Nếu một check bắt buộc thất bại, dừng và báo cáo. Nếu sửa hồ sơ sau staged checks, restage riêng file đó và chạy lại checks chịu ảnh hưởng. Không có quyền đổi allowlist hoặc lệnh push.

## 6. Rủi ro còn mở

49 axe incomplete vẫn UNRESOLVED; AC-13 vẫn BLOCKED; không dấu/đa intent/câu mơ hồ là limitations; thiết bị thật, OAuth thật, screen reader, native zoom 200% vẫn NOT_RUN. Không có WCAG compliance hoặc production readiness claim.

Rủi ro pre-commit cụ thể: bỏ sót test untracked; stage nhầm artifact lịch sử; dùng tracked diff hash để so cả staged docs; hook/CI chưa chạy; evidence đầy đủ vẫn local. Approval UI mới đã có căn cứ hội thoại riêng, không thay approval metadata HUST. Giữ dependency manifest, allowlist, staged checkpoints và toàn bộ artifact local; không cần tái nghiệm thu UI khi candidate bytes không đổi.
