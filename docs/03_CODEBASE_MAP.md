# 03. Bản đồ mã nguồn

Bảng được sinh từ phân tích tĩnh: AST của Python và TypeScript Compiler API. Cột "Việc làm" do người viết. Số dòng tính cả dòng trống.

**Ưu tiên đọc:** P0 bắt buộc hiểu, P1 nên hiểu, P2 đọc khi cần, P3 phụ trợ. Sau dấu `+` là số mục chưa liệt kê. Trong bảng, `src/sarag/` và `web/` ở đầu đường dẫn được bỏ bớt.

## Điểm vào

| Muốn theo | Bắt đầu từ |
|---|---|
| Mở trang web | `web/app/page.tsx` |
| Thao tác trên giao diện | `web/app/r3/controller.ts` |
| Một câu hỏi | `web/app/api/chat/route.ts`, rồi `src/sarag/app/http.py` |
| Dựng index | `src/sarag/jobs/cli.py`, rồi `src/sarag/jobs/elt.py` |
| Sandbox | `src/sarag/app/cli.py` |
| Thuật toán Adaptive | `research/stage_f/adaptive/pipeline.py` |

## 17 file P0

| File | Việc làm |
|---|---|
| [`src/sarag/app/generation.py`](../src/sarag/app/generation.py) | Dựng prompt, gọi model một lần, kiểm JSON và nhãn trích dẫn |
| [`src/sarag/app/http.py`](../src/sarag/app/http.py) | Ứng dụng FastAPI: cấu hình, health, các endpoint `/api/v1/*`, preload |
| [`src/sarag/app/pg_rag.py`](../src/sarag/app/pg_rag.py) | Điều phối một câu trả lời của sản phẩm: phạm vi, truy hồi, context, sinh, kiểm quyền |
| [`src/sarag/domain/answer/prompt.py`](../src/sarag/domain/answer/prompt.py) | System prompt của sản phẩm, schema JSON và bộ phân tích kết quả |
| [`src/sarag/jobs/elt.py`](../src/sarag/jobs/elt.py) | Dựng index: kiểm duyệt, đọc, parse, chunk, embedding, niêm phong |
| [`src/sarag/pipeline/chunkers.py`](../src/sarag/pipeline/chunkers.py) | Ba cách chia chunk: cố định, đệ quy, theo mục |
| [`src/sarag/pipeline/context.py`](../src/sarag/pipeline/context.py) | Chọn đoạn đưa vào prompt: bỏ trùng, giới hạn số đoạn và số từ |
| [`src/sarag/pipeline/retrieval.py`](../src/sarag/pipeline/retrieval.py) | BM25, dense, RRF và lớp `Retriever` cấu hình được |
| [`src/sarag/storage/postgres.py`](../src/sarag/storage/postgres.py) | PostgreSQL và pgvector: migration, vai trò, ghi index, tìm kiếm, kiểm quyền |
| [`web/app/page.tsx`](../web/app/page.tsx) | Trang chính: đọc phiên, lọc dữ liệu công khai, dựng `R3App` |
| [`web/app/api/chat/route.ts`](../web/app/api/chat/route.ts) | POST: chuỗi kiểm tra, giữ hạn mức, gọi provider, lưu hội thoại |
| [`web/app/r3/App.tsx`](../web/app/r3/App.tsx) | Component gốc phía trình duyệt; nối controller với React |
| [`web/app/r3/Chat.tsx`](../web/app/r3/Chat.tsx) | Màn hình hỏi đáp và câu trả lời có trích dẫn |
| [`web/app/r3/controller.ts`](../web/app/r3/controller.ts) | Trạng thái phiên, định tuyến theo hash, xử lý sự kiện, gọi API |
| [`web/lib/chat/rag-provider.mjs`](../web/lib/chat/rag-provider.mjs) | Gọi API `/api/v1/answer` và kiểm kết quả trả về |
| [`web/lib/server/dispatch.mjs`](../web/lib/server/dispatch.mjs) | Đường duy nhất từ giữ chỗ hạn mức đến lần gọi model |
| [`web/lib/server/ratelimit.mjs`](../web/lib/server/ratelimit.mjs) | Giới hạn lượt, ngân sách token, slot đồng thời, quyết toán |

## Theo thư mục

### `src/sarag/app/`: API và điều phối sản phẩm

`create_app` nhận HTTP; `PgRag` trả lời.

| File | Ưu tiên | Dòng | Việc làm | Hàm, lớp chính | Dùng | Được dùng bởi | Test |
|---|---|---:|---|---|---|---|---|
| `auth.py` | P1 | 168 | Kiểm assertion HS256 do web ký; tách danh tính và quyền dispatch | `AssertionVerifier`, `Dispatch`, `AuthenticationError`, `NotInvitedError`, `sign` | `domain/answer/models.py` | `app/http.py` | `tests/test_http_api.py`, `tests/test_phase8_unified_answer.py` +3 |
| `bootstrap.py` | P2 | 283 | Lắp ráp hệ thống sandbox dùng fixture tổng hợp | `FixtureCase`, `Container`, `BaselineRetrieval`, `SandboxRAG`, `build_container` | `adapters/artifact_store.py`, `adapters/parsers/html.py`, `adapters/parsers/pdf.py` +24 | `app/cli.py`, `app/http.py` | `tests/conftest.py`, `tests/test_http_api.py` +18 |
| `citation_support.py` | P1 | 367 | Đối chiếu ngày, số tiền trong câu trả lời với đoạn trích; gắn nhãn nguồn còn thiếu | `best_excerpt`, `supported_facts`, `bind_markers`, `facts` | – | `app/pg_rag.py` | `tests/test_d2_citation_support.py` |
| `cli.py` | P2 | 471 | Lệnh `sarag`: kiểm fixture, chạy sandbox tìm kiếm và hỏi đáp | `verify_fixtures`, `run_case`, `derived_manifest`, `sandbox_index`, `search_sandbox` | `adapters/embeddings.py`, `app/bootstrap.py`, `app/errors.py` +10 | – | `tests/test_cli.py`, `tests/test_m2b_retrieval.py` +1 |
| `errors.py` | P3 | 44 | Biến lỗi nội bộ thành lỗi công khai không lộ chi tiết | `IncidentLog`, `public_envelope` | `contracts/errors.py` | `app/bootstrap.py`, `app/cli.py`, `app/http.py` | `tests/test_m2a_index_build.py`, `tests/test_v32_identity.py` +1 |
| `generation.py` | P0 | 252 | Dựng prompt, gọi model một lần, kiểm JSON và nhãn trích dẫn | `GenerationError`, `Generated`, `GroundedGenerator`, `configured_generator`, `public_usage` | `adapters/llm.py`, `app/llm_budget.py`, `contracts/errors.py` +4 | `app/http.py`, `app/pg_rag.py`, `scripts/product_corpus/technical_qa.py` | `tests/test_d1_runtime_readiness.py`, `tests/test_gcp_storage_elt.py` +8 |
| `history_contract.py` | P2 | 30 | Giới hạn chung của lịch sử hội thoại giữa web và API | – | – | `app/http.py`, `app/pg_rag.py` | `tests/test_phase9c_focused.py` |
| `history_indexes.py` | P2 | 172 | Xác minh câu trả lời cũ trên index đã sinh ra nó | `HistoryIndexError`, `CurrentPolicy`, `HistoryIndex`, `HistoryIndexes`, `configured_history` | `storage/postgres.py` | `app/http.py` | `tests/test_history_indexes.py` |
| `http.py` | P0 | 689 | Ứng dụng FastAPI: cấu hình, health, các endpoint `/api/v1/*`, preload | `ApiSettings`, `HistoryTurn`, `ProvenanceRequest`, `AnswerScope`, `AnswerRequest` | `app/auth.py`, `app/bootstrap.py`, `app/errors.py` +11 | – | `tests/test_d1_runtime_readiness.py`, `tests/test_gcp_pipeline.py` +6 |
| `llm_budget.py` | P1 | 226 | Trần chi tiêu USD và chuyển sang model dự phòng | `PgSpendLedger`, `FallbackLLM`, `SpendCapReached`, `LedgerUnavailable`, `SpendLedger` | `adapters/llm.py`, `domain/answer/llm.py`, `domain/answer/models.py` +1 | `app/generation.py` | `tests/test_openai_provider.py` |
| `pg_rag.py` | P0 | 718 | Điều phối một câu trả lời của sản phẩm: phạm vi, truy hồi, context, sinh, kiểm quyền | `PgRag`, `IndexBindingError`, `words`, `weights`, `covered` | `app/citation_support.py`, `app/generation.py`, `app/history_contract.py` +7 | `app/http.py`, `research/stage_a_harness/ckpt.py`, `research/stage_a_harness/e000_gcp.py` +1 | `tests/test_d2_citation_support.py`, `tests/test_gcp_storage_elt.py` +8 |
| `product_scope.py` | P1 | 830 | Nhận diện chương trình, quốc gia, năm trong câu hỏi; phát hiện tiền đề sai | `SourceMeta`, `ProgrammeInfo`, `ProductSources`, `Entity`, `ScopeDecision` | – | `app/http.py`, `app/pg_rag.py`, `scripts/product_corpus/technical_qa.py` | `tests/test_product_premise.py`, `tests/test_product_scope.py` |
| `replay.py` | P1 | 126 | Bảo đảm mỗi assertion chỉ dùng một lần | `PgReplayStore`, `ReplayUnavailable`, `ReplayStore`, `InMemoryReplayStore` | `storage/postgres.py` | `app/http.py` | `tests/test_d1_runtime_readiness.py`, `tests/test_history_indexes.py` +4 |
| `settings.py` | P3 | 50 | Cấu hình sandbox từ biến môi trường | `Environment`, `ArtifactBackend`, `Settings` | – | `app/bootstrap.py` | `tests/test_m0_contracts.py` |

