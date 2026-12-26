"""Offline preflight and unsigned-only controls for E001 and E004Q."""

from collections import Counter
from datetime import UTC, datetime
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter

OUT=Path(__file__).resolve().parent
ROOT=OUT.parent
PREVIOUS=ROOT/"wave1_completion"
sys.path.insert(0,str(ROOT))

from e000_execution import controls, save, stats
from sarag.contracts.ids import canonical_json, sha256_hex
from sarag.jobs.admission import AllowlistPayload
from sarag.pipeline.config import PipelineConfig


def read(path):
    return json.loads(path.read_bytes())


def package(eid, config, manifest, original, proof, parser=None):
    root=OUT/"next_unsigned"/eid
    root.mkdir(parents=True)
    idx="sl26-wave2-e001-extended-v3" if eid=="E001" else "sl26-wave2-e004q-extended-v1"
    bind=original.binding.model_copy(update={"pipeline_config_hash":config.config_hash,"index_id":idx})
    assert sha256_hex(manifest)==bind.manifest_sha256
    payload=original.model_copy(update={
        "approval_epoch":6,"allowlist_id":f"{idx}-local","binding":bind,
        "issued_at":datetime(2026,12,8,19,tzinfo=UTC),"expires_at":datetime(2026,12,22,14,tzinfo=UTC),
        "parsers":original.parsers if parser is None else {"application/json":parser},
    })
    raw=canonical_json(payload.model_dump(mode="json",by_alias=True))
    assert AllowlistPayload.model_validate_json(raw)==payload and len(payload.entries)==105
    (root/"allowlist-v2.unsigned.json").write_bytes(raw)
    (root/"manifest.json").write_bytes(manifest)
    save(root/"pipeline.json",config.model_dump(mode="json"))
    save(root/"package.json",{
        "experiment":eid,"parent":"E000","scope":"Extended Development, 73, CPU local, retrieval only",
        "protocol":"SL26_DOC_E000_V1","model_key":config.embedding.model_key,
        "parser_key":payload.parsers["application/json"],"binding":bind.model_dump(mode="json"),
        "epoch":6,"issued_at":payload.issued_at.isoformat(),"expires_at":payload.expires_at.isoformat(),
        "payload_sha256":sha256_hex(raw),"status":"UNSIGNED_PENDING_OWNER","preflight":proof})
    print(eid,sha256_hex(raw),flush=True)


def prepare_e001(base):
    from sarag.adapters.parsers.gold_json import GoldEltInputStore, GoldJsonImporter
    from sarag.adapters.parsers.gold_structure import GoldStructuralJsonImporter, UNKNOWN_SECTION
    from sarag.jobs.elt import parser_key
    from sarag.pipeline.chunkers import make_chunker, Segment

    catalog, manifest, body, config, original, _=base
    candidate=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
    assert subprocess.check_output(["git","status","--porcelain"],text=True).strip()==""
    runtime=Path(read(ROOT/"e000-owner-approved-local-storage.json")["owner_local_runtime"])
    store=GoldEltInputStore(runtime/"extended/input",catalog,original.binding.manifest_key)
    unmodified=GoldJsonImporter(catalog)
    mapped=GoldStructuralJsonImporter(catalog)
    new_key=parser_key(mapped)
    assert new_key!=parser_key(unmodified)==original.parsers["application/json"]
    config=config.model_copy(update={"pipeline_id":"wave2-e001-gold-structure-v3",
                                    "chunking":config.chunking.model_copy(update={"strategy":"section_aware"})})
    chunker=make_chunker(config.chunking)
    counts=Counter()
    lengths=[]
    lineage=sha256()
    for doc in manifest.documents:
        raw=store.read(doc.raw_key)
        assert sha256_hex(raw)==doc.sha256
        old=unmodified.import_segments(raw,doc.document_id)
        new=mapped.import_segments(raw,doc.document_id)
        assert all(s["section_path"]==[] for s in old)
        assert old==[{**r,"section_path":[]} for r in new]
        counts["documents"]+=1
        counts["documents_with_explicit_heading_context"]+=any(x["section_path"][0]!=UNKNOWN_SECTION for x in new)
        counts["segments"]+=len(new)
        counts["explicit_heading_context"]+=sum(x["section_path"][0]!=UNKNOWN_SECTION for x in new)
        counts["unknown_heading_context"]+=sum(x["section_path"][0]==UNKNOWN_SECTION for x in new)
        counts["pdf_rows_with_proven_table_scope"]+=sum(x["section_path"][-1].startswith("pdf-table:") for x in new)
        counts["html_rows_with_proven_table_scope"]+=sum(x["section_path"][-1].startswith("html-table:") for x in new)
        counts["rows_with_unknown_table_scope"]+=sum(x["section_path"][-1].startswith("row:UNKNOWN:") for x in new)
        counts["preserved_cells"]+=sum(len(x["locator"].get("cells") or []) for x in new)
        seg=[Segment(s["text"],s["locator"],s["kind"],tuple(s["section_path"])) for s in new]
        chunks=chunker.chunk(doc.document_id,new_key,seg)
        assert chunks and chunks==chunker.chunk(doc.document_id,new_key,seg)
        lengths.extend(len(c.text) for c in chunks)
        found={a["block_ordinal"] for c in chunks for a in c.locators}
        assert found=={s["locator"]["block_ordinal"] for s in new if s["text"].strip()}
        assert all(len({tuple(new[a["block_ordinal"]]["section_path"]) for a in c.locators})==1 for c in chunks)
        assert all(a==new[a["block_ordinal"]]["locator"] for c in chunks for a in c.locators)
        lineage.update(canonical_json({"document":doc.document_id,"chunks":[c.chunk_id for c in chunks]}))
    assert counts["documents"]==105 and counts["segments"]==4811 and counts["preserved_cells"]==1661
    proof={"status":"PASS_READ_ONLY_IMPORT_AND_IN_MEMORY_CHUNKING","candidate_commit":candidate,
           "counts":dict(counts),"chunks":len(lengths),"chunk_chars":stats(lengths),
           "lineage_digest":lineage.hexdigest(),"frozen_locators_exact":True,"runtime_not_signed":True}
    save(OUT/"e001_structure_preflight.json",proof)
    package("E001",config,body,original,proof,parser=new_key)


