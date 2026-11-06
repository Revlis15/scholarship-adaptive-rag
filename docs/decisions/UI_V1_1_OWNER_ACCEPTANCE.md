# ScholarLens UI/UX v1.1 — Owner acceptance

**Status: OWNER_APPROVED**

Ngày chuẩn bị và xác nhận: 06/11/2026. Người ghi nhận: Codex. Người xác nhận: **Owner — confirmation in ChatGPT conversation**. Không suy đoán danh tính khác ngoài căn cứ hội thoại.

Đây là ghi nhận owner approval thực tế trong hội thoại ngày 06/11/2026, thay thế trạng thái dự thảo trước đó. Quyền thao tác Git đến từ xác nhận owner bên dưới, không tự phát sinh từ verdict kỹ thuật `PASS_WITH_LIMITATIONS`.

## 1. Chấp thuận và phạm vi thao tác

Chấp thuận **local UI/UX ScholarLens v1.1 với các giới hạn bên dưới**, cho đúng source identity tại mục 2: hai khu vực chính Khám phá/Chat AI; hỗ trợ học bổng và chương trình trao đổi quốc tế dành cho sinh viên Đại học Bách khoa Hà Nội, đa quốc gia; giữ nguyên tên và thuật ngữ chính thức trong nguồn.

F-01 đến F-08 và hai va chạm classifier bổ sung đã được independent verification kết luận FIXED. Không có P1/P2 mới hoặc hồi quy security/data gate trong phạm vi nghiệm thu local.

Owner đã cho phép selective staging và **một local commit** trên `feat/staging-app`, sau khi tất cả staged gates đạt, đúng **15 file** trong `docs/review/ui_v1_1_precommit/source_manifest.json`: 10 source/test, 4 hồ sơ kiểm soát và báo cáo nghiệm thu độc lập cuối. Không bao gồm file thứ 16, push, merge, tạo pull request, deploy, Auto Publishing hoặc production release.

Căn cứ nguyên văn owner approval ngày 06/11/2026:

> Tôi phê duyệt ScholarLens UI/UX v1.1 ở phạm vi local với các limitation đã ghi nhận. Cho phép selective staging và local commit đúng 15 file (bao gồm báo cáo nghiệm thu độc lập cuối cùng), sau khi kiểm đầy đủ staged gates. Không cho phép push, merge hoặc deploy.

## 2. Candidate được ràng buộc

| Thuộc tính | Giá trị |
|---|---|
| Worktree | `D:\VSC\Đồ án 2026\scholarship-adaptive-rag-r3` |
| Branch | `feat/staging-app` |
| Base HEAD | `9363329dce44dca148ad8ec430beab23854e9109` |
| SHA-256 tracked working diff trước staging | `aaa5fc58f728526319f30d58f9cd7f76d4249e082447ac335e42528ecb29713d` |
| File test mới bắt buộc | `web/tests/classifier-audit-cases.mjs` |
| SHA-256 file test mới | `0f9d195c4276ce6f2d8f279fe2b73b7bf290ec2e64ac1490cbb7af3f2b5afd02` |
| Technical verdict | `PASS_WITH_LIMITATIONS` |
| Báo cáo nghiệm thu local | `docs/review/CODEX_UI_V1_1_FINAL_ACCEPTANCE_VERIFICATION.md` |
| SHA-256 báo cáo nghiệm thu | `e1be6b7c4aa019d01811a4ddf0c81756327192c1a39d0166c8767204d756231a` |

Manifest ghi SHA-256 raw bytes và expected Git blob cho từng source/test. Identity ứng dụng gồm HEAD + tracked diff + file test untracked; không chỉ riêng HEAD hoặc tracked diff. Hồ sơ owner/pre-commit được tạo sau nghiệm thu, không thay bytes source/test đã được kiểm.

Chỉ dùng tracked diff hash trên **trước staging**. Sau staging, tổng staged diff chứa thêm file mới và tài liệu nên không có cùng hash; phải đối chiếu staged path allowlist và Git blob từng source/test với manifest. `.gitattributes` quy định LF; không suy luận thay đổi source chỉ từ cách shell render diff.

## 3. Phạm vi dữ liệu và các quyết định được giữ nguyên