### `src/sarag/pipeline/`: Pipeline RAG cấu hình được

Vào: câu hỏi hoặc khối văn bản. Ra: chunk, vector, kết quả xếp hạng, context.

| File | Ưu tiên | Dòng | Việc làm | Hàm, lớp chính | Dùng | Được dùng bởi | Test |
|---|---|---:|---|---|---|---|---|
| `chunkers.py` | P0 | 256 | Ba cách chia chunk: cố định, đệ quy, theo mục | `Segment`, `PipelineChunk`, `Chunker`, `FixedSizeChunker`, `RecursiveChunker` | `contracts/ids.py`, `pipeline/config.py` | `adapters/gold.py`, `jobs/elt.py`, `pipeline/context.py` +13 | `tests/test_gcp_pipeline.py`, `tests/test_gold_pilot.py` |
| `config.py` | P1 | 141 | Cấu hình pipeline bất biến và mã hash của nó | `ChunkingConfig`, `EmbeddingConfig`, `RetrievalSettings`, `PipelineConfig`, `RerankConfig` | `contracts/ids.py`, `domain/index/builds.py` | `app/pg_rag.py`, `jobs/approve.py`, `jobs/cli.py` +33 | `tests/test_gcp_pipeline.py`, `tests/test_phase11_semantic.py` +4 |
| `context.py` | P0 | 78 | Chọn đoạn đưa vào prompt: bỏ trùng, giới hạn số đoạn và số từ | `ContextPack`, `Evidence`, `assemble_context_batch`, `assemble_context` | `domain/answer/context.py`, `pipeline/chunkers.py`, `pipeline/config.py` +1 | `app/generation.py`, `app/pg_rag.py` | `tests/test_d2_citation_support.py`, `tests/test_gcp_pipeline.py` +4 |
| `embedding.py` | P1 | 196 | Giao diện embedding; bản hash, BGE-M3 cục bộ và Gemini | `LocalModelEmbedder`, `EmbeddingError`, `TextEmbedder`, `HashingEmbedder`, `GeminiEmbedder` | `adapters/egress.py`, `adapters/embeddings.py`, `domain/retrieval/dense.py` +1 | `app/pg_rag.py`, `jobs/cli.py`, `jobs/elt.py` +13 | `tests/test_d1_runtime_readiness.py`, `tests/test_gcp_pipeline.py` +9 |
| `experiments.py` | P3 | 40 | Bản ghi thí nghiệm lưu vào database | `ExperimentRecord` | `pipeline/config.py` | `storage/postgres.py` | `tests/test_gcp_storage_elt.py` |
| `research_runs.py` | P3 | 236 | Biên nhận cấu hình và kết quả thí nghiệm, chỉ ghi thêm | `MetricObservation`, `ResearchSpec`, `QueryObservation`, `ResearchOutcome`, `begin_run` | `contracts/ids.py`, `pipeline/config.py` | `research/experiment_scripts/stage_a/local_baseline/e000_execution.py`, `research/experiment_scripts/stage_a/local_baseline/prepare_e000.py` | `tests/test_research_runs.py` |
| `retrieval.py` | P0 | 191 | BM25, dense, RRF và lớp `Retriever` cấu hình được | `InMemoryLexicalIndex`, `Retriever`, `Hit`, `LexicalSearch`, `DenseSearch` | `domain/retrieval/tokenizer.py`, `pipeline/config.py`, `pipeline/embedding.py` | `app/pg_rag.py`, `pipeline/context.py`, `research/experiment_scripts/stage_a/local_waves/wave1_completion/execute.py` +2 | `tests/test_gcp_pipeline.py`, `tests/test_gcp_storage_elt.py` +1 |

### `src/sarag/domain/answer/`: Prompt và giao diện model

`prompt.py`, `llm.py` dùng cho sản phẩm; phần còn lại cho sandbox.

| File | Ưu tiên | Dòng | Việc làm | Hàm, lớp chính | Dùng | Được dùng bởi | Test |
|---|---|---:|---|---|---|---|---|
| `context.py` | P2 | 108 | Đếm, cắt từ và dựng context của sandbox | `count_tokens`, `truncate_tokens`, `assemble`, `evidence_id` | `contracts/errors.py`, `domain/answer/models.py`, `domain/retrieval/models.py` | `domain/answer/service.py`, `pipeline/context.py` | `tests/test_m3_baseline_rag.py` |
| `llm.py` | P1 | 123 | Giao diện `LLMPort` và model giả trích xuất dùng cho test | `LLMProviderError`, `ExtractiveTestLLM`, `LLMTimeoutError`, `LLMQuotaError`, `LLMPort` | `domain/answer/models.py`, `domain/retrieval/tokenizer.py` | `adapters/llm.py`, `app/bootstrap.py`, `app/cli.py` +4 | `tests/test_d1_runtime_readiness.py`, `tests/test_gcp_storage_elt.py` +9 |
| `models.py` | P2 | 246 | Kiểu dữ liệu câu hỏi, câu trả lời, trích dẫn, yêu cầu LLM | `LLMSpec`, `LLMResponse`, `AuthContext`, `LLMRequest`, `EvidenceAtom` | `contracts/ids.py`, `contracts/locators.py` | `adapters/llm.py`, `app/auth.py`, `app/cli.py` +7 | `tests/test_m3_baseline_rag.py`, `tests/test_openai_provider.py` +3 |
| `prompt.py` | P0 | 96 | System prompt của sản phẩm, schema JSON và bộ phân tích kết quả | `ParsedAnswer`, `escape`, `prompt_sha256`, `parse`, `render` | `contracts/errors.py`, `contracts/ids.py`, `domain/answer/models.py` | `app/generation.py`, `domain/answer/service.py` | `tests/test_m3_baseline_rag.py`, `tests/test_openai_provider.py` +1 |
| `service.py` | P2 | 247 | Dịch vụ hỏi đáp của sandbox | `BaselineAnswerService` | `contracts/errors.py`, `domain/answer/context.py`, `domain/answer/llm.py` +4 | `app/bootstrap.py` | `tests/test_m3_baseline_rag.py` |

### `src/sarag/domain/retrieval/`: Truy hồi của sandbox

Sản phẩm chỉ dùng lại bộ tách từ và embedder thử.

| File | Ưu tiên | Dòng | Việc làm | Hàm, lớp chính | Dùng | Được dùng bởi | Test |
|---|---|---:|---|---|---|---|---|
| `access.py` | P2 | 32 | Giới hạn phạm vi truy hồi theo người dùng | `StaticRetrievalAccess`, `DenyAllRetrievalAccess`, `RetrievalAccessPort` | `domain/retrieval/models.py` | `app/bootstrap.py`, `app/cli.py`, `domain/retrieval/service.py` | `tests/test_m2b_retrieval.py` |
| `dense.py` | P2 | 212 | Tìm kiếm vector chính xác của sandbox và embedder hash | `HashingTestEmbedder`, `DenseStage`, `EmbeddingPort`, `unit_vector` | `contracts/errors.py`, `contracts/ids.py`, `domain/index/builder.py` +5 | `app/bootstrap.py`, `app/cli.py`, `app/http.py` +2 | `tests/test_http_api.py`, `tests/test_m2b_retrieval.py` +1 |
| `fusion.py` | P1 | 90 | Reciprocal Rank Fusion của sandbox | `rrf_fuse` | `contracts/errors.py`, `domain/retrieval/models.py` | `domain/retrieval/service.py` | `tests/test_m2b_retrieval.py` |
| `lexical.py` | P1 | 141 | BM25 của sandbox | `Bm25Stage`, `rank_key` | `contracts/errors.py`, `contracts/ids.py`, `domain/index/builder.py` +4 | `app/bootstrap.py`, `app/cli.py`, `domain/retrieval/dense.py` +1 | `tests/test_m2b_retrieval.py` |
| `models.py` | P2 | 296 | Kiểu kế hoạch và ứng viên truy hồi | `ScopeFilter`, `RankedCandidate`, `RetrievalPlan`, `CandidateSet`, `RetrievalHit` | `contracts/ids.py`, `contracts/locators.py`, `domain/index/builds.py` +2 | `adapters/embeddings.py`, `app/bootstrap.py`, `app/cli.py` +7 | `tests/test_m2b_retrieval.py`, `tests/test_m3_baseline_rag.py` |
| `service.py` | P2 | 367 | Truy hồi hybrid của sandbox | `BaselineHybridRetriever`, `RetrievalRequest` | `contracts/errors.py`, `contracts/ids.py`, `domain/index/builder.py` +9 | `app/bootstrap.py`, `domain/answer/service.py` | `tests/test_m2b_retrieval.py`, `tests/test_m3_baseline_rag.py` |
| `tokenizer.py` | P1 | 53 | Tách từ tiếng Việt, tiếng Anh cho BM25 | `VietnameseTokenizer` | – | `app/bootstrap.py`, `domain/answer/llm.py`, `domain/retrieval/dense.py` +3 | `tests/test_m2b_retrieval.py` |

### `src/sarag/domain/source/`: Sổ nguồn

