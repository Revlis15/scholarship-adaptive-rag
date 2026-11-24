# ScholarLens · Phase 9: tối ưu GCP và kiểm thử hiệu năng nhẹ

24/11/2026 · Project `scholarlens-dev`, region `asia-southeast1`.
- **Image:** web `web@sha256:68ec07ed…69f82` (tag `9e3934a-synthetic`), API `api@sha256:fa4ecdc7…279a` (tag `9e3934a`).
- **Evidence:** `gcp_dev_deploy_evidence/p9_*`.

Không nâng cấu hình Cloud SQL, không tạo thêm service. Không chạy stress test hay benchmark chất lượng RAG.

## 1. Thay đổi đã áp dụng

| # | Thay đổi | Nơi áp dụng |
|---|---|---|
| O1 | Next.js `output: "standalone"` cho image container, kèm gói của script vận hành lấy từ lockfile (`scripts/ops-modules.mjs`, 70 gói, không tải từ mạng) | `web/Dockerfile`, `web/next.config.mjs` (chỉ bật khi `NEXT_OUTPUT_STANDALONE=1`; build Netlify không đổi) |
| O2 | Nạp trước index RAG khi API khởi động (`SARAG_RAG_PRELOAD=1`, mặc định) | `src/sarag/app/http.py`, `pg_rag.py` (`warm`) |
| O3 | Startup probe chu kỳ 1 s, tối đa 60 lần (trước đây 3 s, tối đa 20 lần) | `scripts/gcp/scholarlens-synthetic.ps1` |
| O4 | Web synthetic 512 MiB (trước 1 GiB) | như trên |

Revision baseline (`scholarlens-web-b66e1d0`, `scholarlens-api-00001-wdn`) **không đổi**. Các tối ưu chỉ được áp dụng và đo trên revision synthetic.

## 2. Số liệu trước và sau

### Kích thước image

| Image | Local (giải nén) | Artifact Registry (nén) |
|---|---|---|
| web trước (`02bf7b6-synthetic`, `next start`) | 620 MB (`node_modules` 396 MB, trong đó `next` 209 MB, `@next` SWC 97 MB) | 187,8 MB |
| web sau (`9e3934a-synthetic`, standalone) | **312 MB** (`node_modules` 88 MB) | **104,0 MB (−44,6 %)** |
| api (`c5214be` → `9e3934a`) | 369 MB (không đổi; venv 108 MB, Python 92 MB) | 141,0 MB |

API: không có thành phần nào bỏ được mà không ảnh hưởng ELT. `pdfplumber`, Pillow và `pypdfium2` cần cho parse PDF; `cryptography` và `google` cần cho GCS. Tách image API và image ELT sẽ làm tăng độ phức tạp nên chưa làm.

### Cold start (log Cloud Run: "Starting new instance" → "STARTUP HTTP probe succeeded")

| Revision | Cấu hình | Process ready | Nhận traffic |
|---|---|---|---|
| web `phase7-synth` | `next start`, 1 GiB, probe 3 s | +1,87 s (`Ready in 646ms`) | 3,50 s |
| web `p9-ab-old` | `next start`, 512 MiB, probe 3 s | +1,44 s (`Ready in 512ms`) | 3,44 s |
| web `p9-rag` (2 lần) | standalone, 512 MiB, probe 3 s | +1,31 s / +1,93 s (`Ready in 0ms`) | 3,43 s / 3,42 s |
| web `p9-probe` | standalone, 512 MiB, **probe 1 s** | +1,43 s | **2,48 s** |
| api `phase7-synth` | probe 3 s | +4,17 s (Uvicorn) | 6,54 s |
| api `p9-rag` | probe 3 s, preload | +5,55 s | 6,54 s |
| api `p9-probe` | **probe 1 s**, preload | +4,10 s | **4,52 s** |

- **Web:** startup bị chi phối bởi chu kỳ probe. Image standalone không làm startup nhanh hơn rõ rệt, vì image đã được cache trên node sau lần kéo đầu. Probe 1 s giúp nhận traffic sớm hơn khoảng 1 s.
- **API:** probe 1 s giúp sớm hơn khoảng 2 s.
- **Độ tin cậy:** mỗi cấu hình chỉ có 1–2 mẫu, nên đây là số chỉ dẫn, không phải phân phối.
- **Metric `startup_latencies`:** trả cùng một biên bucket cho mọi revision (3346 ms / 6521 ms), nên không dùng để so sánh.

### Request đầu tiên vào API sau cold start (log `sarag.http`)

| Revision | Request đầu tiên | Các request tiếp theo |
|---|---|---|
| api `phase7-synth` (lazy load) | `/api/v1/ask` **1149,5 ms** | 19–22 ms |
| api `p9-rag` (preload) | `/api/v1/answer` **46,0 ms** | 24–30 ms |
| api `p9-probe` (preload) | `/api/v1/answer` **30,1 ms** | 19–23 ms |

### Độ trễ warm của web (A/B cùng điều kiện: cùng env, 512 MiB, DB `scholarlens_synth`; đo từ máy tại Việt Nam qua IAM, mỗi `curl` mở kết nối TLS mới)