def prepare_qwen(base):
    from e000_model_preflight import memory, pin_cpu
    from sarag.pipeline.embedding import LocalModelEmbedder
    from download_qwen import verify, CACHE, MODEL, REV
    import huggingface_hub.constants
    import torch

    assert os.environ.get("HF_HUB_OFFLINE")=="1" and os.environ.get("TRANSFORMERS_OFFLINE")=="1"
    receipt=read(OUT/"qwen_download_verified.json")
    assert receipt["revision"]==REV and receipt["bytes"]==1_207_470_117
    target=CACHE/"models--Qwen--Qwen3-Embedding-0.6B"/"snapshots"/REV
    tree={r["path"]:r for r in read(PREVIOUS/"qwen3-public-tree.json")}
    assert all(verify(target/n,tree[n]) for n in receipt["files"])
    model_cfg=read(target/"config_sentence_transformers.json")
    pooling=read(target/"1_Pooling/config.json")
    assert pooling["pooling_mode_lasttoken"] and pooling["word_embedding_dimension"]==1024
    assert not any(v for k,v in pooling.items() if k.startswith("pooling_mode_") and k!="pooling_mode_lasttoken")
    prefix=model_cfg["prompts"]["query"]+" "
    assert prefix.startswith("Instruct: ") and prefix.endswith("\nQuery: ") and model_cfg["prompts"]["document"]==""
    huggingface_hub.constants.HF_HUB_CACHE=str(CACHE)
    os.environ["HF_HUB_CACHE"]=str(CACHE)
    _, _, body, config, original, _=base
    e=config.embedding.model_copy(update={"model_id":MODEL,"revision":REV,"dimension":1024,"max_seq_length":512,
                                         "query_prefix":prefix,"passage_prefix":""})
    assert e.model_key!=config.embedding.model_key
    config=config.model_copy(update={"pipeline_id":"wave2-e004q-dense-extended","embedding":e})
    before=memory()
    assert before["system_available_bytes"]>1000*2**20 and before["swap_free_bytes"]>4*2**30
    pin_cpu()
    embed=LocalModelEmbedder(e)
    started=perf_counter()
    query="Học bổng yêu cầu bảng điểm khi nào?"
    v=embed.embed_query(query)
    first=perf_counter()-started
    docs=embed.embed_documents(["Học bổng yêu cầu bảng điểm.","The sky is blue.","synthetic truncation "*600])
    assert embed._inner is not None and embed._inner.truncated_inputs==1
    assert all(len(r)==1024 and all(math.isfinite(x) for x in r) and abs(math.sqrt(math.fsum(x*x for x in r))-1)<1e-6
               for r in [v,*docs])
    assert v==embed.embed_query(query)
    model=embed._inner._model
    assert model[1].pooling_mode == "lasttoken"
    features={"token_embeddings":torch.stack([torch.full((4,1024),i,dtype=torch.float32)
              for i in (0,1)]),"attention_mask":torch.tensor([[1,1,0,0],[0,0,1,1]])}
    features["token_embeddings"][0,1,:]=3
    features["token_embeddings"][1,3,:]=5
    out=model[1](features)["sentence_embedding"]
    assert torch.all(out[0]==3) and torch.all(out[1]==5)
    proof={"status":"PASS_OFFLINE_SYNTHETIC_CPU","download_bytes":receipt["bytes"],
           "last_token_left_and_right_padding":"PASS","query_prefix":prefix,"document_prefix":"",
           "dimension":1024,"token_limit":512,"l2_normalized":True,"exact_repeat":True,"first_encode_s":first,
           "model_dtype":str(next(model.parameters()).dtype),
           "duration_s":perf_counter()-started,"memory_before":before,"memory_after":memory(),
           "candidate_commit":"45816586d0f2899735f9fd7123539e7abd759eee"}
    save(OUT/"qwen_cpu_preflight.json",proof)
    package("E004Q",config,body,original,proof)


if __name__=="__main__":
    assert __debug__
    base=dict(controls())["extended"]
    if sys.argv[1]=="E001":
        prepare_e001(base)
    elif sys.argv[1]=="E004Q":
        prepare_qwen(base)
    else:
        raise ValueError("only unsigned candidates")