| File | Ưu tiên | Dòng | Việc làm | Hàm, lớp chính | Dùng | Được dùng bởi | Test |
|---|---|---:|---|---|---|---|---|
| `intake.py` | P2 | 75 | Tiếp nhận bản gốc, tính lại SHA-256, cách ly bản sai | `QuarantineRecord`, `ArtifactIntake` | `contracts/errors.py`, `contracts/ids.py`, `domain/source/models.py` +1 | – | `tests/test_t03_t04_registry_integrity.py` |
| `models.py` | P2 | 116 | Kiểu nguồn, bản gốc, biến thể, phạm vi | `RawArtifact`, `SourceType`, `CaptureKind`, `RegisteredSource`, `SourceVariant` | `contracts/ids.py` | `app/bootstrap.py`, `domain/index/builder.py`, `domain/index/chunking.py` +5 | `tests/test_m2a_index_build.py`, `tests/test_m2b_retrieval.py` +3 |
| `ports.py` | P3 | 34 | Giao diện sổ đăng ký nguồn | `SourceRegistryPort`, `ArtifactStorePort` | `domain/source/models.py` | `domain/index/builder.py`, `domain/index/chunking.py`, `domain/knowledge/parsing.py` +2 | `tests/conftest.py` |
| `registry.py` | P2 | 98 | Sổ đăng ký nguồn trong bộ nhớ | `InMemorySourceRegistry` | `contracts/errors.py`, `domain/source/models.py` | `app/bootstrap.py` | `tests/test_m2a_index_build.py`, `tests/test_t03_t04_registry_integrity.py` +2 |

### `src/sarag/domain/admission/`: Cho phép tài liệu

| File | Ưu tiên | Dòng | Việc làm | Hàm, lớp chính | Dùng | Được dùng bởi | Test |
|---|---|---:|---|---|---|---|---|
| `models.py` | P2 | 71 | Quyết định cho phép tài liệu vào index | `DenyAllAdmission`, `ApprovalState`, `AdmissionDecision`, `AdmissionPort`, `InMemoryAdmissionRegistry` | `contracts/ids.py`, `contracts/locators.py`, `domain/knowledge/models.py` | `app/bootstrap.py`, `domain/index/builder.py`, `domain/index/chunking.py` | `tests/test_m2a_index_build.py`, `tests/test_v32_admission.py` |

### `src/sarag/domain/knowledge/`: Parse và kiểm chất lượng

| File | Ưu tiên | Dòng | Việc làm | Hàm, lớp chính | Dùng | Được dùng bởi | Test |
|---|---|---:|---|---|---|---|---|
| `assessment.py` | P2 | 331 | Kết quả kiểm chất lượng, chỉ ghi thêm | `InMemoryQAAssessmentRepository`, `InMemoryQAReviewAuthority`, `QAAssessmentService` | `contracts/errors.py`, `contracts/ids.py`, `domain/knowledge/models.py` +1 | `app/bootstrap.py`, `domain/index/chunking.py`, `domain/knowledge/pipeline.py` | `tests/test_review_b1_b2.py`, `tests/test_review_b3_rb.py` +1 |
| `footnotes.py` | P3 | 20 | Quy ước nhận chú thích và ngoại lệ | `note_marker`, `cell_markers` | – | `adapters/parsers/html.py`, `adapters/parsers/pdf.py`, `domain/index/chunking.py` +3 | `tests/test_r6_table_evidence.py` |
| `models.py` | P2 | 421 | Kiểu ParserRun, khối văn bản, vòng đời trích xuất | `Finding`, `HeaderRef`, `CellRange`, `GridDimensions`, `TableCellSpec` | `contracts/errors.py`, `contracts/ids.py`, `contracts/locators.py` | `adapters/parsers/html.py`, `adapters/parsers/pdf.py`, `app/bootstrap.py` +10 | `tests/test_m2a_index_build.py`, `tests/test_pc07_chunking.py` +12 |
| `normalization.py` | P2 | 89 | Chuẩn hóa văn bản NFC và hash nội dung sạch | `normalize_draft`, `clean_content_hash`, `nfc` | `contracts/ids.py`, `domain/knowledge/footnotes.py`, `domain/knowledge/models.py` +1 | `adapters/parsers/html.py`, `adapters/parsers/pdf.py`, `domain/knowledge/parsing.py` | `tests/test_v32_identity.py` |
| `parsing.py` | P2 | 467 | Dịch vụ parse: định danh xác định, thử lại có giới hạn | `InMemoryExtractionRepository`, `AllowListRequeueAuthorization`, `ParserService`, `RetryPolicy`, `link_notes` | `contracts/errors.py`, `contracts/ids.py`, `domain/knowledge/footnotes.py` +4 | `app/bootstrap.py` | `tests/conftest.py`, `tests/test_v32_identity.py` |
| `pipeline.py` | P2 | 94 | Điều phối nguồn, parse, kiểm chất lượng của sandbox | `IngestionPipeline`, `IngestionResult` | `contracts/errors.py`, `domain/knowledge/assessment.py`, `domain/knowledge/models.py` +2 | `app/bootstrap.py` | `tests/conftest.py`, `tests/test_rb5_chunk_identity.py` +3 |
| `ports.py` | P3 | 138 | Giao diện parser và kho lưu | `BlockDraft`, `Extraction`, `TransientExtractionError`, `ParserAdapter`, `ParserPort` | `contracts/locators.py`, `domain/knowledge/models.py`, `domain/source/models.py` | `adapters/parsers/html.py`, `adapters/parsers/pdf.py`, `app/bootstrap.py` +7 | `tests/conftest.py`, `tests/test_v32_attempts.py` |
| `quality.py` | P2 | 172 | Kiểm tra kỹ thuật của kết quả parse | `SourceQualityService` | `contracts/errors.py`, `domain/knowledge/footnotes.py`, `domain/knowledge/models.py` +1 | `app/bootstrap.py` | – |

### `src/sarag/domain/index/`: Chunk và index của sandbox

| File | Ưu tiên | Dòng | Việc làm | Hàm, lớp chính | Dùng | Được dùng bởi | Test |
|---|---|---:|---|---|---|---|---|
| `builder.py` | P2 | 766 | Dựng index sandbox theo từng bước, thành viên bất biến | `StageReport`, `ChunkSnapshotStage`, `IndexBuilder`, `IndexStage`, `ManifestAuthorityPort` | `contracts/errors.py`, `contracts/ids.py`, `contracts/locators.py` +7 | `app/bootstrap.py`, `domain/retrieval/dense.py`, `domain/retrieval/lexical.py` +1 | `tests/test_m2a_index_build.py`, `tests/test_m2b_retrieval.py` |
| `builds.py` | P2 | 342 | Kiểu dữ liệu của một lần dựng index | `BuildRequest`, `VersionedModelSpec`, `StageSpec`, `BuildConfig`, `ApprovedVariantEntry` | `contracts/errors.py`, `contracts/ids.py`, `contracts/locators.py` +2 | `adapters/embeddings.py`, `app/bootstrap.py`, `app/cli.py` +6 | `tests/test_m2a_index_build.py`, `tests/test_m2b_retrieval.py` |
| `chunking.py` | P2 | 399 | Chia chunk theo cấu trúc trong sandbox | `StructureAwareChunker`, `ChunkerPort` | `contracts/errors.py`, `contracts/ids.py`, `contracts/locators.py` +8 | `app/bootstrap.py`, `domain/index/builder.py`, `domain/retrieval/service.py` | `tests/test_review_b1_b2.py`, `tests/test_review_b3_rb.py` +2 |
| `models.py` | P2 | 87 | Kiểu ChunkSet, Chunk, ChunkRequest | `ChunkRequest`, `ChunkConfig`, `Chunk`, `ChunkSet`, `BuildMode` | `contracts/ids.py`, `contracts/locators.py` | `app/bootstrap.py`, `app/cli.py`, `domain/index/builder.py` +6 | `tests/test_m2a_index_build.py`, `tests/test_m2b_retrieval.py` +12 |

### `src/sarag/adapters/`: Kết nối ra ngoài

Parser, kho object, embedding, model, HTTP.

