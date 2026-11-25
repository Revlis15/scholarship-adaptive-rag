# GCP dev — Mốc 7: ELT smoke trên Cloud Run Job

Ngày: 23/11/2026. Kết luận: **`ELT_SMOKE_PASS`**, dùng dữ liệu tổng hợp.

**Dữ liệu:**
- 5 fixture tổng hợp của repo (2 PDF tốt, 1 HTML ADMITTED, 1 HTML PENDING, 1 PDF hỏng) cùng [manifest](gcp_dev_deploy_evidence/elt_synthetic_manifest.json) có SHA-256;
- owner upload vào `gs://scholarlens-dev-799956999127-artifacts/raw/synthetic-smoke/` và `raw/manifests/synthetic-smoke.json`;
- **bucket raw của luồng corpus không bị đụng tới.**

**Job:** `scholarlens-elt`
- image api `38695009…`, service account `sl-elt-job`, 1 vCPU / 1 GiB, timeout 30 phút, `--max-retries=0`;
- lệnh `sarag-job elt --manifest raw/manifests/synthetic-smoke.json --pipeline smoke-hashing --index-id dev-synthetic-smoke`;
- `SARAG_RAW_STORE` = `SARAG_ARTIFACT_STORE` = bucket artifacts.

| Lượt | Execution | Kết quả |
|---|---|---|
| 1–4 (trước khi sửa quyền) | `…-wgbq5`, `…-7ff44`, `…-kqhxk`, `…-2m46z` | Thất bại trước khi xử lý tài liệu: `permission denied for schema rag` ở bước tạo HNSW index. Không có run hay chunk dở dang |
| 5 | `scholarlens-elt-f5lxj` | **PARTIAL** (exit 1, đúng thiết kế): fetch 5, parse 4 + 1 FAILED (`PdfminerException`), QA 4, chunk 3, embed 3, index 3, **SYN-HTML-PENDING EXCLUDED (admission PENDING)** |
| 6 | `scholarlens-elt-8vhhq` | **Idempotent:** parse/chunk/embed/index đều REUSED; chỉ PDF hỏng được fetch lại và vẫn FAILED |

Kiểm tra ([log](gcp_dev_deploy_evidence/p6_elt_runs.log), [rag check](gcp_dev_deploy_evidence/p6_rag_check.txt)):
- **RAW không đổi:** tên, generation, md5 và size của 6 object trước/sau giống hệt ([before](gcp_dev_deploy_evidence/p6_raw_before.txt) / [after](gcp_dev_deploy_evidence/p6_raw_after.txt)).
- **Artifact write-once:** sau lượt 6 vẫn là 4 object `parsed/` và 3 object `curated/`.
- **Schema `rag` qua `sl_rag`:**
  - 4 ADMITTED và 1 PENDING trong `documents`; 3 chunk, 3 embedding;
  - `index_members` 3; **0 tài liệu không ADMITTED trong index**;
  - 1 HNSW index theo model `chunk_embeddings_hnsw_5650a0184baa6f34`;
  - `ingestion_runs` 2 PARTIAL; `SYN-BROKEN` FAILED ở bước parse 2 lần.
- **Truy vấn hybrid trên Cloud SQL** (BM25 + pgvector, profile `smoke-hashing`, test double): **11,5 ms**. 3 hit; 2 hit đầu có ở cả hai nhánh `bm25` và `dense`.
- Log JSON có `severity`; không có văn bản tài liệu hay connection string trong log job.

Không làm: embed toàn corpus, embedding Gemini, benchmark RAG.
