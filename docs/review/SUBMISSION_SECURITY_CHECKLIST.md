# ScholarLens · Submission security checklist

28/11/2026 · Gói thử sinh từ **commit candidate `b33e422`** bằng `scripts/release/make-submission.ps1`, không dùng `-IncludeHustSnapshot`. Gói nằm trong thư mục tạm ngoài workspace. **Không sinh bản chính thức.** Các kiểm tra do agent triển khai thực hiện; reviewer độc lập cần xác nhận lại.

| # | Kiểm tra | Kết quả | Bằng chứng |
|---|---|---|---|
| 1 | Không có `web/content/hust_r3` | ✅ | `web/content` chỉ có `dev_synthetic` |
| 2 | Không có manifest công bố HUST | ✅ | `web/publication` chỉ có `dev_synthetic` |
| 3 | Không có `.env`, `.env.local`, `.env.*` (trừ `.env.example`) | ✅ | Script dừng nếu có |
| 4 | Không có `scripts/gcp/config.local.ps1` | ✅ | File git-ignored, và script kiểm thêm theo tên |
| 5 | Không có client secret JSON, file API key, `.pem`/`.key`/`.p12`/`.pfx`, token, credentials | ✅ | Script kiểm theo tên và mẫu |
| 6 | Không có file untracked hay ignored | ✅ | Nguồn duy nhất là `git archive b33e422` |
| 7 | Không có `docs/review` | ✅ | Bị xóa, có ghi trong `RELEASE.json.transformations` |
| 8 | Không có mẫu credential | ✅ | Kiểm trong script, và gitleaks 8.30.1: 1 phát hiện là false positive (tên revision Cloud Run, `scripts/gcp/scholarlens-synthetic.ps1:23`) |
| 9 | Không có email ngoài fixture đã khai báo (mọi tên miền) | ✅ | G-01: chỉ cho phép miền ví dụ, `.invalid`, `.test`, `bff.internal` và 3 fixture khai báo |
| 10 | Không có IPv4 công khai (gồm IP Cloud SQL) | ✅ | F-06: chỉ cho phép dải tài liệu, dải nội bộ và 5 fixture test; bỏ qua file lock version |
| 11 | Không có email vận hành, số project, OAuth client ID | ✅ | Thay bằng placeholder; kiểm dư lượng theo giá trị thật trong `config.local.ps1` |
| 12 | Không có project ID thật | ✅ | `scholarlens-dev` → `your-gcp-project`: 0 dư lượng |
| 13 | Không có đường dẫn máy local | ✅ | 0 dư lượng |
| 14 | Hồ sơ synthetic không build được bản triển khai | ✅ | Bị từ chối với `NETLIFY`, `CONTEXT`, `DEPLOY_ID`, `DEPLOY_URL`, `SITE_ID`, `SARAG_DEPLOY_CONTEXT` |
| 15 | Build HUST mặc định trong gói fail-closed, có thông báo rõ | ✅ | G-02: "content/hust_r3/ is not in this tree…", exit 1 |
| 16 | Script GCP trong gói không chạy khi chưa cấu hình | ✅ | `SL_GCP_ACCOUNT is not set …` |
| 17 | Dev vẫn chạy test HUST | ✅ | Dev: pytest 450 pass, 0 skip; web unit 208; e2e 58/58 |
| 18 | Checksum và lineage | ✅ | `SHA256SUMS.txt` 287 dòng, 0 lệch; `RELEASE.json` có commit, tree nguồn, hồ sơ nội dung, các biến đổi |
| 19 | Tái lập | ✅ | Hai lần sinh từ `b33e422` cho `SHA256SUMS.txt` giống hệt: `dbc9e898487404773bbf4c1d3c601d0066395fb9f084ba2ecbc0378b1bd5e3a8` |
| 20 | Chạy được trong môi trường sạch | ✅ | pytest 440 pass, 10 skip (thiếu snapshot HUST, đúng thiết kế); `npm ci`; `test:fixture` 157 pass; `tsc`; build synthetic |
| 21 | Bản cũ `ScholarLens-Submission` (`ed3f4fb`) | ⛔ **SUPERSEDED — DO NOT DISTRIBUTE** | Còn snapshot HUST và email vận hành; không bị sửa |

gitleaks quét lịch sử `b5107bf..b33e422` (17 commit): 1 phát hiện, là false positive (digest `sha256` công khai của image trong `docs/review`, không có trong gói). Quét theo mẫu không chứng minh tuyệt đối rằng không còn secret.

## Điều kiện để sinh bản chính thức

1. Owner nghiệm thu UI.
2. Review độc lập (Codex) không còn blocker về secret, privacy, packaging hay publication isolation.
3. Đổi tên hoặc lưu trữ thư mục `ScholarLens-Submission` cũ (script từ chối thư mục đích không trống), rồi chạy:

   ```powershell
   pwsh -NoProfile -File scripts/release/make-submission.ps1 -Commit <commit đã nghiệm thu> -Out 'D:\VSC\Đồ án 2026\ScholarLens-Submission'
   ```

   Không dùng `-IncludeHustSnapshot` khi manifest HUST còn PENDING.
4. Chạy lại các kiểm tra 1–20 trên bản chính thức.