| File | Ưu tiên | Dòng | Việc làm | Hàm, lớp chính | Dùng | Được dùng bởi | Test |
|---|---|---:|---|---|---|---|---|
| `artifact_store.py` | P2 | 54 | Kho artifact cục bộ, địa chỉ theo SHA-256, chỉ ghi một lần | `LocalArtifactStore`, `InMemoryArtifactStore` | `contracts/ids.py` | `app/bootstrap.py` | `tests/test_t03_t04_registry_integrity.py` |
| `blobstore.py` | P2 | 157 | Đọc, ghi object có giới hạn kích thước: thư mục cục bộ hoặc Google Cloud Storage | `LocalBlobStore`, `ObjectTooLarge`, `BlobConflict`, `BlobStore`, `GcsBlobStore` | – | `adapters/gold.py`, `adapters/parsers/gold_json.py`, `jobs/cli.py` +8 | `tests/test_gcp_pipeline.py`, `tests/test_gcp_storage_elt.py` +6 |
| `egress.py` | P2 | 73 | Kênh HTTP duy nhất ra ngoài: danh sách đích cho phép, cấm redirect, giới hạn phản hồi | `ResponseTooLarge`, `DestinationNotAllowed`, `fetch`, `destination_allowed` | – | `adapters/llm.py`, `pipeline/embedding.py` | `tests/test_phase9c_remediation.py`, `tests/test_security_phase9c.py` |
| `embeddings.py` | P1 | 82 | Nạp BGE-M3 cục bộ bằng Sentence Transformers, đúng revision đã ghim | `SentenceTransformerEmbedder` | `domain/index/builds.py`, `domain/retrieval/models.py` | `app/cli.py`, `pipeline/embedding.py`, `research/experiment_scripts/stage_a/local_waves/wave2_completion/profile_qwen_startup.py` | `tests/test_m2b_retrieval.py` |
| `gold.py` | P2 | 510 | Đọc tài liệu đã che dữ liệu cá nhân, có cổng kiểm quyền và schema chặt | `GoldDenied`, `GoldBinding`, `GoldCatalog`, `GoldLoader`, `LocalGoldInputStore` | `adapters/blobstore.py`, `contracts/ids.py`, `jobs/admission.py` +1 | `adapters/gold_release.py`, `adapters/parsers/gold_json.py`, `jobs/elt.py` +7 | `tests/test_gold_adapter.py`, `tests/test_gold_integration.py` +1 |
| `gold_release.py` | P3 | 337 | Xác minh hồ sơ phát hành dữ liệu khóa trước khi dựng danh mục | `GoldReleasePin`, `load_gold_catalogs`, `reconstruct_local_gold_marker` | `adapters/gold.py`, `contracts/ids.py` | `jobs/gold_pilot.py`, `research/experiment_scripts/stage_a/cloud/b4_config_check.py`, `research/experiment_scripts/stage_a/cloud/e000_real_inputs.py` +5 | `tests/test_gold_adapter.py` |
| `llm.py` | P1 | 345 | Gọi model sinh: OpenAI Responses và endpoint kiểu OpenAI của Gemini; bảng giá | `ProviderConfig`, `ModelPrice`, `OpenAIResponsesLLM`, `OpenAICompatibleLLM`, `configured_generation_provider` | `adapters/egress.py`, `domain/answer/llm.py`, `domain/answer/models.py` | `app/generation.py`, `app/llm_budget.py` | `tests/test_m3_baseline_rag.py`, `tests/test_openai_provider.py` +1 |
| `parsers/gold_json.py` | P2 | 132 | Nhập tài liệu đã làm sạch từ danh mục đã duyệt vào ELT | `GoldJsonImporter`, `GoldEltInputStore`, `typed_gold_anchor` | `adapters/blobstore.py`, `adapters/gold.py`, `contracts/gold_locators.py` +1 | `jobs/elt.py`, `jobs/gold_integration.py`, `research/experiment_scripts/stage_a/cloud/b4_config_check.py` +12 | `tests/test_gold_integration.py`, `tests/test_phase11_semantic.py` |
| `parsers/html.py` | P2 | 234 | Parser HTML: lấy tiêu đề, đoạn, danh sách; bỏ script và phần tử chèn thêm | `HtmlParserAdapter` | `contracts/ids.py`, `contracts/locators.py`, `domain/knowledge/footnotes.py` +3 | `app/bootstrap.py`, `jobs/elt.py` | `tests/test_review_b1_b2.py`, `tests/test_v32_attempts.py` |
| `parsers/pdf.py` | P2 | 338 | Parser PDF bằng pdfplumber: dòng chữ, bảng có kẻ, ô gộp, vị trí trang | `PdfParserAdapter`, `PdfParserConfig` | `contracts/ids.py`, `contracts/locators.py`, `domain/knowledge/footnotes.py` +3 | `app/bootstrap.py`, `jobs/elt.py` | `tests/test_r3_table_detection.py`, `tests/test_v32_identity.py` |
| `parsers/sanitized_json.py` | P2 | 168 | Nhập JSON đã làm sạch, kiểm nguồn gốc và vị trí từng khối | `SanitizedJsonImporter`, `SanitizedRejected`, `PdfSourceLocator`, `HtmlSourceLocator`, `Cell` | `contracts/ids.py`, `contracts/locators.py` | `jobs/elt.py` | `tests/test_gold_adapter.py` |

### `src/sarag/storage/`: PostgreSQL

Vào: kết quả ELT hoặc vector câu hỏi. Ra: index, kết quả tìm.

| File | Ưu tiên | Dòng | Việc làm | Hàm, lớp chính | Dùng | Được dùng bởi | Test |
|---|---|---:|---|---|---|---|---|
| `migrations/0001_rag_foundation.sql` | P1 | 152 | Schema `rag`: tài liệu, chunk, vector, index | – | – | – | – |
| `migrations/0002_identity_revocation_replay.sql` | P2 | 173 | Định danh index, thu hồi, chống phát lại | – | – | – | – |
| `migrations/0003_sealed_content_integrity.sql` | P2 | 259 | Nội dung index đã niêm phong không sửa được; chỉ mục HNSW | – | – | – | – |
| `migrations/0004_index_lifecycle_boundary.sql` | P2 | 222 | Vòng đời index chỉ qua hàm | – | – | – | – |
| `migrations/0005_seal_approval_authority.sql` | P2 | 152 | Bảng phê duyệt niêm phong | – | – | – | – |
| `migrations/0006_seal_binding_verification.sql` | P3 | 230 | Đối chiếu phê duyệt với dữ liệu thật | – | – | – | – |
| `migrations/0007_exact_object_key.sql` | P3 | 181 | So chính xác vị trí object | – | – | – | – |
| `migrations/0008_seal_run_binding.sql` | P3 | 170 | Gắn niêm phong với đúng lượt chạy | – | – | – | – |
| `migrations/0009_llm_spend.sql` | P2 | 21 | Sổ chi tiêu model trả phí | – | – | – | – |
| `postgres.py` | P0 | 960 | PostgreSQL và pgvector: migration, vai trò, ghi index, tìm kiếm, kiểm quyền | `RagRepository`, `PgIndexSearch`, `MigrationError`, `RoleBootstrapError`, `IndexConflict` | `contracts/gold_locators.py`, `pipeline/chunkers.py`, `pipeline/config.py` +2 | `app/history_indexes.py`, `app/llm_budget.py`, `app/pg_rag.py` +17 | `tests/elt_allowlist.py`, `tests/test_gcp_storage_elt.py` +8 |

### `src/sarag/jobs/`: Job dựng index

Vào: manifest, allowlist đã ký. Ra: index niêm phong.

| File | Ưu tiên | Dòng | Việc làm | Hàm, lớp chính | Dùng | Được dùng bởi | Test |
|---|---|---:|---|---|---|---|---|
| `admission.py` | P1 | 378 | Allowlist có chữ ký Ed25519: kiểm trước mọi lần đọc tài liệu | `ApprovalPolicy`, `AdmissionDenied`, `RunBinding`, `AllowlistEntry`, `AllowlistPayload` | `contracts/ids.py`, `jobs/synthetic_registry.py` | `adapters/gold.py`, `jobs/approve.py`, `jobs/cli.py` +28 | `tests/elt_allowlist.py`, `tests/test_gcp_storage_elt.py` +5 |
| `approve.py` | P2 | 197 | Ghi phê duyệt niêm phong index bằng quyền riêng | `SealApproval`, `approve_seal`, `summary`, `approved_documents` | `contracts/ids.py`, `jobs/admission.py`, `jobs/elt.py` +2 | `jobs/cli.py`, `research/experiment_scripts/stage_a/local_baseline/e000_execution.py`, `research/experiment_scripts/stage_a/local_waves/wave1_completion/execute.py` +5 | `tests/elt_allowlist.py`, `tests/test_gold_integration.py` +3 |
| `cli.py` | P2 | 319 | Lệnh `sarag-job`: migrate, bootstrap-roles, approve-seal, elt, revoke | `load_pipeline`, `main` | `adapters/blobstore.py`, `jobs/admission.py`, `jobs/approve.py` +4 | `app/http.py`, `research/stage_a_harness/ckpt.py`, `research/stage_a_harness/tests/fixtures.py` | `tests/elt_allowlist.py`, `tests/test_gcp_pipeline.py` +7 |
| `elt.py` | P0 | 680 | Dựng index: kiểm duyệt, đọc, parse, chunk, embedding, niêm phong | `DocumentMetadata`, `SourceDocument`, `SourceManifest`, `EltResult`, `parser_key` | `adapters/blobstore.py`, `adapters/gold.py`, `adapters/parsers/gold_json.py` +11 | `jobs/approve.py`, `jobs/cli.py`, `jobs/gold_integration.py` +13 | `tests/elt_allowlist.py`, `tests/test_gcp_storage_elt.py` +8 |
| `gold_integration.py` | P3 | 80 | Tạo hồ sơ chưa ký để thử tích hợp dữ liệu đã làm sạch | `integration_controls`, `manifest_bytes` | `adapters/gold.py`, `adapters/parsers/gold_json.py`, `contracts/ids.py` +3 | `research/experiment_scripts/stage_a/cloud/b4_config_check.py`, `research/experiment_scripts/stage_a/cloud/e000_real_inputs.py`, `research/experiment_scripts/stage_a/cloud/make_b2_synthetic.py` +6 | `tests/test_gold_integration.py`, `tests/test_phase11_semantic.py` |
| `gold_pilot.py` | P3 | 571 | Chạy thử ELT cục bộ, dừng sau bước parse | `PilotRuntime`, `propose_allowlist`, `gold_citation_descriptors`, `run_gold_pilot`, `main` | `adapters/gold.py`, `adapters/gold_release.py`, `contracts/ids.py` +1 | – | `tests/test_gold_pilot.py` |
| `synthetic_registry.py` | P3 | 82 | Nhận diện fixture tổng hợp theo SHA-256 | `all_synthetic` | – | `app/pg_rag.py`, `jobs/admission.py` | `tests/test_phase9c_remediation.py` |

### `src/sarag/contracts/`: Hợp đồng dữ liệu

