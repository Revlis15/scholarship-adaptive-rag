# ScholarLens — Thiết kế Modular RAG (nền tảng)

Ngày: 23/11/2026. Phạm vi: **abstraction và hạ tầng tối thiểu**, đã kiểm thử bằng dữ liệu tổng hợp. Chưa chạy embedding đa mô hình, benchmark hay E0/E1/E2. Chat AI vẫn là GeminiDirect.

## 1. Quan hệ với core V3.2 hiện có

`sarag.domain` là core theo hợp đồng V3.1/V3.2 (T01–T36): parser, QA, chunker structure-aware, index build, BM25+dense+RRF baseline, answer service. Lượt này **không sửa** core.

Lớp mới `sarag.pipeline` đặt cạnh core. Nó dùng lại:

- parser adapters (`PdfParserAdapter`, `HtmlParserAdapter`) cùng locator của chúng;
- `VietnameseTokenizer`, `HashingTestEmbedder`, `SentenceTransformerEmbedder`;
- `count_tokens` / `truncate_tokens`, `LLMPort` và `OpenAICompatibleLLM`;
- quy ước ID `content_id` (SHA-256 của JSON chuẩn hóa).

Lý do tách: core khóa cứng `profile_id = BASELINE_HYBRID_RRF` và `ChunkStrategy.STRUCTURE_AWARE` vì đó là hợp đồng nghiệm thu. Giai đoạn nghiên cứu cần thay đổi từng thành phần mà không phá hợp đồng đó.

## 2. `PipelineConfig` — một biến thể pipeline = một hash

`src/sarag/pipeline/config.py`. Mỗi phần có hash riêng để tái sử dụng dữ liệu:

| Phần | Trường chính | Hash dùng để |
|---|---|---|
| `chunking` | `strategy` ∈ {`fixed_size`, `recursive`, `section_aware`}, `size_chars`, `overlap_chars`, `separators` | `chunking_hash`, gắn vào chunk set |
| `embedding` | `provider` ∈ {`hashing_test`, `gemini`, `sentence_transformers`}, `model_id`, `revision`, `dimension`, task type / prefix tài liệu và truy vấn | `model_key`, gắn vào vector (không gồm `batch_size`) |
| `retrieval` | `mode` ∈ {`bm25`, `dense`, `hybrid_rrf`}, `bm25_k`, `dense_k`, `top_k`, `rrf_k`, `k1`, `b` | Chỉ ở `config_hash` |
| `rerank` | `provider` (`none`), `top_n` | Chỉ ở `config_hash` |
| `query` | `rewriter`, `classifier` (`none`; điểm cắm Adaptive Routing) | Chỉ ở `config_hash` |
| `context` | `token_budget`, `max_chunks`, `dedupe` | Chỉ ở `config_hash` |
| `generation` | `provider`, `model_id`, `prompt_version`, `temperature`, `max_output_tokens` | Chỉ ở `config_hash` |

Hệ quả: đổi reranker hay top-k không làm chunk hay vector bị tính lại; đổi `dimension` hay model thì vector được tính và lưu riêng, không ghi đè.

Profile mẫu nằm trong `src/sarag/pipeline/profiles/`:
- `smoke-hashing`: test double;
- `gemini-001-768-recursive`: cấu hình cho thực nghiệm sau. Chưa chạy vì cần quota và phê duyệt.

`extra="forbid"`, nên khóa lạ trong cấu hình bị từ chối.

## 3. Các thành phần thay thế được

| Bước | Interface | Hiện thực có sẵn | Mở rộng sau |
|---|---|---|---|
| Parsing | `ParserAdapter` (core) | PDF (pdfplumber), HTML | XLSX, OCR — thêm adapter theo MIME |
| Chunking | `Chunker.chunk(document_id, parser_key, segments)` | `FixedSizeChunker`, `RecursiveChunker`, `SectionAwareChunker` (không vượt section, giữ nguyên bảng) | Structure-aware của core cho CANDIDATE_BUILD |
| Embedding | `TextEmbedder.embed_documents / embed_query` | `HashingEmbedder` (test double), `GeminiEmbedder` (REST `batchEmbedContents`, transport inject được), `LocalModelEmbedder` (BGE-M3, Qwen3-Embedding… pin revision 40-hex) | Vertex AI, OpenAI-compatible |
| Lexical | `LexicalSearch.search_lexical` | `InMemoryLexicalIndex` (Okapi BM25, analyzer tiếng Việt của core) | `pg_textsearch` BM25 trên Cloud SQL PostgreSQL 17 khi corpus lớn |
| Dense | `DenseSearch.search_dense` | `InMemoryDenseIndex`, `PgIndexSearch` (pgvector cosine + HNSW theo từng model) | Đổi index type hoặc quantization |
| Fusion | `rrf(legs, k)` | RRF, phá hòa theo chunk ID | Weighted fusion |
| Rerank | `Reranker.rerank` | `NoReranker` (tắt hoàn toàn) | Cross-encoder, LLM reranker |
| Query | `QueryProcessor.process → (query, labels)` | `PassthroughQuery` | Rewriting, classifier cho Adaptive Routing |
| Context | `assemble_context(hits, lookup, ContextConfig)` | Ngân sách token, dedup theo `text_sha256`, provenance (locator), nhãn E1… | — |
| Generation | `LLMPort` (core) + `build_prompt(prompt_version)` | Extractive test double, OpenAI-compatible | Gemini cho RAG khi nối vào API |
| Grounding | `grounding_report(answer, pack)` | Kiểm nhãn trích dẫn có trong context | Kiểm nội dung theo span |

