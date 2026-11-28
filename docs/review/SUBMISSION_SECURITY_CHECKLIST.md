# ScholarLens · Submission security checklist

28/11/2026 · Gói thử sinh từ `0ba3d59` bằng `scripts/release/make-submission.ps1`, không dùng `-IncludeHustSnapshot`. Gói nằm trong thư mục tạm ngoài workspace. Không sinh bản chính thức.

| # | Kiểm tra | Kết quả | Bằng chứng |
|---|---|---|---|
| 1 | Không có `web/content/hust_r3` | ✅ | `find` không thấy đường dẫn nào |
| 2 | Không có manifest công bố HUST (`web/publication/PUBLICATION_MANIFEST.json`) | ✅ | Chỉ còn `web/publication/dev_synthetic/PUBLICATION_MANIFEST.json` |
| 3 | Không có `.env`, `.env.local`, `.env.*` (trừ `.env.example`) | ✅ | Chỉ có `./.env.example` và `./web/.env.example` |
| 4 | Không có `scripts/gcp/config.local.ps1` | ✅ | File git-ignored, không có trong `git archive`; script còn kiểm thêm theo tên |
| 5 | Không có client secret JSON, file API key, `.pem`/`.key`/`.p12`/`.pfx`, `token.json`, `credentials.json` | ✅ | `find` không thấy |
| 6 | Không có file untracked hay ignored | ✅ | Nguồn duy nhất là `git archive 0ba3d59` |
| 7 | Không có `docs/review` (báo cáo nội bộ, evidence) | ✅ | Bị xóa, có ghi trong `RELEASE.json.transformations` |
| 8 | Không có mẫu credential (AIza, GOCSPX, sk-, ya29, private key, OAuth client ID) | ✅ | Script quét và dừng nếu thấy; review quét lại bằng regex |
| 9 | Không có email cá nhân | ✅ | Chỉ còn email fixture: `@example.*`, `someone@hust.edu.vn` (test), `a@b.example`. Luật tự động chỉ bắt Gmail (G-01) |
| 10 | Không có số project, OAuth client ID, giá trị trong `config.local.ps1` | ✅ | Kiểm dư lượng theo giá trị thật trên máy này: 0 |
| 11 | Không có đường dẫn máy local (`D:\VSC\…`, `C:\Users\…`, `/c/Users/…`) | ✅ | 0 kết quả. `docs/decisions` dùng `<workspace>` |
| 12 | Project ID `scholarlens-dev` | ⚠️ còn | 4 lần trong runbook, 3 lần trong test. Đây là tên, không phải secret; owner quyết định có thay hay không |
| 13 | Hồ sơ synthetic không build được bản triển khai | ✅ | Bị từ chối với `NETLIFY`, `CONTEXT`, `DEPLOY_ID`, `DEPLOY_URL`, `SITE_ID`, `SARAG_DEPLOY_CONTEXT` |
| 14 | Build HUST mặc định trong gói fail-closed | ✅ | `npm run build` lỗi `ENOENT` (thiếu snapshot); Dockerfile theo đường `hust` lỗi `tsc` |
| 15 | Script GCP trong gói không chạy được khi chưa cấu hình | ✅ | `SL_GCP_ACCOUNT is not set …` |
| 16 | Dev vẫn chạy test HUST | ✅ | Dev: 10 test `@needs_hust` pass; web unit 200 pass; e2e 57 pass |
| 17 | Checksum và lineage | ✅ | `SHA256SUMS.txt` 287 dòng, 0 lệch. `RELEASE.json` có commit, tree nguồn, hồ sơ nội dung, các biến đổi |
| 18 | Tái lập | ✅ | Hai lần sinh từ `0ba3d59` cho `SHA256SUMS.txt` giống hệt: `06ca5f37c76086092b03470226a4d7c83f1bd0ccb1ea35df52ceeb7a0e2fd585`. Chỉ `RELEASE.json.generated` khác nhau |
| 19 | Gói chạy được trong môi trường sạch | ✅ | `uv sync`; pytest 424 pass, 19 skip; ruff, mypy sạch; `npm ci`; `test:fixture` 152 pass, 7 skip; `tsc`; build synthetic đạt |
| 20 | Bản cũ `ScholarLens-Submission` (`ed3f4fb`) | ⛔ **SUPERSEDED — DO NOT DISTRIBUTE** | Còn `web/content/hust_r3`; 2 script GCP có email vận hành. Review không sửa thư mục này |

## Điều kiện để sinh bản chính thức

1. Sửa F-01 (câu chữ "Chương trình tham chiếu", owner đề xuất). Tốt nhất sửa luôn F-02 (ràng buộc câu chữ quyền riêng tư với provider thật).
2. Owner nghiệm thu UI.
3. Reviewer độc lập (không phải agent đã triển khai) xác nhận kết quả.
4. Đổi tên hoặc lưu trữ thư mục `ScholarLens-Submission` cũ (script từ chối thư mục đích không trống), rồi chạy lệnh sau:

   ```powershell
   pwsh -NoProfile -File scripts/release/make-submission.ps1 -Commit <commit đã nghiệm thu> -Out 'D:\VSC\Đồ án 2026\ScholarLens-Submission'
   ```

   Không dùng `-IncludeHustSnapshot` khi manifest HUST còn PENDING.
5. Sau khi sinh: chạy lại các kiểm tra 1–19 trên bản chính thức.