| File | Ưu tiên | Dòng | Việc làm | Hàm, lớp chính | Dùng | Được dùng bởi | Test |
|---|---|---:|---|---|---|---|---|
| `envelope.py` | P3 | 18 | Vỏ request có phiên bản | `RequestEnvelope` | `contracts/ids.py` | – | `tests/test_m0_contracts.py` |
| `errors.py` | P2 | 142 | Mã lỗi công khai và cấu trúc lỗi | `ContractError`, `ImmutablePayloadConflict`, `IllegalTransitionError`, `ErrorEnvelope`, `ErrorCode` | `contracts/ids.py` | `app/bootstrap.py`, `app/cli.py`, `app/errors.py` +19 | `tests/test_m0_contracts.py`, `tests/test_m2a_index_build.py` +15 |
| `gold_locators.py` | P2 | 156 | Tọa độ trích dẫn chính xác của tài liệu đã làm sạch | `GoldCitationIdentity`, `GoldBox`, `GoldPhysicalLocator`, `GoldCellAddress`, `GoldCitationLocator` | `contracts/ids.py` | `adapters/parsers/gold_json.py`, `contracts/locators.py`, `jobs/elt.py` +1 | `tests/test_gold_integration.py` |
| `ids.py` | P2 | 60 | JSON chuẩn hóa, SHA-256 và định danh xác định | `sha256_hex`, `canonical_json`, `content_id`, `new_uuid4` | – | `adapters/artifact_store.py`, `adapters/gold.py`, `adapters/gold_release.py` +69 | `tests/test_gold_adapter.py`, `tests/test_gold_integration.py` +13 |
| `locators.py` | P2 | 117 | Vị trí trong PDF, HTML, XLSX; phép so chứa và giao nhau | `PdfLocator`, `HtmlLocator`, `BBox`, `XlsxLocator`, `canonical_locator_set` | `contracts/gold_locators.py`, `contracts/ids.py` | `adapters/parsers/html.py`, `adapters/parsers/pdf.py`, `adapters/parsers/sanitized_json.py` +9 | `tests/test_gold_integration.py`, `tests/test_m0_contracts.py` +14 |

### `web/app/api/`: Route server của web

Vào: request của trình duyệt. Ra: JSON.

| File | Ưu tiên | Dòng | Việc làm | Hàm, lớp chính | Dùng | Được dùng bởi | Test |
|---|---|---:|---|---|---|---|---|
| `account/route.ts` | P2 | 33 | DELETE: xóa tài khoản và toàn bộ dữ liệu | `DELETE` | `lib/auth.ts`, `lib/server/api.ts`, `lib/server/db.ts` +1 | – | – |
| `auth/[...nextauth]/route.ts` | P2 | 5 | Route của NextAuth | – | `lib/auth.ts` | – | – |
| `chat/route.ts` | P0 | 230 | POST: chuỗi kiểm tra, giữ hạn mức, gọi provider, lưu hội thoại | `POST` | `lib/auth.ts`, `lib/chat/answer-provenance.mjs`, `lib/chat/guest-ref.mjs` +13 | – | – |
| `health/route.ts` | P3 | 11 | GET: báo tiến trình web còn sống | `GET` | – | – | – |
| `saved/route.ts` | P2 | 66 | GET, POST, DELETE: chương trình đã lưu | `GET`, `POST`, `DELETE` | `lib/auth.ts`, `lib/r3/snapshot.ts`, `lib/server/api.ts` +2 | – | – |
| `threads/[id]/route.ts` | P2 | 74 | GET, DELETE: một hội thoại; kiểm lại nguồn trước khi trả | `GET`, `DELETE` | `lib/auth.ts`, `lib/chat/answer-provenance.mjs`, `lib/chat/rag-provider.mjs` +3 | – | – |
| `threads/route.ts` | P2 | 37 | GET, DELETE: danh sách hội thoại | `GET`, `DELETE` | `lib/auth.ts`, `lib/server/api.ts`, `lib/server/db.ts` +1 | – | – |

### `web/app/`: Trang và component

Vào: snapshot, phiên. Ra: giao diện.

| File | Ưu tiên | Dòng | Việc làm | Hàm, lớp chính | Dùng | Được dùng bởi | Test |
|---|---|---:|---|---|---|---|---|
| `admin.css` | P3 | 200 | CSS của màn hình quản trị chỉ đọc | – | – | – | – |
| `globals.css` | P2 | 315 | CSS chung: màu, chữ, bố cục | – | – | – | – |
| `layout.tsx` | P2 | 36 | Khung HTML chung và metadata trang | `RootLayout` | – | – | – |
| `page.tsx` | P0 | 60 | Trang chính: đọc phiên, lọc dữ liệu công khai, dựng `R3App` | `Home` | `app/r3/App.tsx`, `lib/auth.ts`, `lib/chat/provider.mjs` +5 | – | – |
| `privacy/page.tsx` | P2 | 134 | Trang chính sách dữ liệu | `PrivacyPage` | `app/r3/Legal.tsx` | – | – |
| `r3/Admin.tsx` | P3 | 367 | Màn hình quản trị chỉ đọc | `Sources`, `SourceDetail`, `Approval`, `Builds`, `AdminNav` | `app/r3/App.tsx`, `app/r3/ui.tsx`, `lib/r3/model.ts` | `app/r3/App.tsx` | – |
| `r3/App.tsx` | P0 | 125 | Component gốc phía trình duyệt; nối controller với React | `R3App` | `app/r3/Admin.tsx`, `app/r3/Chat.tsx`, `app/r3/Dialogs.tsx` +5 | `app/page.tsx`, `app/r3/Admin.tsx`, `app/r3/Shell.tsx` +1 | – |
| `r3/Chat.tsx` | P0 | 473 | Màn hình hỏi đáp và câu trả lời có trích dẫn | `Chat` | `app/r3/controller.ts`, `app/r3/ui.tsx`, `lib/chat/provenance.mjs` +5 | `app/r3/App.tsx` | – |
| `r3/Dialogs.tsx` | P1 | 229 | Ngăn nguồn và các hộp thoại | `Drawer`, `Help` | `app/r3/controller.ts`, `app/r3/ui.tsx`, `lib/r3/evidence.mjs` +1 | `app/r3/App.tsx` | – |
| `r3/Learner.tsx` | P1 | 239 | Khám phá, chi tiết chương trình, danh sách đã lưu | `Explore`, `Detail`, `fold` | `app/r3/ui.tsx`, `lib/r3/deadline.mjs`, `lib/r3/model.ts` | `app/r3/App.tsx` | – |
| `r3/Legal.tsx` | P3 | 43 | Khung chung của hai trang pháp lý | `ContactText`, `LegalPage` | – | `app/privacy/page.tsx`, `app/terms/page.tsx` | – |
| `r3/Shell.tsx` | P1 | 117 | Khung giao diện: thanh bên, menu, thanh trên | `TopBar`, `Sidebar` | `app/r3/App.tsx`, `app/r3/ui.tsx`, `lib/r3/model.ts` | `app/r3/App.tsx` | – |
| `r3/controller.ts` | P0 | 720 | Trạng thái phiên, định tuyến theo hash, xử lý sự kiện, gọi API | `Controller` | `lib/chat/chat-client.mjs`, `lib/chat/provenance.mjs`, `lib/r3/evidence.mjs` +1 | `app/r3/App.tsx`, `app/r3/Chat.tsx`, `app/r3/Dialogs.tsx` +1 | – |
| `r3/ui.tsx` | P2 | 67 | Thành phần giao diện nhỏ dùng chung | `Btn`, `Ic`, `Tag`, `TierTag`, `FilterSelect` | `app/r3/App.tsx`, `app/r3/controller.ts`, `lib/r3/model.ts` | `app/r3/Admin.tsx`, `app/r3/App.tsx`, `app/r3/Chat.tsx` +3 | – |
| `terms/page.tsx` | P2 | 74 | Trang điều khoản | `TermsPage` | `app/r3/Legal.tsx` | – | – |

### `web/lib/chat/`: Chat: request, provider, lịch sử

