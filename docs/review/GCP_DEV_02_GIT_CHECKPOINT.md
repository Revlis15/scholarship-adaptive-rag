# GCP dev — Mốc 2: Immutable Git checkpoint

Ngày: 23/11/2026. Kết luận: **`GIT_CHECKPOINT_CREATED`**. Chỉ là commit local: không push, không merge.

| Mục | Giá trị |
|---|---|
| Worktree triển khai | `D:\VSC\Đồ án 2026\scholarship-adaptive-rag-gcp-deploy` |
| Branch | `deploy/gcp-dev-v1.2` (local, chưa có upstream, **không** phải branch Netlify `feat/staging-app`) |
| Base | `59cc2af9c08e4cd7f4b5647676682fc077b49ace` (v1.1 đang live) |
| Commit A | `65af066ef02a7aa64118bc75c0fa176240ecaea1` — candidate v1.2 đã nghiệm thu (SEC-01/02/03, Next.js 16.4.6) |
| Commit B (HEAD) | **`2b376b08b2726776ee1101fd18b91c73d8e8b29b`** — GCP readiness và modular RAG foundation |
| Tree của HEAD | `b7db38ab76c9308b8e52024812d434efa2188781` |

## Cách dựng và kiểm chứng

1. **Commit A** được dựng từ bản sao lưu candidate `%TEMP%\sl-v12-accepted-d45cc4bc`: `git apply` diff tracked, rồi bung 44 file untracked.
   - Trước khi commit, `git diff --binary` của worktree mới ra đúng `d45cc4bc…`, trùng hash candidate đã nghiệm thu.
2. **Commit B** chép đúng các file delta GCP từ worktree r3. Gồm 7 file sửa, 30 file mới và 5 tài liệu GCP.
   - Diff tracked so với `59cc2af` của các file r3 đang sửa ra `eda7a8c0…`, trùng tuyệt đối với `git diff --binary` của worktree r3.
   - So toàn bộ cây `web/`, `src/`, `tests/`, `Dockerfile` giữa hai worktree không còn khác biệt nội dung. Hai ngoại lệ vô hại: `web/app/layout.tsx` chỉ khác CRLF/LF do `core.autocrlf`; `web/next-env.d.ts` là file sinh tự động, đã bị ignore.
3. **Kiểm tra trước commit:**
   - Gitleaks `--redact` trên cả hai staged diff: 0 findings.
   - Hook `pre-commit` quét secret: đạt.
   - Không có `.env.local`, zip, node_modules hay `.next`. `web/.env.example` chỉ chứa tên biến.
4. **Không đưa vào Git:**
   - các thư mục evidence trong `docs/review/*_evidence`;
   - các review bundle zip (trong đó `R3_REVIEW_BUNDLE.zip` có token thật);
   - dữ liệu RAW;
   - các báo cáo review cũ.

Worktree `scholarship-adaptive-rag-r3` và branch `feat/staging-app` không đổi: HEAD `59cc2af`, diff `eda7a8c0…`, index rỗng.

## Image build từ commit (không dùng worktree)

Image được build từ `git archive 2b376b0` bung vào `%TEMP%\sl-build-2b376b08b272`. Cả hai image đều mang label `org.opencontainers.image.revision=2b376b08b2726776ee1101fd18b91c73d8e8b29b`.

| Image | Image ID | Kích thước |
|---|---|---|
| `scholarlens-api:2b376b08b272` | `sha256:32a6e241065e…` | 369 MB |
| `scholarlens-web:2b376b08b272` | `sha256:4abbd09885bb…` | 620 MB |

Smoke local trên chính hai image này, với PostgreSQL 17 + pgvector:
- web: migrate 4 file; smoke 11/11 với `K_SERVICE` (gate publication chặn đúng);
- API/job: `/health` `/ready` 200; migrate RAG idempotent; ELT PARTIAL, rồi chạy lại toàn REUSED; RAW không đổi; cấu hình sai → exit 2.

Evidence: [`gcp_dev_deploy_evidence/commit_image_*.log`](gcp_dev_deploy_evidence/).

Digest của Artifact Registry chỉ có sau khi push (mốc 3).