- Snapshot `HUST-R3-META-2.1.4`, digest `ec2f2f99e539e01e17d207a84f8e8d0301f7cc723f10d3fe088f56d66ec962fe`, giữ nguyên approval metadata hiện có trong `docs/decisions/R3_METADATA_EXCEPTION.md`. Không tái cấp hoặc mở rộng F-01 metadata.
- Chỉ metadata HUST đã được phép, trong repository và staging có đăng nhập/allowlist theo quyết định hiện hành. Không mở guest/public, thêm nguồn ngoài HUST hoặc chuyển sang UK-only.
- Google OAuth, invite allowlist, admin server projection, Origin/CSRF, CSP, withheld URL policy và admission/index/publish gates giữ nguyên.
- Backend vẫn synthetic/test doubles, chỉ nhận `{query}`. Programme/cycle scope ở client chưa tới retriever. E-citations backend và N-pointers metadata HUST là hai lớp riêng.
- Không thay backend, API, corpus, Gold/QREL, nghiên cứu/benchmark gates hoặc các quyết định V3.2 r3.1/r3.2 hiện có. Local UI acceptance không phải phê duyệt nghiên cứu, dữ liệu mới, merge hoặc phát hành.

## 4. Bằng chứng kỹ thuật đã có

Independent verification trên đúng candidate: 91/91 unit, typecheck và production build PASS; 23/23 E2E; R3 regression 82/82, integration 103/103; acceptance 34/34; corrective G2/G3/G4 43/43; Python 392 passed; metadata/security gates PASS. 243 request backend trong harness không có field ngoài `query`.

Kiểm riêng của reviewer: matrix 40 câu × 4 biến thể, 15 câu đối chứng mới và 138 lượt UI trên Ulsan/Porto/Osaka; nguồn eligibility/deadlines/process/documents được đối chiếu metadata. Một false negative của probe tín chỉ Ulsan đã được ghi rõ: coverage NOT_FOUND, không hiển thị N-pointer là đúng, không bịa nguồn để làm PASS.

Hồ sơ chuẩn bị xác minh lại identity, dependency test, manifest evidence, gate metadata và Git hygiene. Không chạy lại toàn bộ nghiệm thu UI vì source/test/base/snapshot không đổi. Kết quả chuẩn bị nằm ở `docs/review/ui_v1_1_precommit/preparation_checks.json`.

## 5. Giới hạn owner cần nhìn nhận khi quyết định

- Tiếng Việt không dấu chưa được classifier hỗ trợ đầy đủ; có thể không có N-pointer.
- Câu nhiều intent chỉ chọn một nhóm nguồn; câu mơ hồ không nhất thiết có một expected duy nhất. Heuristic không chứng minh hiểu mọi diễn đạt tiếng Việt.
- **49 axe incomplete: UNRESOLVED**; chưa đo contrast từng node. Không tuyên bố WCAG compliance.
- **AC-13: BLOCKED**, cần backend/model evaluation về “3 ý/ít nguồn”.
- **Thiết bị thật, OAuth thật, screen reader, native zoom 200%: NOT_RUN**; bàn phím ảo/safe area và staging/production thực chưa được xác minh trong nghiệm thu local.
- Lưu/lịch sử/checklist session-only. Không suy diễn tài trợ, điều kiện, hạn nộp hoặc quyền lợi từ tên chương trình; không coi metadata là bằng chứng backend đã truy xuất.

Các giới hạn này không chặn phạm vi nghiệm thu local đã nêu, nhưng không được diễn đạt thành production readiness hoặc cam kết sản phẩm vượt khả năng hiện có.

## 6. Quyết định owner được ghi nhận

Owner đã xác nhận local acceptance với các giới hạn, selective staging và một local commit đúng candidate/15 file sau staged gates. Không sửa approval metadata HUST đã có. Nếu một check hoặc hook bắt buộc thất bại, dừng và báo cáo, không bypass hoặc tự mở rộng quyền.

```text
Decision-ID: UI-V1.1-LOCAL-ACCEPTANCE
Status: OWNER_APPROVED
Technical-Verdict: PASS_WITH_LIMITATIONS
Owner-Confirmation: Owner — confirmation in ChatGPT conversation
Owner-Confirmed-On: 2026-11-06
Local-UI-Acceptance: APPROVED
Selective-Staging-Permission: APPROVED — exact 15-file allowlist
Local-Commit-Permission: APPROVED — one local commit after staged gates
Push-Permission: NOT_GRANTED
Merge-Permission: NOT_GRANTED
Deploy-Permission: NOT_GRANTED
Production-Release-Permission: NOT_GRANTED
```

Nếu source/test, base HEAD hoặc snapshot thay đổi, dừng và đối chiếu delta với nghiệm thu; không áp dụng chấp thuận cho bytes khác. Chỉ cập nhật trạng thái/căn cứ owner và hồ sơ chuẩn bị, khi source/test không đổi, không đòi nghiệm thu UI lại. Quyết định này không thay cơ chế gate metadata và không tự được máy xem như quyền thực hiện thao tác Git.
