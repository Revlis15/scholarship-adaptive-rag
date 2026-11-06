# Bàn giao ScholarLens

Nguồn tích hợp: lịch sử staging đến 59cc2af; delta backend/src/tests và công cụ ingestion từ worktree feat/hust-v21-ingestion; delta web từ feat/staging-app. Chỉ nhập source, tests, cấu hình và quyết định liên quan; không nhập corpus, Gold, môi trường, ZIP hay tài liệu review trung gian.

Gate metadata staging được giữ nguyên, bổ sung real_data_problem của ingestion. Regression có tests/test_repo_hygiene_r3.py và tests/test_ingestion_v21.py, kiểm tra từ chối metadata sai digest/quyết định và corpus/HTML thật ngoài fixtures.

Validation local: Ruff, format, Mypy; 1135 backend tests pass, 45 skip vì không phân phối corpus riêng; 120 frontend unit tests và 45 integration tests pass; production build và metadata artifact gate pass. Không khẳng định Gemini/OAuth production hay corpus RAG thật đã được kiểm chứng. Gitleaks staged phát hiện test key giả; đổi cách tạo signing material giả, không miễn trừ rule.

Giữ cấu trúc package và lịch sử commit. README cũ giữ tại docs/development/LEGACY_README.md. README chính tiếng Việt phân biệt synthetic baseline, metadata và chat Gemini riêng.
