"""Stage A B2 experiment pins (GCP_RESEARCH, epoch 8). Every binding of the ten owner-signed payloads in
70_STAGE_A_SIGNING_REGISTER is a constant here; nothing is configurable at runtime. The pipeline of each experiment is
derived from the E000 pipeline by exactly the changes of the local official run, and the derived hash must equal the
signed hash (checked again at runtime against the signed payload)."""

E5 = {"model_id": "intfloat/multilingual-e5-small", "revision": "614241f622f53c4eeff9890bdc4f31cfecc418b3", "dimension": 384,
      "query_prefix": "query: ", "passage_prefix": "passage: ", "max_seq_length": 512}
BGE = {"model_id": "BAAI/bge-m3", "revision": "57aacf8560157b7c1d4f771ce1a199877aeeec74", "dimension": 1024,
       "query_prefix": "", "passage_prefix": "", "max_seq_length": 512}
QWEN = {"model_id": "Qwen/Qwen3-Embedding-0.6B", "revision": "97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3", "dimension": 1024,
        "query_prefix": "Instruct: Given a web search query, retrieve relevant passages that answer the query\nQuery: ",
        "passage_prefix": "", "max_seq_length": 512}

OWNER_KEY_ID = "owner-research-v1"  # same constants as e000_gcp (kept here so the driver needs no model imports)
OWNER_FINGERPRINT = "76b97f1cdcfd95d73cf02c0998bde331586fa350635718d2c7f4d87d01ceb35a"
CORPUS_LABEL = "gold-sl26-historical-eval-frozen-v1-sanitized-extended"
MANIFEST_SHA256 = "f777e6a8774d77961f8197260c6af6800510ef2718477f96746908d214ca6556"
EPOCH, DOCUMENTS, QUERIES = 8, 105, 73
# git blob id of src/sarag/adapters/parsers/gold_structure.py at 1ec2a8935fd578307b57d3693bf8e09fc1b7c767 (local E001 commit);
# that commit is 45816586 plus this file and its test only.
STRUCTURE_COMMIT = "1ec2a8935fd578307b57d3693bf8e09fc1b7c767"
STRUCTURE_BLOB = "eea2e41c69900b5df3e0075429ba2f1f97eaa20b"
GOLD_PARSER_KEY = "e1270bfe3e8f957b910c367602c88acef328a1eaabd200de3f30acbfbacde1fa"
STRUCTURE_PARSER_KEY = "2f67723419ef8231de4dce742966df38a846ca7fe11d778b65abca021bf9f84c"

# Parents (index identity and checkpoint record). E000@GCP: sl-research-e000-nhm6k, checkpoint.json as stored in GCS.
PARENTS = {
    "E000": {"payload_sha256": "fe6c746eee54e18e65061a95f7d77eaf50a3994e9356375f5de293be58e429f6",
             "allowlist_id": "sl26-gcp-e000-fixed-e5s-extended-v1-gcpresearch", "index_id": "sl26-gcp-e000-fixed-e5s-extended-v1",
             "pipeline_config_hash": "08ac13edf0f84d87f5201a890c3734b5b0ce202448e92715db6deec75d9e2d44",
             "checkpoint_json_sha256": "edc988be1fe1ca8148fa7ced2f836c30112d5d586c8a907b30ef0710c33ed8a3",
             "db_dump_sha256": "420ca3021830188a0fa5b1fb1ca14cd90c84ac0a0ea19d917bb5a07878e9ec0e",
             "binding_sha256": "35d8eb3a7480d207bf1ae59f73ea23a53d1be43765f85626f2ed0af224eef37c",
             "member_digest": "44fcd0521829118695cf5a7f1acc4815d2393bbd903e1a228a7ba15d50ab62ef",
             "content_digest": "80d2e405f102f42f011a74fcd8f053cbbc1945f0af27de7913a623fa2aff917e",
             "index_identity": "deea2bc3bb4d51dcd9b96af4a2a2087f2d792c409d40bd3c6f425fd678b015ee", "chunks": 438},
    # E004M@GCP has not run yet: its checkpoint bytes are pinned by generation + SHA-256 in the E021H input pin list after
    # E004M@GCP passes; here the record must name exactly the signed E004M approval and index.
    "E004M": {"payload_sha256": "f3f1c14714ad476b7aff08a2afe58bdcb57ec87d60ddf930c8eaa77386d26288",
              "allowlist_id": "sl26-gcp-wave2-e004m-extended-v1-gcpresearch", "index_id": "sl26-gcp-wave2-e004m-extended-v1",
              "pipeline_config_hash": "c71be4c96a3fbb6d05f40626d08aabddc50bd1438786da8bb99ce4f6d3ae7c8c", "chunks": 438},
}


def _exp(eid, payload, index_id, config_hash, pipeline_id, model, *, chunking=None, mode="dense", parser="gold", parent=None,
         chunks=None, local_payload=None):
    return {"experiment": eid, "payload_sha256": payload, "allowlist_id": f"{index_id}-gcpresearch", "index_id": index_id,
            "pipeline_config_hash": config_hash, "pipeline_id": pipeline_id, "model": model, "chunking": chunking or {},
            "retrieval_mode": mode, "parser": parser, "parent": parent, "expected_chunks": chunks, "local_payload": local_payload}