| File | Ưu tiên | Dòng | Việc làm | Hàm, lớp chính | Dùng | Được dùng bởi | Test |
|---|---|---:|---|---|---|---|---|
| `answer-provenance.mjs` | P1 | 185 | Lưu và kiểm danh sách nguồn của câu trả lời cũ | `dependenciesOf`, `storedDependencies`, `historyTurn`, `historyFor`, `fitRagHistory` | – | `app/api/chat/route.ts`, `app/api/threads/[id]/route.ts`, `lib/chat/guest-ref.mjs` +1 | `tests/pda.test.mjs`, `tests/pfr.test.mjs` +2 |
| `chat-client.mjs` | P1 | 96 | Trình duyệt gọi API và phân loại kết quả | `validGenAnswer`, `validRagChat`, `classifyChatResponse`, `guestHistory`, `sendChat` | `lib/chat/provenance.mjs`, `lib/r3/ask-client.mjs` | `app/r3/controller.ts`, `lib/r3/model.ts` | `tests/ask-client.test.mjs`, `tests/pda.test.mjs` +4 |
| `guest-ref.mjs` | P2 | 64 | Dấu niêm phong để khách hỏi nhiều lượt mà không lưu server | `signGuestRef`, `verifyGuestRef` | `lib/chat/answer-provenance.mjs` | `app/api/chat/route.ts`, `lib/chat/policy.mjs` | `tests/pda.test.mjs`, `tests/pfr.test.mjs` |
| `policy.mjs` | P1 | 126 | Kiểm request chat, cắt lịch sử, dựng ngữ cảnh chương trình | `parseChatRequest`, `trimHistory`, `programmeContext`, `systemFor` | `lib/chat/guest-ref.mjs` | `app/api/chat/route.ts` | `tests/multi-llm.test.mjs`, `tests/pda.test.mjs` +6 |
| `profile-provider.mjs` | P3 | 6 | Chỗ gắn provider giả lúc build | `profileProvider` | – | `lib/chat/provider.mjs` | – |
| `provenance.mjs` | P2 | 32 | Nhãn bắt buộc theo từng provider | `labelsFor`, `provenanceMatches`, `provenanceOf` | – | `app/api/chat/route.ts`, `app/r3/Chat.tsx`, `app/r3/controller.ts` +1 | `tests/phase9c-remediation.test.mjs` |
| `provider-error.mjs` | P3 | 19 | Kiểu lỗi provider | `ProviderError` | – | `lib/chat/provider.mjs`, `lib/chat/rag-provider.mjs`, `lib/chat/synthetic-double.mjs` | `tests/d2-uat.test.mjs`, `tests/phase9c-remediation.test.mjs` |
| `provider.mjs` | P2 | 232 | Chọn provider; gọi Gemini, OpenAI trực tiếp | `estimateOpenAICost`, `modelAllowed`, `mapGeminiError`, `createGeminiProvider`, `readGeminiResponse` | `lib/chat/profile-provider.mjs`, `lib/chat/provider-error.mjs`, `lib/chat/rag-provider.mjs` +1 | `app/api/chat/route.ts`, `app/page.tsx`, `scripts/gcp-llm-smoke.mjs` | `tests/multi-llm.test.mjs`, `tests/phase7.test.mjs` +4 |
| `rag-provider.mjs` | P0 | 234 | Gọi API `/api/v1/answer` và kiểm kết quả trả về | `disclosedEnv`, `mapAnswerFailure`, `publicAnswer`, `createProvenanceCheck`, `createRagProvider` | `lib/assertion.mjs`, `lib/chat/answer-provenance.mjs`, `lib/chat/provider-error.mjs` +2 | `app/api/chat/route.ts`, `app/api/threads/[id]/route.ts`, `lib/chat/provider.mjs` | `tests/d2-uat.test.mjs`, `tests/pfr.test.mjs` +4 |
| `synthetic-double.mjs` | P3 | 67 | Provider giả của bản dữ liệu tổng hợp | `createSyntheticDouble` | `lib/chat/provider-error.mjs` | – | `tests/phase7.test.mjs` |

### `web/lib/server/`: Hạn mức, database, bảo mật

| File | Ưu tiên | Dòng | Việc làm | Hàm, lớp chính | Dùng | Được dùng bởi | Test |
|---|---|---:|---|---|---|---|---|
| `api.ts` | P2 | 41 | Hàm chung của route: kiểm origin, đọc JSON, trả lỗi | `fail`, `storeUnavailable`, `ok`, `unauthenticated`, `originGuard` | `lib/origin.mjs`, `lib/server/body.mjs` | `app/api/account/route.ts`, `app/api/chat/route.ts`, `app/api/saved/route.ts` +2 | – |
| `body.mjs` | P3 | 28 | Đọc body có giới hạn byte | `readBounded` | – | `lib/server/api.ts`, `lib/server/egress.mjs` | `tests/phase9c-security.test.mjs` |
| `client-identity.mjs` | P1 | 58 | Xác định địa chỉ khách có đáng tin hay không | `onNetlifyRuntime`, `identityMode`, `clientIdentity` | – | `app/api/chat/route.ts` | `tests/v12-security.test.mjs` |
| `db.ts` | P2 | 38 | Pool PostgreSQL của web | `getDb` | – | `app/api/account/route.ts`, `app/api/chat/route.ts`, `app/api/saved/route.ts` +4 | – |
| `dispatch.mjs` | P0 | 67 | Đường duy nhất từ giữ chỗ hạn mức đến lần gọi model | `runReserved` | `lib/server/ratelimit.mjs` | `app/api/chat/route.ts`, `scripts/gcp-llm-smoke.mjs` | `tests/v12-dispatch.test.mjs` |
| `egress.mjs` | P2 | 65 | Kênh HTTP ra ngoài của web | `EgressError`, `destinationAllowed`, `egressFetch`, `jsonOf` | `lib/server/body.mjs` | `lib/chat/provider.mjs`, `lib/chat/rag-provider.mjs`, `lib/server/gcp-id-token.mjs` | `tests/phase9c-remediation.test.mjs` |
| `gcp-id-token.mjs` | P2 | 59 | Lấy ID token Cloud Run để gọi API riêng tư | `idTokenFor`, `backendIamHeaders`, `_clearIdTokenCache` | `lib/server/egress.mjs` | `lib/chat/rag-provider.mjs`, `scripts/gcp-llm-smoke.mjs`, `scripts/phase7-functional.mjs` | `tests/gcp.test.mjs`, `tests/phase9c-remediation.test.mjs` |
| `ratelimit.mjs` | P0 | 355 | Giới hạn lượt, ngân sách token, slot đồng thời, quyết toán | `limitsFromEnv`, `subjectKey`, `dayOf`, `serverNow`, `geminiQuota` | – | `app/api/chat/route.ts`, `lib/server/dispatch.mjs`, `scripts/gcp-llm-smoke.mjs` | `tests/v12-dispatch.test.mjs`, `tests/v12-security.e2e.test.mjs` +4 |
| `signin.mjs` | P3 | 12 | Quy tắc email được đăng nhập | `maySignIn` | – | `lib/auth.ts` | `tests/legal.e2e.test.mjs`, `tests/v12-unit.test.mjs` |
| `store.mjs` | P1 | 173 | SQL của tài khoản, hội thoại, chương trình đã lưu | `isUuid`, `upsertGoogleUser`, `findUser`, `deleteUser`, `listSaved` | – | `app/api/account/route.ts`, `app/api/chat/route.ts`, `app/api/saved/route.ts` +4 | `tests/legal.e2e.test.mjs`, `tests/local-server.mjs` +5 |

### `web/lib/r3/`: Dữ liệu Khám phá và hiển thị câu trả lời

| File | Ưu tiên | Dòng | Việc làm | Hàm, lớp chính | Dùng | Được dùng bởi | Test |
|---|---|---:|---|---|---|---|---|
| `ask-client.mjs` | P1 | 183 | Kiểm cấu trúc câu trả lời trước khi hiển thị; đọc vị trí trích dẫn | `validApiAnswer`, `locatorText` | – | `app/r3/Chat.tsx`, `lib/chat/chat-client.mjs`, `lib/r3/evidence.mjs` +1 | `tests/ask-client.test.mjs`, `tests/d2-evidence.test.mjs` +1 |
| `content.ts` | P3 | 12 | Chọn bộ dữ liệu lúc build | – | – | `app/page.tsx`, `lib/r3/snapshot.ts` | – |
| `deadline.mjs` | P1 | 195 | Quy tắc hiển thị hạn nộp dùng chung mọi màn hình | `todayIso`, `dateVi`, `isDeadlineQuestion`, `classifiedDates`, `deadlineDates` | – | `app/api/chat/route.ts`, `app/r3/Chat.tsx`, `app/r3/Learner.tsx` | `tests/d2-deadline.test.mjs`, `tests/d2-evidence.test.mjs` |
| `evidence.mjs` | P1 | 146 | Cách trình bày đoạn trích, tên nguồn và ghi chú trích dẫn | `citationTitle`, `readableExcerpt`, `locationSummary`, `technicalLocators`, `supportedFacts` | `lib/r3/ask-client.mjs` | `app/api/chat/route.ts`, `app/r3/Chat.tsx`, `app/r3/Dialogs.tsx` +1 | `tests/beta4.test.mjs`, `tests/d2-evidence.test.mjs` |
| `metadata.mjs` | P2 | 163 | Schema dữ liệu HUST và phép lọc theo người xem | `linkAuditOf`, `checkUrlPolicy`, `validateSnapshot`, `projectSnapshot`, `exportSnapshot` | `lib/r3/safe-url.mjs` | `lib/r3/snapshot.ts`, `scripts/check-r3-metadata.mjs`, `scripts/export-r3-metadata.mjs` +1 | `tests/emit-model.mjs`, `tests/metadata.test.mjs` +4 |
| `model.ts` | P1 | 449 | Bảng tra chương trình, kỳ, nguồn; phân loại câu hỏi; phạm vi lượt hỏi | `dateText`, `textOrUnverified`, `citeArg`, `chatBackend`, `scopeStamp` | `lib/chat/chat-client.mjs`, `lib/r3/ask-client.mjs` | `app/page.tsx`, `app/r3/Admin.tsx`, `app/r3/App.tsx` +7 | – |
| `premise.mjs` | P2 | 39 | Câu giải thích khi tiền đề của câu hỏi sai | `premiseLines` | – | `app/r3/Chat.tsx` | `tests/pda.test.mjs` |
| `publication.mjs` | P1 | 170 | Cổng công bố: chỉ dữ liệu được owner duyệt mới ra ngoài | `validatePublication`, `publicProjection`, `publicationDecision`, `publicationEnforced` | – | `lib/r3/snapshot.ts`, `lib/r3/source-titles.mjs`, `scripts/check-r3-metadata.mjs` +2 | `tests/emit-model.mjs`, `tests/phase7.test.mjs` +4 |
| `safe-url.mjs` | P2 | 24 | Chỉ cho liên kết công khai, sạch tham số truy cập | `publicLink` | – | `lib/r3/metadata.mjs` | `tests/safe-url.test.mjs` |
| `snapshot.ts` | P1 | 56 | Nạp dữ liệu Khám phá phía server | `PublicationUnavailable`, `publicSnapshot`, `loadSnapshot`, `pendingSnapshot` | `lib/r3/content.ts`, `lib/r3/metadata.mjs`, `lib/r3/model.ts` +2 | `app/api/chat/route.ts`, `app/api/saved/route.ts`, `app/page.tsx` | – |
| `source-titles.mjs` | P3 | 16 | Tên hiển thị của nguồn | `visibleTitles` | `lib/r3/publication.mjs` | `lib/r3/snapshot.ts` | `tests/beta4.test.mjs` |

