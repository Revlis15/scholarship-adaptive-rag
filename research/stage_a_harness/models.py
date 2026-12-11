"""Stage A retrieval model pins (G-6a). Expected hashes come from the local verified receipts:
E5 every file (e000_model_source_integrity.json); BGE-M3 and Qwen3 the weight file
(wave1_completion/wave2_unsigned/model_preflight.json). Every other file is verified at fetch time
against the Hugging Face tree of the exact revision (LFS SHA-256 or git blob id)."""

QWEN_QUERY = "Instruct: Given a web search query, retrieve relevant passages that answer the query\nQuery: "

MODELS = {
    "intfloat/multilingual-e5-small": {
        "revision": "614241f622f53c4eeff9890bdc4f31cfecc418b3", "dimension": 384, "max_seq_length": 512,
        "query_prefix": "query: ", "passage_prefix": "passage: ", "batch_size": 4, "groups": ["E000", "E011S", "E011O", "E001", "E002R"],
        "files": {
            "1_Pooling/config.json": "987f7a67a38fa564c849bb5d277c52ab9088a84368fc0be31a354125aebb12a0",
            "config.json": "69137736cab8b8903a07fe8afaafdda25aac55415a12a55d1bffa9f581abf959",
            "model.safetensors": "1a55775f53449dac10a2bcbc312469fac40b96d53198c407081a831f81c98477",
            "modules.json": "c6e29747481e8b5dd2b58401966aeac910de39092f90cda9a704b1545f902b04",
            "sentence_bert_config.json": "948201d8329907aae938fa62f9ceeed53f5694dacc2b87b9f3b78b37ee986529",
            "sentencepiece.bpe.model": "cfc8146abe2a0488e9e2a0c56de7952f7c11ab059eca145a0a727afce0db2865",
            "special_tokens_map.json": "d05497f1da52c5e09554c0cd874037a083e1dc1b9cfd48034d1c717f1afc07a7",
            "tokenizer.json": "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
            "tokenizer_config.json": "a1d6bc8734a6f635dc158508bef000f8e2e5a759c7d92f984b2c86e5ff53425b",
        },
    },
    "BAAI/bge-m3": {
        "revision": "57aacf8560157b7c1d4f771ce1a199877aeeec74", "dimension": 1024, "max_seq_length": 512,
        "query_prefix": "", "passage_prefix": "", "batch_size": 4, "groups": ["E004M", "E021O", "E021H", "E021T"],
        "files": {
            "1_Pooling/config.json": None, "config.json": None, "config_sentence_transformers.json": None,
            "model.safetensors": "993b2248881724788dcab8c644a91dfd63584b6e5604ff2037cb5541e1e38e7e",
            "modules.json": None, "sentence_bert_config.json": None, "sentencepiece.bpe.model": None,
            "special_tokens_map.json": None, "tokenizer.json": None, "tokenizer_config.json": None,
        },
    },
    "Qwen/Qwen3-Embedding-0.6B": {
        "revision": "97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3", "dimension": 1024, "max_seq_length": 512,
        "query_prefix": QWEN_QUERY, "passage_prefix": "", "batch_size": 4, "groups": ["E004Q"],
        "files": {
            "1_Pooling/config.json": None, "config.json": None, "config_sentence_transformers.json": None,
            "merges.txt": None,
            "model.safetensors": "0437e45c94563b09e13cb7a64478fc406947a93cb34a7e05870fc8dcd48e23fd",
            "modules.json": None, "tokenizer.json": None, "tokenizer_config.json": None, "vocab.json": None,
        },
    },
}

# Invented text only (fictional programmes). Never corpus, Gold or question text.
PASSAGES = [
    "Lotus Synthetic Fellowship 2099: applicants must be enrolled full-time in year 3 or 4.",
    "Lotus Synthetic Fellowship 2099: minimum cumulative GPA is 3.2 on a 4.0 scale.",
    "Lotus Synthetic Fellowship 2099: the award is 40 units per semester for two semesters.",
    "Lotus Synthetic Fellowship 2099: applications close on 15 March 2099 at 17:00.",
    "Học bổng Mai Tổng hợp 2099 (giả lập): dành cho sinh viên chính quy năm 2 hoặc năm 3.",
    "Học bổng Mai Tổng hợp 2099 (giả lập): điểm trung bình tích lũy tối thiểu 3,0/4,0.",
    "Học bổng Mai Tổng hợp 2099 (giả lập): giá trị 25 đơn vị mỗi học kỳ, tối đa 4 học kỳ.",
    "Thông báo điều chỉnh (giả lập): hạn nộp hồ sơ Học bổng Mai lùi đến 24/04/2099.",
    "Orchid Synthetic Grant 2099: open to year 1 students only.",
    "Sen Giả lập 2099: chỉ dành cho sinh viên năm cuối, nộp hồ sơ trực tuyến.",
    "Synthetic exchange notice 2099: partner universities accept two students per term.",
    " ".join(["Đoạn văn giả lập rất dài dùng để kiểm tra việc cắt token khi vượt giới hạn mô hình."] * 60),
]
QUERIES = [
    "Who can apply for the Lotus Synthetic Fellowship 2099?",
    "How much does the Lotus fellowship pay?",
    "Ai đủ điều kiện nhận Học bổng Mai Tổng hợp 2099?",
    "Hạn nộp hồ sơ Học bổng Mai là khi nào?",
    "Which grant is only for first-year students?",
    "Học bổng nào dành cho sinh viên năm cuối?",
]