| Revision | `/` p50 / p95 (ms) | `/api/health` p50 / p95 (ms) | 10 request đồng thời (ms, tất cả 200) |
|---|---|---|---|
| `p9-rag` standalone, lần 1 | 370 / 578 | 309 / 720 | 1829 |
| `p9-ab-old` `next start` | 358 / 411 | 293 / 428 | 983 |
| `p9-rag` standalone, lần 2 | 355 / 435 | 268 / 364 | 721 |

Độ trễ chủ yếu do mạng và TLS (khoảng 260–300 ms ngay cả với `/api/health`). Hai image tương đương trong phạm vi nhiễu; lần 1 của standalone rơi đúng lúc autoscaling khởi động thêm instance (log lúc 09:31:52). Standalone không làm chậm hơn.

### Đường đi thống nhất (harness trên GCP `…-99687`)

- Chat guest qua FastAPI: 292 ms. Chat của tài khoản: 173 ms (đo từ job trong cùng region).
- `/api/ask`: 58–86 ms, lần đầu 175 ms. Phase 7 lần đầu là 1296 ms.
- Chat RAG: giữ chỗ 4837 token, tính 2130 token (usage ước lượng của test double).

### Tài nguyên

| Chỉ số (cửa sổ 09:25–09:33Z) | Web | API | Cloud SQL |
|---|---|---|---|
| Memory p99 | 27 % của 512 MiB (khoảng 138 MiB); `next start` 24 % | 19 % của 512 MiB | 100 % (644 MB, db-f1-micro, giống mốc Phase 6/7) |
| CPU p99 | 5 % (standalone), 9 % (`next start`) | 10 % | tối đa 6,3 % |
| Instance tối đa | 1 | 1 | — |
| Kết nối | pool tối đa 3 mỗi instance | 1 (chỉ đọc) | `scholarlens_synth` tối đa 3, `scholarlens` 0 |

Dùng 512 MiB cho web là an toàn ở tải nhỏ, vì p99 chỉ khoảng 138 MiB.

**Cloud SQL ở 100 % memory** là đặc điểm của db-f1-micro (shared core, 614 MB). Không có dấu hiệu nghẽn: CPU dưới 8 %, mọi truy vấn trong harness dưới 30 ms. Không nâng tier vì chưa có bằng chứng cần.

## 3. Rà soát cấu hình

| Hạng mục | Hiện tại | Đánh giá |
|---|---|---|
| CPU | 1 vCPU, tính theo request, có startup boost | Giữ. Cloud Run cần ≥1 vCPU khi concurrency > 1 |
| Concurrency | web 20, API 10 (`PgRag` tuần tự hóa qua một kết nối) | Giữ ở tải hiện tại. Khi có corpus thật và LLM thật, API nên chuyển sang pool nhỏ (2–3 kết nối) |
| Min / max instance | 0 / web 2, API 1 | Giữ min 0 (không tốn phí khi rảnh). Đổi lại phải chịu cold start khoảng 2,5 s (web) và 4,5 s (API) |
| Pool kết nối | tối đa web 2×3 + API 1 + job 1–2, dưới `max_connections` của f1-micro (25) | Đạt |
| Job | 12 job, không tốn phí khi rảnh | Đề xuất xóa `scholarlens-rag-check`, `scholarlens-s2s-check` (owner quyết) |
| Secret | 20 secret; `google-client-secret` v1, v2 đã disable | Giữ. Có thể xóa hẳn phiên bản đã disable sau thời gian theo dõi (owner quyết) |
| IAM | Xem runbook §5 | 3 mục chờ owner: `roles/editor` của default compute SA; `run.invoker` của `sl-web-run` trên web; `cloudsql.client` của `sl-api-run` |

## 4. Chi phí (ước tính theo bảng giá đã lưu, Tier 2, tính theo request)

- **Cloud Run:** CPU 0,0000336 USD/vCPU-s; memory 0,0000035 USD/GiB-s.
  - Một giây xử lý request của web tốn 0,00003710 USD với 1 GiB và 0,00003535 USD với 512 MiB, tức **giảm 4,7 %**.
  - Startup nhanh hơn khoảng 1–2 s giảm thêm thời gian tính phí lúc khởi động.
  - Với tải dev hiện tại, toàn bộ nằm trong free tier hàng tháng.
- **Artifact Registry:** 0,10 USD/GiB-tháng, vượt mức 0,5 GiB miễn phí.
  - 9 image đang lưu chiếm khoảng 1,37 GiB, tức khoảng 0,09 USD/tháng.
  - Mỗi image web mới nhẹ hơn 84 MB.
  - Có thể đặt cleanup policy giữ lại các digest rollback; owner quyết.
- **Cloud SQL db-f1-micro:** chi phí cố định, không đổi.
- **LLM:** 0 USD (test double; không có lời gọi Gemini/OpenAI).

## 5. Rollback

- 09:40:04Z: `Restore-Baseline` đưa web về `scholarlens-web-b66e1d0` và API về `scholarlens-api-00001-wdn`.
- Kiểm truy cập ẩn danh: web `/api/health` 403, API `/health` 403. Trong Phase 9 không mở `allUsers` lần nào.
- Quét 539 dòng log từ 09:20Z: 0 match với pattern token, DSN, OAuth code, cookie, API key và claim `rid`.
- Revision `*-p9-*` vẫn còn, không nhận traffic, có thể tái lập bằng script.