### `web/lib/`: Xác thực và Origin

| File | Ưu tiên | Dòng | Việc làm | Hàm, lớp chính | Dùng | Được dùng bởi | Test |
|---|---|---:|---|---|---|---|---|
| `assertion.mjs` | P1 | 52 | Web ký assertion HS256 gửi API | `signAssertion`, `isInvited` | – | `lib/auth.ts`, `lib/chat/rag-provider.mjs`, `scripts/smoke-api.mjs` | `tests/assertion.test.mjs`, `tests/phase8.test.mjs` |
| `auth.ts` | P1 | 110 | Cấu hình đăng nhập Google; tìm người dùng hiện tại | `currentViewer`, `isAdminPreview` | `lib/assertion.mjs`, `lib/server/db.ts`, `lib/server/signin.mjs` +1 | `app/api/account/route.ts`, `app/api/auth/[...nextauth]/route.ts`, `app/api/chat/route.ts` +4 | – |
| `origin.mjs` | P1 | 49 | Kiểm Origin chống CSRF | `canonicalOrigin`, `checkSameOrigin` | – | `lib/server/api.ts` | `tests/origin.test.mjs` |

### `web/netlify/`: Migration của web

| File | Ưu tiên | Dòng | Việc làm | Hàm, lớp chính | Dùng | Được dùng bởi | Test |
|---|---|---:|---|---|---|---|---|
| `database/migrations/20261106120000_v1_2_user_data.sql` | P1 | 57 | Bảng người dùng, hội thoại, đã lưu, bộ đếm | – | – | – | – |
| `database/migrations/20261115090000_v1_2_budget_reservations.sql` | P2 | 26 | Bảng ngân sách ngày và giữ chỗ | – | – | – | – |
| `database/migrations/20261116090000_v1_2_global_provider_slots.sql` | P2 | 29 | Slot đồng thời toàn hệ thống | – | – | – | – |
| `database/migrations/20261123090000_v1_2_dispatch_state.sql` | P2 | 20 | Trạng thái DISPATCHED của giữ chỗ | – | – | – | – |

### `web/scripts/`: Script build và vận hành web

| File | Ưu tiên | Dòng | Việc làm | Hàm, lớp chính | Dùng | Được dùng bởi | Test |
|---|---|---:|---|---|---|---|---|
| `access-markers.mjs` | P3 | 3 | Dấu hiệu liên kết có quyền truy cập | – | – | `scripts/check-r3-metadata.mjs` | `tests/r3.e2e.test.mjs` |
| `check-r3-metadata.mjs` | P2 | 109 | Cổng kiểm dữ liệu trước và sau build | – | `lib/r3/metadata.mjs`, `lib/r3/publication.mjs`, `scripts/access-markers.mjs` +3 | – | – |
| `content-profile.mjs` | P3 | 30 | Các bộ dữ liệu lúc build | `contentProfile` | `scripts/deploy-gate.mjs` | `scripts/check-r3-metadata.mjs`, `scripts/select-content-profile.mjs` | `tests/phase7.test.mjs` |
| `deploy-gate.mjs` | P3 | 34 | Gọi cổng kiểm Python khi build để triển khai | `isDeployBuild`, `runDeployGate` | – | `scripts/check-r3-metadata.mjs`, `scripts/content-profile.mjs` | – |
| `export-r3-metadata.mjs` | P3 | 73 | Xuất dữ liệu Khám phá theo schema | – | `lib/r3/metadata.mjs`, `scripts/snapshot-digest.mjs` | – | – |
| `gcp-llm-smoke.mjs` | P3 | 140 | Job thử gọi model của người vận hành | – | `lib/chat/provider.mjs`, `lib/server/dispatch.mjs`, `lib/server/gcp-id-token.mjs` +1 | – | – |
| `make-dev-synthetic.mjs` | P3 | 309 | Sinh bộ dữ liệu tổng hợp | `build` | `lib/r3/metadata.mjs`, `lib/r3/publication.mjs`, `scripts/snapshot-digest.mjs` | – | – |
| `migrate.mjs` | P2 | 80 | Áp migration web lên PostgreSQL | `migrate` | – | – | `tests/gcp.test.mjs` |
| `ops-modules.mjs` | P3 | 32 | Gom module cho script vận hành trong image | – | – | – | – |
| `phase7-functional.mjs` | P3 | 215 | Kiểm chức năng trên bản dữ liệu tổng hợp | – | `lib/server/gcp-id-token.mjs` | – | – |
| `propose-publication.mjs` | P3 | 57 | Tạo đề xuất công bố, không tự duyệt | – | `lib/r3/publication.mjs` | – | – |
| `select-content-profile.mjs` | P3 | 41 | Chọn bộ dữ liệu cho image | – | `scripts/content-profile.mjs` | – | – |
| `smoke-api.mjs` | P3 | 72 | Smoke API bằng assertion của web | – | `lib/assertion.mjs` | – | – |
| `snapshot-digest.mjs` | P3 | 67 | Tính digest của snapshot | `snapshotDigest`, `checkManifest` | – | `scripts/check-r3-metadata.mjs`, `scripts/export-r3-metadata.mjs`, `scripts/make-dev-synthetic.mjs` | `tests/deploy-gate.fixture.mjs`, `tests/phase7.test.mjs` +1 |

### `web/`: Cấu hình web

| File | Ưu tiên | Dòng | Việc làm | Hàm, lớp chính | Dùng | Được dùng bởi | Test |
|---|---|---:|---|---|---|---|---|
| `next.config.mjs` | P2 | 42 | Cấu hình Next.js và header bảo mật | – | – | – | – |

### `scripts/`: Script của repository

| File | Ưu tiên | Dòng | Việc làm | Hàm, lớp chính | Dùng | Được dùng bởi | Test |
|---|---|---:|---|---|---|---|---|
| `check_repo_hygiene.py` | P2 | 474 | Cổng kiểm repository: không secret, không dữ liệu cấm | `tracked_files`, `index_bytes`, `snapshot_digest`, `check_r3_metadata`, `check_r3_worktree` | – | – | – |
| `compare_manifests.py` | P3 | 70 | So manifest giữa hai hệ điều hành | `main` | – | – | – |
| `generate_fixtures.py` | P3 | 814 | Sinh fixture tổng hợp | `fixed_uuid`, `expected_table`, `expected_note`, `t06`, `t36` | – | – | – |
| `product_corpus/build_index_package.py` | P3 | 20 | Tạo manifest và allowlist chưa ký cho 92 nguồn | – | `contracts/ids.py`, `jobs/gold_integration.py`, `pipeline/config.py` | – | – |
| `product_corpus/build_sanitized.py` | P2 | 50 | Tạo tài liệu sản phẩm đã che dữ liệu cá nhân | `title_locator` | – | – | – |
| `product_corpus/fetch_candidates.py` | P3 | 60 | Tải thông báo công khai và tài liệu đính kèm | `get`, `keep`, `body` | – | – | – |
| `product_corpus/parse_lib.py` | P2 | 117 | Parse HTML, PDF và che dữ liệu cá nhân của 13 nguồn mới | `clean`, `mask`, `html_blocks`, `box`, `pdf_blocks` | – | – | – |
| `product_corpus/product_catalog.py` | P3 | 29 | Dựng danh mục 92 nguồn | `catalog`, `sanitized_bytes` | `adapters/gold.py`, `adapters/gold_release.py` | – | – |
| `product_corpus/product_ids.py` | P3 | 1 | Bảng mã nguồn sản phẩm | – | – | – | – |
| `product_corpus/technical_qa.py` | P3 | 65 | Kiểm kỹ thuật tài liệu đã tạo | `load` | `app/generation.py`, `app/pg_rag.py`, `app/product_scope.py` +1 | – | – |
| `release/check_package.py` | P3 | 164 | Kiểm gói mã nguồn theo danh sách cho phép | `check`, `main` | – | – | – |
| `research_checks.py` | P2 | 118 | Chạy self-test nghiên cứu không cần dữ liệu | `provenance_problems`, `run`, `main` | – | – | – |
| `verify_gold_adapter.py` | P3 | 249 | Kiểm adapter dữ liệu đã làm sạch | `need`, `check_synthetic`, `audit_citations`, `verify_corpus`, `main` | `adapters/gold.py`, `adapters/gold_release.py`, `contracts/ids.py` | – | – |

## Test

