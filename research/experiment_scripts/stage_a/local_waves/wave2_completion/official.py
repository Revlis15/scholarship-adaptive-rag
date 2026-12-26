"""Execute only the two exact epoch-6 controls and preserve every prior receipt."""

import argparse
import base64
from collections import Counter
from datetime import UTC, datetime
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter, process_time
from uuid import UUID, uuid4

from execution_core import (
    BASE, CANDIDATE, FINGERPRINT, OWNER, OUT, ROOT, build, check, controls, run_eval,
    save, verify_tape, baseline, canonical_json, sha256_hex, connect, PgIndexSearch,
    RagRepository, ApprovalPolicy, verify_allowlist, trusted_keys, index_identity,
    GoldJsonImporter, GoldEltInputStore, make_chunker, Segment, PipelineConfig,
    AllowlistPayload, LocalModelEmbedder, conninfo_to_dict, make_conninfo,
)

WAVE2 = ROOT/"wave2_execution"
sys.path.append(str(WAVE2))
from execute import verify_baseline
from e000_model_preflight import cache_identity, memory, pin_cpu
from sarag.jobs.elt import parser_key

STRUCTURE_COMMIT = "1ec2a8935fd578307b57d3693bf8e09fc1b7c767"
QWEN_REV = "97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3"
MANIFEST = "f777e6a8774d77961f8197260c6af6800510ef2718477f96746908d214ca6556"
APPROVED = {
    "E004Q": ("sl26-wave2-e004q-extended-v1", "23c6d5e7b91ec2d1d55e4972b9cf71b080a26ba349c83aba2dce12e365b921eb"),
    "E001": ("sl26-wave2-e001-extended-v3", "bd1fe81e8b0a9453d816104182b5c7cc1541b8573bdbe70dde0f0a09d21b4d28"),
}


def read(path):
    return json.loads(path.read_bytes())


def checked_package(eid, base):
    catalog, manifest, body, original, pin, _ = base
    folder = WAVE2/"next_unsigned"/eid
    index, digest = APPROVED[eid]
    unsigned = folder/"allowlist-v2.unsigned.json"
    wire = check(unsigned,digest)
    p = AllowlistPayload.model_validate_json(wire)
    assert wire == canonical_json(p.model_dump(mode="json",by_alias=True))
    c = PipelineConfig.load(folder/"pipeline.json")
    spec = read(folder/"package.json")
    assert (folder/"pipeline.json").read_bytes() == canonical_json(c.model_dump(mode="json"))
    assert spec["model_key"] == c.embedding.model_key and spec["payload_sha256"] == digest
    assert check(folder/"manifest.json",MANIFEST) == body and p.entries == pin.entries
    assert len(manifest.documents)==len(p.entries)==len(catalog.bindings)==105
    assert p.corpus_class=="research" and p.corpus_label==pin.corpus_label and p.namespace==pin.namespace
    assert p.remote_embedding is None and p.approval_epoch==6
    assert p.issued_at==datetime(2026,12,8,19,tzinfo=UTC) and p.expires_at==datetime(2026,12,22,14,tzinfo=UTC)
    assert p.issued_at<=datetime.now(UTC)<p.expires_at
    assert p.binding.index_id==index and p.binding.manifest_key==pin.binding.manifest_key
    assert p.binding.manifest_sha256==MANIFEST and p.binding.pipeline_config_hash==c.config_hash
    if eid=="E001":
        from sarag.adapters.parsers.gold_structure import GoldStructuralJsonImporter
        parser = GoldStructuralJsonImporter(catalog)
        expected = original.model_copy(update={"pipeline_id":"wave2-e001-gold-structure-v3",
                    "chunking":original.chunking.model_copy(update={"strategy":"section_aware"})})
    else:
        parser = GoldJsonImporter(catalog)
        expected = original.model_copy(update={"pipeline_id":"wave2-e004q-dense-extended",
                    "embedding":original.embedding.model_copy(update={
                        "model_id":"Qwen/Qwen3-Embedding-0.6B","revision":QWEN_REV,"dimension":1024,
                        "query_prefix":"Instruct: Given a web search query, retrieve relevant passages that answer the query\nQuery: ",
                        "passage_prefix":"","max_seq_length":512,
                    })})
        assert c.embedding.model_key!=original.embedding.model_key and p.parsers==pin.parsers
    assert c==expected and p.parsers=={"application/json":parser_key(parser)}
    assert spec["parser_key"]==parser_key(parser)
    return unsigned,c,p,parser,spec


