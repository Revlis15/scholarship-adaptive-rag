# ScholarLens · Phase 9B.4: hiệu năng trước và sau

25/11/2026.

## 1. Phương pháp

- **Môi trường:** máy local (Windows 11), build synthetic (`next start`, `NODE_ENV=production`), FastAPI (`SARAG_RAG_BACKEND=postgres`, `SARAG_GENERATION_PROVIDER=test-double`), PostgreSQL 17 + pgvector trong Docker. Bộ dữ liệu `DEV-SYNTHETIC-1` (index `dev-synthetic-phase7`, 5 tài liệu). Trước và sau đo trên cùng dữ liệu, cùng cấu hình, cùng máy.
- **Công cụ:** `web/tests/perf-probe.mjs`. Mỗi lần đo là một lần tải lạnh `/#/explore` trong browser context mới, tắt cache, viewport 1440×900. Lấy **trung vị của 7 lần**. Mỗi lần đo gồm:
  - dung lượng HTML, JS, CSS, font (đã giải nén);
  - số request;
  - DCL, load, LCP, CLS;
  - thời gian chuyển route Khám phá → Chi tiết;
  - một lượt Chat RAG, từ Enter tới khi câu trả lời hiển thị.
- **Hiệu chỉnh phương pháp:** bản đầu của script chặn request để gắn header, làm trễ tài nguyên; script đã được bỏ phần đó. Mọi số liệu dưới đây đo bằng bản đã sửa.
- **Backend:** đọc log `sarag.http` của API trong lượt harness RAG đầy đủ (125 request `/api/v1/answer`).
- **Không làm:** stress test, benchmark chất lượng RAG, triển khai GCP trong phase này.

## 2. Frontend (trung vị 7 lần tải lạnh)

| Chỉ số | Trước (`3eee18b`) | Sau (`0a12ec1`) | Ghi chú |
|---|---|---|---|
| HTML | 23 KB | 24 KB | Thêm script gợi ý route (khoảng 150 byte) |
| JS | 578 KB | 578 KB | Không đổi (xem §4) |
| CSS / font | 29 KB / 49 KB | 29 KB / 49 KB | |
| Số request | 11 | 11 | |
| DCL / load | 71 / 110 ms | 63 / 114 ms | Trong phạm vi nhiễu |
| LCP | 92 ms | 76 ms | Lần lạnh đầu tiên khoảng 600–770 ms ở cả hai |
| **CLS** | **0,0825** (6/7 lần; lần chậm nhất cho 0) | **0,0007** (7/7 lần) | Nguyên nhân và cách sửa ở §3 |
| Chuyển route Khám phá → Chi tiết | 4 ms | 3 ms | Route chạy hoàn toàn ở client |
| Chat RAG (Enter → câu trả lời) | 14 ms | 11 ms | Local, test double |

## 3. Tối ưu đã áp dụng: link sâu không nháy màn mặc định

- **Nguyên nhân** (tìm bằng `PerformanceObserver` với `layout-shift.sources`): server luôn render route mặc định (Chat), vì không đọc được hash của URL. Khi tải nhanh, trình duyệt vẽ màn Chat (hero, ô nhập, chọn chương trình), rồi client áp route theo hash, khiến các khối đó dịch chuyển hoặc bị thay. Người dùng mở `#/explore` hay `#/detail…` sẽ thấy màn Chat nháy lên.
- **Cách sửa:**
  - script inline một dòng trong `layout.tsx` gắn `data-route` từ hash trước lần vẽ đầu;
  - CSS ẩn `<main>` khi route khác mặc định và app chưa mount;
  - `App.tsx` gắn `data-mounted` sau khi áp route.

  CSP hiện có (`script-src 'self' 'unsafe-inline'`) đã cho phép inline script, nên không cần nới thêm.
- **Trade-off:** với link sâu, nội dung `<main>` xuất hiện sau khi hydrate (LCP local 76 ms) thay vì hiện màn sai rồi đổi. Với route mặc định (Chat), không có thay đổi gì. Nếu JavaScript bị tắt, link sâu không hiện `<main>`, nhưng ứng dụng vốn đã cần JavaScript để định tuyến.

## 4. Đã cân nhắc, không áp dụng (cải thiện không đáng kể)

| Ứng viên | Lợi ích đo được | Lý do không làm |
|---|---|---|
| Tải lười giao diện quản trị (`Admin.tsx`, nằm trong chunk ứng dụng 131 KB) | Khoảng 15 KB, tức khoảng 3% JS | Thêm `next/dynamic` và trạng thái loading cho một màn chỉ admin dùng; lợi ích nhỏ |
| Bỏ client `next-auth` (chunk 31 KB) để tự gửi form đăng nhập | Khoảng 5% JS | Phải tự viết lại luồng CSRF và `signIn` của thư viện; rủi ro bảo mật lớn hơn lợi ích |
| Cache hoặc giảm truy vấn DB của chuỗi SEC-02 | — | Lượt chat local tổng cộng 11–14 ms; chưa có điểm nghẽn |

## 5. Backend (local, lượt harness RAG đầy đủ, code cuối)

| Endpoint | Số mẫu | p50 | p95 | max |
|---|---|---|---|---|
| `/api/v1/answer` (retrieval, context, test double, citation) | 125 | 7,9 ms | 11,2 ms | 31,3 ms |
| `/api/v1/ask` (trích xuất) | 6 | 8,2 ms | 11,8 ms | 11,8 ms |

Kết nối DB: web dùng `pg.Pool` tối đa 3 kết nối; API dùng 1 kết nối chỉ đọc, đã nạp sẵn index khi khởi động. Phase 9B không đổi backend.

## 6. GCP (mang từ Phase 9, không đo lại)

| Chỉ số | Giá trị (`docs/review/SCHOLARLENS_GCP_OPTIMIZATION_REPORT.md`) |
|---|---|
| Image web | 620 → 312 MB (bản nén trên Artifact Registry 187,8 → 104,0 MB) |
| Cold start | web 3,4 → 2,4 s; API 6,5 → 4,2 s |
| Request API đầu tiên | 1149 → 30–46 ms |
| Chi phí | Mỗi giây xử lý request của web giảm 4,7% (512 MiB); dev nằm trong free tier |

Các thay đổi Phase 9B (UI, CLS) chưa được triển khai lên GCP, nên số liệu GCP chưa được đo lại.