| File | Kiểm gì |
|---|---|
| `tests/conftest.py` | Fixture dùng chung và báo cáo hợp đồng |
| `tests/contract_catalog.py` | Danh mục mã test hợp đồng |
| `tests/elt_allowlist.py` | Tạo khóa và allowlist dùng một lần cho test |
| `tests/test_cli.py` | Lệnh `sarag` và manifest giữa hai hệ điều hành |
| `tests/test_d1_runtime_readiness.py` | `/ready`, preload index và model |
| `tests/test_d2_citation_support.py` | Đối chiếu ngày, số tiền; gắn nhãn; chọn đoạn trích |
| `tests/test_gcp_pipeline.py` | Cấu hình, chunker, embedding, BM25, dense, RRF, context |
| `tests/test_gcp_storage_elt.py` | Migration, tìm kiếm pgvector, job ELT trên PostgreSQL thật |
| `tests/test_gold_adapter.py` | Đọc dữ liệu đã làm sạch, từ chối dữ liệu sai |
| `tests/test_gold_integration.py` | Danh tính và trích dẫn dữ liệu đã làm sạch |
| `tests/test_gold_pilot.py` | Lượt chạy thử ELT cục bộ |
| `tests/test_history_indexes.py` | Xác minh câu trả lời của index cũ |
| `tests/test_http_api.py` | Xác thực, phân quyền, giới hạn của API |
| `tests/test_m0_contracts.py` | Định danh, hash, lỗi, hướng phụ thuộc |
| `tests/test_m2a_index_build.py` | Dựng index sandbox |
| `tests/test_m2b_retrieval.py` | BM25, dense, RRF của sandbox |
| `tests/test_m3_baseline_rag.py` | Hỏi đáp có trích dẫn của sandbox |
| `tests/test_openai_provider.py` | OpenAI, sổ chi tiêu, chuyển sang Gemini |
| `tests/test_pc07_chunking.py` | Chunk xác định, trong phạm vi cho phép |
| `tests/test_phase11_semantic.py` | Embedding ngữ nghĩa với model giả |
| `tests/test_phase7_synthetic.py` | Bộ dữ liệu tổng hợp ở phía RAG |
| `tests/test_phase8_unified_answer.py` | Luồng `/api/v1/answer` không cần database |
| `tests/test_phase9c_focused.py` | Index niêm phong bất biến; thu hồi nguồn |
| `tests/test_phase9c_remediation.py` | Hồi quy các sửa đổi bảo mật C1–C6 |
| `tests/test_product_premise.py` | Phát hiện tiền đề sai |
| `tests/test_product_scope.py` | Giới hạn phạm vi chương trình, kỳ, quốc gia |
| `tests/test_product_warm_embedder.py` | Nạp trước bộ mã hóa câu hỏi |
| `tests/test_r3_table_detection.py` | Bảng PDF không rõ lưới bị chặn |
| `tests/test_r6_table_evidence.py` | Bằng chứng từ bảng gộp ô |
| `tests/test_rb5_chunk_identity.py` | Định danh chunk |
| `tests/test_reader_lifecycle.py` | Lỗi mở kết nối không để lại cache dở |
| `tests/test_release_gate.py` | Cổng kiểm gói mã nguồn |
| `tests/test_repo_hygiene_r3.py` | Quy tắc dữ liệu Khám phá của cổng hygiene |
| `tests/test_research_runs.py` | Biên nhận thí nghiệm |
| `tests/test_review_b1_b2.py` | Hồi quy: HTML chèn lồng, hồ sơ QA |
| `tests/test_review_b3_rb.py` | Hồi quy: loại trừ một phần, duyệt thủ công |
| `tests/test_review_b4.py` | Hồi quy: cảnh báo chưa xử lý không được vào index |
| `tests/test_security_phase9c.py` | Hồi quy bảo mật phía Python |
| `tests/test_t03_t04_registry_integrity.py` | Sổ nguồn và SHA-256 |
| `tests/test_t05_t25_parser_states.py` | File hỏng, vòng đời parse |
| `tests/test_t06_t36_tables.py` | Bảng gộp ô, chú thích qua trang |
| `tests/test_t32_html.py` | HTML có phần tử do tiện ích chèn |
| `tests/test_v32_admission.py` | Cổng cho phép ở phía server |
| `tests/test_v32_attempts.py` | Thử lại có giới hạn |
| `tests/test_v32_identity.py` | Định danh và idempotency |
| `tests/test_v32_qa_errors.py` | Đánh giá QA và mã lỗi |
| `web/tests/ask-client.test.mjs` | Cấu trúc câu trả lời, vị trí trích dẫn |
| `web/tests/assertion.test.mjs` | Ký assertion |
| `web/tests/beta4.test.mjs` | Hồi quy giao diện beta.4 |
| `web/tests/classifier-audit-cases.mjs` | Dữ liệu kiểm bộ phân loại câu hỏi |
| `web/tests/d2-deadline.test.mjs` | Quy tắc hạn nộp |
| `web/tests/d2-evidence.test.mjs` | Trình bày bằng chứng |
| `web/tests/d2-uat.test.mjs` | Hồi quy cold start |
| `web/tests/deploy-gate.fixture.mjs` | Dữ liệu giả cho cổng triển khai |
| `web/tests/deploy-gate.test.mjs` | Cổng kiểm dữ liệu khi build |
| `web/tests/emit-model.mjs` | Biên dịch `model.ts` cho test |
| `web/tests/fake-gemini.mjs` | Máy chủ Gemini giả |
| `web/tests/gcp.test.mjs` | ID token, migration, Dockerfile |
| `web/tests/history-lifecycle.test.mjs` | Đổi hội thoại khi request đang chờ |
| `web/tests/hust-snapshot.mjs` | Kiểm có snapshot HUST hay không |
| `web/tests/legal.e2e.test.mjs` | E2E trang pháp lý |
| `web/tests/local-server.mjs` | Máy chủ demo cục bộ: web thật, database và API giả |
| `web/tests/metadata.test.mjs` | Schema dữ liệu HUST |
| `web/tests/multi-llm.test.mjs` | Chọn và gọi nhiều provider |
| `web/tests/origin.test.mjs` | Kiểm Origin |
| `web/tests/pda.test.mjs` | Dấu niêm phong khách, câu báo tiền đề sai |
| `web/tests/perf-probe.mjs` | Đo hiệu năng thủ công |
| `web/tests/pfr.test.mjs` | Phạm vi chương trình, hỏi nhiều lượt |
| `web/tests/phase7.test.mjs` | Bộ dữ liệu tổng hợp |
| `web/tests/phase8.test.mjs` | Provider RAG phía web |
| `web/tests/phase9c-focused.test.mjs` | Nguồn của câu trả lời đã lưu |
| `web/tests/phase9c-remediation.test.mjs` | Hồi quy bảo mật phía web |
| `web/tests/phase9c-security.test.mjs` | Body, header, OAuth |
| `web/tests/r3-tables.test.mjs` | Bảng tra và định tuyến hash |
| `web/tests/r3.e2e.test.mjs` | E2E trang chính và quyền xem dữ liệu |
| `web/tests/rag-history.e2e.test.mjs` | E2E hội thoại RAG |
| `web/tests/route.e2e.test.mjs` | E2E kiểm Origin của `/api/chat` |
| `web/tests/safe-url.test.mjs` | Liên kết an toàn |
| `web/tests/sec01-gate.test.mjs` | Cổng công bố |
| `web/tests/snapshot-digest.test.mjs` | Digest snapshot |
| `web/tests/ui-survey.mjs` | Chụp giao diện thủ công |
| `web/tests/v12-db.mjs` | Database cho test web |
| `web/tests/v12-dispatch.test.mjs` | Dispatch và quyết toán |
| `web/tests/v12-publication.test.mjs` | Dữ liệu công khai |
| `web/tests/v12-security.e2e.test.mjs` | E2E hạn mức với hai instance |
| `web/tests/v12-security.test.mjs` | Giữ chỗ ngân sách, định danh khách |
| `web/tests/v12-slots.test.mjs` | Slot đồng thời |
| `web/tests/v12-store.test.mjs` | Lưu trữ tài khoản |
| `web/tests/v12-unit.test.mjs` | Đăng nhập, chính sách chat, lỗi provider |
| `web/tests/v12.e2e.test.mjs` | E2E tài khoản và chat |
| `web/tests/v3_browser.py` | Kiểm giao diện trên trình duyệt thật |

## Nghiên cứu

Bảng theo Stage ở [`research/README.md`](../research/README.md). Các file nên đọc:

| File | Vai trò |
|---|---|
| [`research/stage_f/adaptive/pipeline.py`](../research/stage_f/adaptive/pipeline.py) | Pipeline Adaptive đã khóa |
| [`research/stage_f/adaptive/adapters.py`](../research/stage_f/adaptive/adapters.py) | Nạp model embedding, reranker |
| [`research/stage_f/scripts/router.py`](../research/stage_f/scripts/router.py) | Học ngưỡng, cross-fit |
| [`research/stage_f/scripts/analyze_fg.py`](../research/stage_f/scripts/analyze_fg.py) | Bootstrap, sign-flip, Holm |
| [`research/stage_g/scripts/analyze_g.py`](../research/stage_g/scripts/analyze_g.py) | Quyết định H1–H3, bootstrap theo cụm |
| [`research/stage_g/scripts/luna3.py`](../research/stage_g/scripts/luna3.py) | Trung vị ba lượt chấm |
| [`research/stage_e/scripts/select_e.py`](../research/stage_e/scripts/select_e.py) | Quy tắc chọn cấu hình cố định |
| [`research/experiment_scripts/stage_c/execution/stagec_gas.py`](../research/experiment_scripts/stage_c/execution/stagec_gas.py) | GAS |
| [`research/experiment_scripts/stage_a/local_baseline/e000_metrics.py`](../research/experiment_scripts/stage_a/local_baseline/e000_metrics.py) | nDCG, Recall, MRR |
| [`research/experiment_scripts/stage_b/br4_weighted_rrf.py`](../research/experiment_scripts/stage_b/br4_weighted_rrf.py) | Weighted RRF |
| [`research/stage_a_harness/reranker.py`](../research/stage_a_harness/reranker.py) | Cross-encoder |
| [`research/stage_a_harness/token_chunker.py`](../research/stage_a_harness/token_chunker.py) | Chunk theo token |