def check_prior(urls, owner, keys, base_configs):
    result=verify_baseline(urls,read(ROOT/"e000-owner-approved-execution.json"),base_configs,owner,keys)
    label=base_configs["extended"][4].corpus_label
    with connect(urls["extended"]["reader"]) as conn:
        conn.execute("SET default_transaction_read_only=on")
        for eid, folder, epoch in [("E001L",ROOT/"wave1_completion/attempt-official2/E001L",4),
                                  ("E002R",ROOT/"wave1_completion/attempt-official2/E002R",4),
                                  *((x,WAVE2/"runs/official1"/x,5) for x in ("E011S","E011O","E004M"))]:
            entry,=folder.iterdir()
            info=read(entry/"index.json")
            path=owner/(f"wave1-{eid.lower()}.epoch4.signed.json" if epoch==4 else f"wave2-{eid.lower()}.epoch5.signed.json")
            envelope=check(path,info["signature_sha256"])
            verified=verify_allowlist(envelope,keys,corpus_label=label,min_epoch=epoch)
            assert verified.digest==info["payload_sha256"]
            ApprovalPolicy(verified,source=RagRepository(conn),min_epoch=epoch).assert_active()
            ix=info["binding"]["index_id"]
            reader=PgIndexSearch(conn,ix)
            assert reader.state=="SEALED" and reader.content_digest_now()==reader.content_digest==info["content_digest"]
            assert reader.members_digest_now()==reader.member_digest==info["member_digest"]
            assert index_identity(reader.binding_sha256,reader.member_digest)==info["index_identity"]
            first=conn.execute("SELECT c.chunk_id FROM rag.chunks c JOIN rag.index_members m USING(chunk_set_id)"
                               " WHERE m.index_id=%s LIMIT 1",(ix,)).fetchone()[0]
            assert reader.authorize([first],[])[0]=={first}
            result[eid]={"index_id":ix,"authorization":"PASS","content_digest":reader.content_digest,
                         "member_digest":reader.member_digest,"index_identity":info["index_identity"]}
    return result


def structure_rehearsal(path, runtime, base, config, parser, policy):
    catalog, manifest, _, _, original, _ = base
    raw=GoldEltInputStore(runtime/"extended/input",catalog,original.binding.manifest_key)
    default=GoldJsonImporter(catalog)
    chunker=make_chunker(config.chunking)
    counts=Counter()
    heading_docs=set()
    digest=sha256()
    for doc in manifest.documents:
        policy.assert_active()
        data=raw.read(doc.raw_key)
        assert sha256_hex(data)==doc.sha256
        prior=default.import_segments(data,doc.document_id)
        mapped=parser.import_segments(data,doc.document_id)
        assert prior==[{**r,"section_path":[]} for r in mapped]
        explicit=sum(r["section_path"][0]!="section:UNKNOWN" for r in mapped)
        if explicit:
            heading_docs.add(doc.document_id)
        counts.update({"segments":len(mapped),"heading_segments":explicit,
                       "cell_locators":sum(len(x["locator"].get("cells") or []) for x in mapped)})
        segments=[Segment(s["text"],s["locator"],s["kind"],tuple(s["section_path"])) for s in mapped]
        chunks=chunker.chunk(doc.document_id,parser_key(parser),segments)
        assert {a["block_ordinal"] for c in chunks for a in c.locators} == {
            s["locator"]["block_ordinal"] for s in mapped if s["text"].strip()}
        assert all(len({tuple(mapped[a["block_ordinal"]]["section_path"]) for a in c.locators})==1 for c in chunks)
        counts["chunks"]+=len(chunks)
        digest.update(canonical_json({"document":doc.document_id,"chunks":[c.chunk_id for c in chunks]}))
    assert dict(counts)=={"segments":4811,"heading_segments":2603,"cell_locators":1661,"chunks":673}
    assert len(heading_docs)==36 and digest.hexdigest()==read(WAVE2/"e001_structure_preflight.json")["lineage_digest"]
    rows=[json.loads(line) for line in (BASE/"rankings.jsonl").read_bytes().splitlines()]
    groups={}
    for r in rows:
        docs={c["document_id"] for c in r["chunk_top10"]}
        n=len(docs & heading_docs)
        groups[r["qid"]]="UNKNOWN_ONLY" if n==0 else "EXPLICIT_ONLY" if n==len(docs) else "MIXED"
    assert len(groups)==73
    save(path/"structure_and_frozen_slices.json",{
        "counts":dict(counts),"heading_documents":sorted(heading_docs),"chunk_lineage_digest":digest.hexdigest(),
        "definition":"Before E001 retrieval, group queries by whether documents in E000 final Top-10 contain any explicit heading context."
                     " Eligible groups are UNKNOWN_ONLY, EXPLICIT_ONLY and MIXED. Membership uses IDs, not grades.",
        "qid_slices":groups})