Mọi vector được L2-normalize trong `TextEmbedder`. Lý do: `gemini-embedding-001` không tự chuẩn hóa ở chiều dưới 3072, trong khi khoảng cách cosine trong pgvector cần vector chuẩn hóa.

`gemini-embedding-2` không nhận `taskType`; cấu hình đi qua prefix. Hai model này không cùng không gian vector, nên `model_key` khác nhau và vector được lưu riêng.

## 4. Lược đồ dữ liệu (`rag`, migration `0001_rag_foundation.sql`)

```
documents (document_id, source_sha256, raw_uri, mime, admission, title, source_url, metadata)
ingestion_runs (run_id, status, manifest_uri, manifest_sha256, pipeline_config_hash, index_id, counts)
document_steps (run_id, document_id, step, status, detail)            -- fetch/parse/qa/chunk/embed/index
parsed_documents (source_sha256, parser_key, parser_id, parser_version, parsed_uri, qa_status, qa_findings)
chunk_sets (chunk_set_id, document_id, source_sha256, parser_key, chunking_hash, strategy, curated_uri)
chunks (chunk_id, chunk_set_id, document_id, ordinal, text, text_sha256, locators jsonb, section_path)
embedding_models (model_key, provider, model_id, revision, dimension, config)
chunk_embeddings (chunk_id, model_key, embedding vector)               -- không cố định chiều
indexes (index_id, chunking_hash, model_key, corpus_label)
index_members (index_id, chunk_set_id, added_run)                     -- trigger: chỉ ADMITTED
experiments (experiment_id, pipeline_config, pipeline_config_hash, index_id, golden_ref, qrel_ref, status, metrics, artifacts)
```

Các quyết định chính:
- **Không hardcode model.**
  - `chunk_embeddings.embedding` là `vector` không có chiều cố định.
  - Mỗi model khi đăng ký có một partial HNSW index trên biểu thức `embedding::vector(D)` lọc `model_key`; truy vấn dùng cùng biểu thức.
  - Không cần database riêng cho mỗi model.
  - Giới hạn: HNSW của pgvector cho kiểu `vector` tối đa 2000 chiều. Model trên 2000 chiều (ví dụ Gemini 3072) vẫn lưu được nhưng chưa có ANN index; khi cần thì dùng `halfvec` hoặc giảm `outputDimensionality`.
- **Admission được thực thi ở hai lớp:**
  - job không chunk/embed tài liệu không ADMITTED;
  - trigger `index_member_admitted` từ chối mọi hàng `index_members` đến từ tài liệu không ADMITTED, bất kể code nào ghi;
  - truy vấn (`PgIndexSearch`) còn JOIN `documents.admission = 'ADMITTED'`, nên tài liệu bị hạ cấp biến mất khỏi kết quả ngay.
- **Provenance:** chunk luôn có ít nhất một locator (CHECK) lấy nguyên từ parser (trang + bbox với PDF, `element_path` + `capture_ref` với HTML).
- **Version:** `parser_key` = hash(parser_id, version, config). Chunk set là duy nhất theo (source_sha256, parser_key, chunking_hash). Vector là duy nhất theo (chunk_id, model_key). Index cố định (chunking_hash, model_key).

## 5. Experiment tracking

`ExperimentRecord` (`pipeline/experiments.py`) lưu vào `rag.experiments`:
- `experiment_id`;
- toàn bộ `PipelineConfig` kèm hash;
- `index_id` (gồm chunking và model), `corpus_label`;
- `golden_ref` / `qrel_ref` (tham chiếu bản phát hành và SHA-256 của Gold/QREL frozen, không sao chép dữ liệu);
- `status`, `metrics`, `artifacts` (URI dưới `experiments/<id>/`).

Không dùng MLflow server. Chưa chạy thực nghiệm nào; chỉ kiểm vòng ghi/đọc bản ghi.

## 6. Giới hạn đã biết

- BM25 in-memory nạp toàn bộ text của index cho mỗi `PgIndexSearch`. Phù hợp quy mô đồ án (vài nghìn chunk). Lớn hơn thì chuyển sang `pg_textsearch` hoặc cache theo instance.
- `SectionAwareChunker` là biến thể nghiên cứu. Chunker structure-aware của core (bảng, header lineage, footnote) vẫn là chuẩn cho build theo hợp đồng.
- Chưa có reranker hay query rewriter thực; mới có interface và mặc định tắt.
- `GeminiEmbedder` mới được kiểm bằng transport giả: hình dạng request, batch, lỗi, chuẩn hóa. Chưa gọi API thật.