EXPERIMENTS = {e["experiment"]: e for e in (
    _exp("E011S", "ea1ae604fefaf57caa880dd54e1596c2cbb1bea1894431620739e9214ebeddae", "sl26-gcp-wave2-e011s-extended-v1",
         "011b52cc436848b68321d9831ef453e781e1452e9f951b3d057b05e5eb7bd847", "wave2-e011s-extended", E5,
         chunking={"size_chars": 900}),
    _exp("E011O", "cd6f1d8a6752d603ed8d112aa0de24b2c4e2487c49a65ccd61b3438852a1b089", "sl26-gcp-wave2-e011o-extended-v1",
         "7302dbf3aadcd1bba58a8ee82249c4ee9f73c690bd7be6c77a87d23252231507", "wave2-e011o-extended", E5,
         chunking={"overlap_chars": 150}),
    _exp("E001", "3a3f7e181b78ce85de7019b8bbf967c2ebc668d056734d90bc1c5b4d40879e84", "sl26-gcp-wave2-e001-extended-v3",
         "9a45204630df1c68e37c3dc2fdb75595869271c144c7d5d946389f792122f4be", "wave2-e001-gold-structure-v3", E5,
         chunking={"strategy": "section_aware"}, parser="structure", chunks=673),
    _exp("E001L", "0864b8f59fbfab07e1d07869b62f7950e915299ca9e8c50d04d0b70e9ce6f59d", "sl26-gcp-wave1-e001l-e5s-extended-v1",
         "dd036238bf19892c13bdf8abce46255767c673faae854c50615f663f30293c99", "wave1-e001l-extended", E5,
         mode="bm25", parent="E000", chunks=438),
    _exp("E002R", "ae9eea19c6b79423233eaaa7ebd2aad9b586e415e99dcbff0d0c2daf1315a813", "sl26-gcp-wave1-e002r-e5s-extended-v1",
         "f630ab6f4923c6c242d613b6235e42d690ea441af630da26dc8090969e22a105", "wave1-e002r-extended", E5,
         mode="hybrid_rrf", parent="E000", chunks=438),
    _exp("E004M", "f3f1c14714ad476b7aff08a2afe58bdcb57ec87d60ddf930c8eaa77386d26288", "sl26-gcp-wave2-e004m-extended-v1",
         "c71be4c96a3fbb6d05f40626d08aabddc50bd1438786da8bb99ce4f6d3ae7c8c", "wave2-e004m-extended", BGE, chunks=438),
    _exp("E004Q", "87715e4acb58739e5dd3442042d0faadcff1090276fb33edfb3f143c431ddcce", "sl26-gcp-wave2-e004q-extended-v1",
         "ca4611147e7d2b0144e6bdc4dbfed6ec1d6dcd43471260580db0976a3b05244b", "wave2-e004q-dense-extended", QWEN, chunks=438),
    _exp("E021O", "2dd6c7f5af539531a45e1f75585b1722d59da4c1b32775706837f9b5293d287c", "sl26-gcp-wave3-e021o-e004m-ext-v1",
         "477fe55ec9933ffdd14ecd89e7f5a7776cb93a90755dd428a92385d8fb1fad95", "wave3-e021o-e004m-extended", BGE,
         chunking={"overlap_chars": 150}),
    _exp("E021H", "6be8fd46b4caad680c857e546bb6a08a75a9d96d260717c5860a6bc7666ab3be", "sl26-gcp-wave3-e021h-e004m-ext-v1",
         "6099c5e59ddd19f272e6cdae513e0148c7dfaefbcad5d4598a7753015612eda4", "wave3-e021h-e004m-extended", BGE,
         mode="hybrid_rrf", parent="E004M", chunks=438),
    _exp("E021T", "97de651f48408714a623cf8ebd3da042eb7ba9e57fe3e1bde6e86e3573f3209f", "sl26-gcp-wave3-e021t-e004m-ext-v1",
         "ace892ace4e263dd9e45c06a27422bda1c46da13f3c917323cdadd92550cec58", "wave3-e021t-e004m-extended", BGE,
         chunking={"strategy": "section_aware"}, parser="structure", chunks=673),
)}

# Stage B-R1 E041R (owner decision 12/12/2026): E004M@GCP root vpzbb reused (no new document vector), dense top-50 control and
# the same 50 candidates reranked by reranker.SPEC. The pipeline is E004M's with pipeline_id = reranker.PIPELINE_ID (it carries
# the SHA-256 of the full reranker specification), so the signed pipeline_config_hash binds the reranker. The owner-signed
# payload does not exist yet: payload_sha256 is None and every real-mode path refuses to run (DENY_AUTHORIZATION_PENDING)
# until the digest of the signed payload is set here in a reviewed commit.
import reranker as _RR  # noqa: E402

E041R_PIPELINE_CONFIG_HASH = "5ca369fea93c8c1e61f2e6e2bbf18e4d1b1cb2e1b39fddd0e16b97e8736a68d4"
EXPERIMENTS["E041R"] = {**_exp("E041R", None, "sl26-gcp-b-r1-e041r-e004m-ext-v1", E041R_PIPELINE_CONFIG_HASH, _RR.PIPELINE_ID, BGE,
                               parent="E004M", chunks=438),
                        "rerank": {"spec_sha256": _RR.SPEC_SHA256, "model_id": _RR.MODEL_ID, "revision": _RR.REVISION}}


def derive_config(e000, eid, spec=None):
    """E000 pipeline + the experiment's changes (pipeline_id, chunking, embedding model, retrieval mode)."""
    spec = spec or EXPERIMENTS[eid]
    update = {"pipeline_id": spec["pipeline_id"]}
    if spec["chunking"]:
        update["chunking"] = e000.chunking.model_copy(update=spec["chunking"])
    if spec["model"]["model_id"] != e000.embedding.model_id:
        update["embedding"] = e000.embedding.model_copy(update=spec["model"])
    if spec["retrieval_mode"] != e000.retrieval.mode:
        update["retrieval"] = e000.retrieval.model_copy(update={"mode": spec["retrieval_mode"]})
    return e000.model_copy(update=update)