def prepare_model(eid, config):
    before=memory()
    assert before["system_available_bytes"]>1000*2**20 and before["swap_free_bytes"]>4*2**30
    if eid=="E004Q":
        from download_qwen import verify
        import huggingface_hub.constants
        proof=read(WAVE2/"qwen_download_verified.json")
        assert proof["revision"]==QWEN_REV and len(proof["files"])==9 and proof["bytes"]==1_207_470_117
        cache=Path(proof["cache"])
        root=cache/"models--Qwen--Qwen3-Embedding-0.6B"/"snapshots"/QWEN_REV
        tree={x["path"]:x for x in read(ROOT/"wave1_completion/qwen3-public-tree.json")}
        assert all(verify(root/n,tree[n]) for n in proof["files"])
        assert read(root/"config_sentence_transformers.json")["prompts"]["query"]+" "==config.embedding.query_prefix
        assert read(root/"1_Pooling/config.json")["pooling_mode_lasttoken"] is True
        huggingface_hub.constants.HF_HUB_CACHE=str(cache)
        os.environ["HF_HUB_CACHE"]=str(cache)
    else:
        assert cache_identity()[0]==read(ROOT/"e000_model_preflight_receipt.json")["files_sha256"]
    pin_cpu()
    model=LocalModelEmbedder(config.embedding)
    tock=perf_counter()
    query="kiểm tra CPU synthetic"
    probe=model.embed_query(query)
    initial=perf_counter()-tock
    assert len(probe)==config.embedding.dimension and all(math.isfinite(x) for x in probe)
    assert abs(math.sqrt(math.fsum(x*x for x in probe))-1)<1e-6 and probe==model.embed_query(query)
    assert model._inner._batch_size==config.embedding.batch_size==4
    actual=model._inner._model
    dtype=str(next(actual.parameters()).dtype)
    if eid=="E004Q":
        import torch
        assert dtype=="torch.bfloat16" and actual[1].pooling_mode=="lasttoken"
        test=torch.zeros((2,4,1024))
        test[0,1,:]=3
        test[1,3,:]=5
        got=actual[1]({"token_embeddings":test,"attention_mask":torch.tensor([[1,1,0,0],[0,0,1,1]])})["sentence_embedding"]
        assert torch.all(got[0]==3) and torch.all(got[1]==5)
    model.embed_query("synthetic truncation "*700)
    assert model._inner.truncated_inputs==1
    after=memory()
    assert after["system_available_bytes"]>512*2**20 and after["swap_free_bytes"]>4*2**30
    return model,{"exact_model_files":"PASS","dtype":dtype,"numeric_and_padding_smoke":"PASS",
                  "first_synthetic_encode_including_load_s":initial,"memory_before":before,"memory_after":after,
                  "max_seq_length":512,"batch_size":4}


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("eid",choices=APPROVED)
    ap.add_argument("--port",type=int,required=True)
    ap.add_argument("--attempt",required=True)
    ap.add_argument("--resume-sealed-run",type=UUID)
    args=ap.parse_args()
    eid=args.eid
    assert __debug__ and args.attempt.isalnum() and os.environ["PYTHONHASHSEED"]=="0"
    commit=STRUCTURE_COMMIT if eid=="E001" else CANDIDATE
    assert subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()==commit
    assert not subprocess.check_output(["git","status","--porcelain"],text=True).strip()
    resume = args.resume_sealed_run is not None
    path=OUT/"runs"/args.attempt/eid/str(args.resume_sealed_run or uuid4())
    if resume:
        failed = read(path/"failure.json")
        assert failed["eid"] == eid and failed["stage"] == "eval" and failed["type"] == "NameError"
        assert not (path/"rankings.jsonl").exists() and not (path/"metrics.json").exists()
    else:
        path.mkdir(parents=True)
    cpu=process_time()
    stage="evidence"
    try:
        baseline()
        assert len(verify_tape(WAVE2,"WAVE2_SHA256SUMS.txt",
                        "b73630d61694b25a15925775ba0e419db470928cacbfcf2a70d91a032a44245b"))==51
        assert len(verify_tape(ROOT/"wave1_completion","COMPLETION_SHA256SUMS.txt",
                        "35b7420a128ce2c7e2b4b2e3f1ff5e49981bd302414a80d3a7cb7874190cfee0"))==49
        bases=dict(controls())
        base=bases["extended"]
        unsigned,config,payload,parser,spec=checked_package(eid,base)
        owner=Path(os.environ["LOCALAPPDATA"])/"ScholarLens/phase9c-owner"
        public=(owner/"owner.ed25519.pub").read_text(encoding="ascii").strip()
        assert sha256_hex(base64.urlsafe_b64decode(public+"="))==FINGERPRINT
        keys=trusted_keys(f"{OWNER}={public}")
        runtime=Path(read(ROOT/"e000-owner-approved-local-storage.json")["owner_local_runtime"])
        urls={}
        for name in ("strict","extended"):
            prior=read(runtime/f"{name}.private-connections.json")
            assert all(conninfo_to_dict(u)["host"]=="127.0.0.1" for u in prior.values())
            urls[name]={k:make_conninfo(u,port=args.port) for k,u in prior.items()}
        old=check_prior(urls,owner,keys,bases)
        assert old["extended"]["floor"]==0 and payload.allowlist_id not in old["extended"]["revoked"]
        config_data=config.model_dump(mode="json")
        if resume:
            start=read(path/"start.json")
            assert start["config"]==config_data and start["source_commit"]==commit and start["previous_seals_and_reader"]==old
        else:
            save(path/"start.json",{"eid":eid,"run_id":path.name,"source_commit":commit,
                    "utc":datetime.now(UTC).isoformat(),"experiment":spec,"config":config_data,
                    "previous_seals_and_reader":old})
        stage="sign"
        signed=owner/f"wave2-{eid.lower()}.epoch6.signed.json"
        if not signed.exists():
            assert not resume
            check(unsigned,APPROVED[eid][1])
            subprocess.run([sys.executable,"-m","sarag.jobs.cli","sign-allowlist","--payload",str(unsigned),
                          "--key",str(owner/"owner.ed25519.key"),"--key-id",OWNER,"--out",str(signed)],
                           check=True,stdout=subprocess.DEVNULL)
        wire=signed.read_bytes()
        verified=verify_allowlist(wire,keys,corpus_label=payload.corpus_label,min_epoch=6)
        assert verified.payload==payload and verified.digest==APPROVED[eid][1]
        with connect(urls["extended"]["reader"]) as conn:
            policy=ApprovalPolicy(verified,source=RagRepository(conn),min_epoch=6)
            policy.assert_active()
            if eid=="E001" and not resume:
                stage="structure_rehearsal"
                structure_rehearsal(path,runtime,base,config,parser,policy)
        stage="model_preflight"
        model, preflight=prepare_model(eid,config)
        if resume:
            stage="resume_reader_verification"
            idx=read(path/"index.json")
            assert idx["payload_sha256"]==verified.digest and idx["signature_sha256"]==sha256_hex(wire)
            assert idx["binding"]==payload.binding.model_dump(mode="json") and idx["model_key"]==config.embedding.model_key
            assert idx["independent_approver"]["approval_epoch"]==6
            assert idx["documents"]==105 and idx["chunks"]==idx["vectors"]==(438 if eid=="E004Q" else 673)
            with connect(urls["extended"]["reader"]) as conn:
                conn.execute("SET default_transaction_read_only=on")
                ApprovalPolicy(verified,source=RagRepository(conn),min_epoch=6).assert_active()
                reader=PgIndexSearch(conn,payload.binding.index_id)
                assert reader.state=="SEALED" and reader.binding_sha256==idx["independent_approver"]["binding_sha256"]
                assert reader.members_digest_now()==reader.member_digest==idx["member_digest"]
                assert reader.content_digest_now()==reader.content_digest==idx["content_digest"]
                assert index_identity(reader.binding_sha256,reader.member_digest)==idx["index_identity"]
            save(path/"resume_evaluation.json",{"scope":"reader-only retry before any query evaluation",
                "utc":datetime.now(UTC).isoformat(),"original_failure":failed,
                "preserved_index_identity":idx["index_identity"],"reader_verified":True,
                "recomputed_document_embeddings":0,"model_preflight":preflight})
            print(f"{eid} resumed on verified sealed index with {idx['chunks']} chunks",flush=True)
        else:
            save(path/"model.json",preflight)
            stage="build"
            idx=build(path,config,verified,wire,keys,base,urls["extended"],runtime,model,parser)
            save(path/"index.json",idx)
            print(f"{eid} sealed {idx['chunks']} chunks",flush=True)
        stage="eval"
        m=run_eval(path,config,verified,model,urls["extended"]["reader"],base[0])
        stage="postverify"
        assert check_prior(urls,owner,keys,bases)==old
        delta=m["paired_e000"]["docs_from_top10_chunks"]
        decision=("KEEP_CANDIDATE" if delta["doc_recall_at_5"]["absolute"]>0 and delta["doc_ndcg_linear_at_10"]["absolute"]>=0
                  else "REFINE" if any(x["absolute"]>0 for x in delta.values()) else "REJECT")
        save(path/"metrics.json",m|{"decision":decision,"process_cpu_total_s":process_time()-cpu,
                                    "evaluation_resumed_from_existing_seal":resume})
        print(f"{eid} complete {path.name} {decision}",flush=True)
    except BaseException as error:
        save(path/("eval_resume_failure.json" if resume else "failure.json"),{"eid":eid,"stage":stage,"type":type(error).__name__,
                                 "memory":memory(),"utc":datetime.now(UTC).isoformat()})
        raise


if __name__=="__main__":
    main()
