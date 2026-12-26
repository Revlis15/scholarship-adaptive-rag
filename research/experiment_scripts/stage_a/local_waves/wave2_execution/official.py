"""One signed Wave 2 experiment per process. Reuse only the production cache identities."""

import argparse
import base64
from collections import Counter
from dataclasses import asdict
from datetime import UTC, datetime
from hashlib import file_digest, sha1
import json
import math
import os
from pathlib import Path
from statistics import mean
import subprocess
import sys
from time import perf_counter, process_time
from uuid import uuid4

os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", CUDA_VISIBLE_DEVICES="")
OUT = Path(__file__).resolve().parent
ROOT = OUT.parent
PREVIOUS = ROOT / "wave1_completion"
sys.path[:0] = [str(PREVIOUS), str(ROOT), str(ROOT / "wave1")]

from psycopg.conninfo import conninfo_to_dict, make_conninfo
from e000_execution import CANDIDATE, FINGERPRINT, OWNER, check, controls, evidence_inputs, save, stats, verify_tape
from e000_metrics import METRICS, SERIES, aggregate, evaluate
from execute import verify_baseline
from sarag.adapters.blobstore import LocalBlobStore
from sarag.adapters.parsers.gold_json import GoldEltInputStore, GoldJsonImporter
from sarag.contracts.ids import canonical_json, sha256_hex
from sarag.jobs.admission import AllowlistPayload, ApprovalPolicy, trusted_keys, verify_allowlist
from sarag.jobs.approve import approve_seal
from sarag.jobs.elt import run_elt
from sarag.pipeline.chunkers import Segment, make_chunker
from sarag.pipeline.config import PipelineConfig
from sarag.pipeline.embedding import LocalModelEmbedder
from sarag.storage.postgres import PgIndexSearch, RagRepository, connect, index_identity
from wave1 import BASE, baseline, independently_score, paired

MANIFEST = "f777e6a8774d77961f8197260c6af6800510ef2718477f96746908d214ca6556"
APPROVED = {
    "E011S": "b36bc5f3e05739f1a2dea9e253a0a562af36bbedd1890a54e95ddb2b5ea38055",
    "E011O": "55b2d7879d6e80df83fa2bbcfc760870c57aa222c232357ca94c5553c5ddae6d",
    "E004M": "f36da342ad54fde434f68733502140ed642ed296375c7849ce1ae7d76eed3ba0",
}


def read(path):
    return json.loads(path.read_bytes())


def load_package(eid, base):
    catalog, manifest, body, original, allow0, _ = base
    folder = PREVIOUS / "wave2_unsigned" / eid
    path = folder / "allowlist-v2.unsigned.json"
    raw = check(path, APPROVED[eid])
    payload = AllowlistPayload.model_validate_json(raw)
    assert raw == canonical_json(payload.model_dump(mode="json", by_alias=True))
    config = PipelineConfig.load(folder / "pipeline.json")
    assert (folder / "pipeline.json").read_bytes() == canonical_json(config.model_dump(mode="json"))
    assert len(manifest.documents) == len(catalog.bindings) == len(payload.entries) == 105
    assert check(folder / "manifest.json", MANIFEST) == body
    assert payload.entries == allow0.entries and payload.parsers == allow0.parsers
    assert payload.corpus_label == allow0.corpus_label and payload.namespace == allow0.namespace
    assert payload.binding.manifest_key == allow0.binding.manifest_key
    assert payload.binding.manifest_sha256 == MANIFEST and payload.binding.pipeline_config_hash == config.config_hash
    assert payload.binding.index_id == f"sl26-wave2-{eid.lower()}-extended-v1"
    assert payload.approval_epoch == 5 and payload.corpus_class == "research" and payload.remote_embedding is None
    assert payload.issued_at == datetime(2026,12,8,19,tzinfo=UTC)
    assert payload.expires_at == datetime(2026,12,22,14,tzinfo=UTC)
    assert payload.issued_at <= datetime.now(UTC) < payload.expires_at
    changes = {"pipeline_id": f"wave2-{eid.lower()}-extended"}
    if eid == "E004M":
        changes["embedding"] = original.embedding.model_copy(update={
            "model_id":"BAAI/bge-m3","revision":"57aacf8560157b7c1d4f771ce1a199877aeeec74",
            "dimension":1024,"query_prefix":"","passage_prefix":"","max_seq_length":512,
        })
        assert config.embedding.model_key != original.embedding.model_key
    else:
        changes["chunking"] = original.chunking.model_copy(update=(
            {"size_chars":900} if eid=="E011S" else {"overlap_chars":150}
        ))
        assert config.embedding.model_key == original.embedding.model_key
    assert config == original.model_copy(update=changes)
    return folder, path, config, payload


def verify_previous(urls, owner, keys, reference, base_configs):
    result = verify_baseline(urls, reference, base_configs, owner, keys)
    with connect(urls["extended"]["reader"]) as conn:
        conn.execute("SET default_transaction_read_only=on")
        for eid in ("E001L","E002R"):
            path, = (PREVIOUS/"attempt-official2"/eid).iterdir()
            pin = read(path/"index.json")
            envelope = check(owner/f"wave1-{eid.lower()}.epoch4.signed.json",pin["signature_sha256"])
            verified = verify_allowlist(envelope,keys,corpus_label=base_configs["extended"][4].corpus_label,min_epoch=4)
            assert verified.digest==pin["payload_sha256"]
            ApprovalPolicy(verified,source=RagRepository(conn),min_epoch=4).assert_active()
            index = pin["binding"]["index_id"]
            reader=PgIndexSearch(conn,index)
            assert reader.state=="SEALED" and reader.binding_sha256==pin["independent_approver"]["binding_sha256"]
            assert reader.content_digest_now()==reader.content_digest==pin["content_digest"]
            assert reader.members_digest_now()==reader.member_digest==pin["member_digest"]
            cid, = conn.execute("SELECT c.chunk_id FROM rag.chunks c JOIN rag.index_members m USING(chunk_set_id)"
                                " WHERE m.index_id=%s LIMIT 1",(index,)).fetchone()
            assert reader.authorize([cid],[])[0]=={cid}
            assert index_identity(reader.binding_sha256,reader.member_digest)==pin["index_identity"]
            result[eid]={"index_id":index,"authorization":"PASS","content_digest":reader.content_digest,
                         "member_digest":reader.member_digest}
    return result


def prepare_model(eid, config):
    from e000_model_preflight import cache_identity, memory, pin_cpu
    before = memory()
    assert before["system_available_bytes"] > 768*2**20 and before["swap_free_bytes"] > 2**31
    if eid == "E004M":
        prior = read(PREVIOUS/"wave2_unsigned/bge_cpu_smoke_receipt.json")
        assert prior["status"] == "PASS_CPU_SYNTHETIC_ONLY" and prior["model_key"] == config.embedding.model_key
        cache = Path(prior["local_cache_view"])
        root = cache/"models--BAAI--bge-m3"/"snapshots"/config.embedding.revision
        pinned = read(PREVIOUS/"wave2_unsigned/model_preflight.json")["bge-m3"]
        tree={r["path"]:r for r in read(PREVIOUS/"bge-m3-public-tree.json")}
        for name in pinned["matched_cached_file_revisions"]:
            entry = tree[name]
            file = root/name
            if "lfs" in entry:
                with file.open("rb") as stream:
                    assert file_digest(stream,"sha256").hexdigest()==entry["lfs"]["oid"]
            else:
                data=file.read_bytes()
                assert sha1(f"blob {len(data)}\0".encode()+data).hexdigest()==entry["oid"]
        import huggingface_hub.constants
        huggingface_hub.constants.HF_HUB_CACHE=str(cache)
        os.environ["HF_HUB_CACHE"]=str(cache)
        if before["system_available_bytes"] < 1500*2**20 or before["swap_free_bytes"] < 5*2**30:
            raise RuntimeError("insufficient pre-load BGE memory headroom")
    else:
        assert cache_identity()[0]==read(ROOT/"e000_model_preflight_receipt.json")["files_sha256"]
    pin_cpu()
    model = LocalModelEmbedder(config.embedding)
    start=perf_counter()
    v=model.embed_query("kiểm tra synthetic trước khi chạy")
    first=perf_counter()-start
    assert len(v)==config.embedding.dimension and all(math.isfinite(x) for x in v)
    assert abs(math.sqrt(math.fsum(x*x for x in v))-1)<1e-6
    assert model._inner is not None and model._inner._batch_size==config.embedding.batch_size==4
    model.embed_query("synthetic truncation "*700)
    assert model._inner.truncated_inputs==1
    after=memory()
    if eid=="E004M" and (after["system_available_bytes"]<512*2**20 or after["swap_free_bytes"]<4*2**30):
        raise RuntimeError("insufficient post-load BGE memory headroom")
    return model, {"first_synthetic_encode_including_load_s":first,"memory_before":before,"memory_after":after,
                   "exact_model_files":"VERIFIED","token_limit":512,"cpu_batch_size":4}


def build(path, config, verified, envelope, keys, base, urls, runtime, model):
    from e000_model_preflight import memory
    catalog, manifest, manifest_body, original, allow0, _ = base
    b = verified.payload.binding
    with connect(urls["approver"]) as conn:
        approval = approve_seal(conn,allowlist_bytes=envelope,keys=keys,manifest_bytes=manifest_body,
                                manifest_key=b.manifest_key,config=config,index_id=b.index_id,min_epoch=5)
    work=runtime/"extended"
    store=LocalBlobStore(work/"derived")
    raw=GoldEltInputStore(work/"input",catalog,b.manifest_key)
    parser=GoldJsonImporter(catalog)
    timings=[]
    vector_counter=Counter()
    def log(level,event,**fields):
        if event=="embed DONE":
            timings.append(fields["ms"])
            vector_counter["new"]+=fields["vectors"]
        if level in ("ERROR","WARNING"):
            with (path/"ingestion_diagnostics.jsonl").open("ab") as f:
                f.write(canonical_json({"event":event,**fields})+b"\n")
    started=perf_counter()
    before_embed=(model._inner.embedded_inputs,model._inner.truncated_inputs)
    with connect(urls["rag"]) as conn:
        repo=RagRepository(conn)
        result=run_elt(store=store,raw_store=raw,repo=repo,manifest_key=b.manifest_key,config=config,embedder=model,
                       index_id=b.index_id,allowlist=verified,policy=ApprovalPolicy(verified,source=repo,min_epoch=5),
                       parsers={"application/json":parser},log=log)
    elapsed=perf_counter()-started
    assert result.status=="SUCCEEDED" and result.index_state=="SEALED" and result.counts["documents:indexed"]==105, asdict(result)
    assert model._inner.embedded_inputs-before_embed[0]==vector_counter["new"]
    index_info={"binding":b.model_dump(mode="json"),"payload_sha256":verified.digest,
                "owner_key_fingerprint":FINGERPRINT,"signature_sha256":sha256_hex(envelope),
                "independent_approver":asdict(approval),"elt":asdict(result),"elapsed_s":elapsed,
                "embed_batches_total_s":sum(timings)/1000,"new_vectors":vector_counter["new"],
                "new_vector_truncations":model._inner.truncated_inputs-before_embed[1],
                "memory_after_build":memory()}
    locators, char_counts, token_counts, chunk_ids = 0, [], [], set()
    with connect(urls["reader"]) as conn:
        conn.execute("SET default_transaction_read_only=on")
        policy=ApprovalPolicy(verified,source=RagRepository(conn),min_epoch=5)
        policy.assert_active()
        reader=PgIndexSearch(conn,b.index_id)
        assert reader.state=="SEALED" and reader.binding["pipeline_config_hash"]==config.config_hash
        assert reader.binding_sha256==approval.binding_sha256
        assert reader.member_digest==reader.members_digest_now() and reader.content_digest==reader.content_digest_now()
        assert reader.model_key==config.embedding.model_key and reader.chunking_hash==config.chunking.config_hash
        original_reader=PgIndexSearch(conn,allow0.binding.index_id)
        if config.chunking==original.chunking:
            assert reader.member_digest==original_reader.member_digest
        members={r[0]:r[1:] for r in conn.execute(
            "SELECT d.document_id,d.source_sha256,d.metadata,s.parser_key FROM rag.index_members m"
            " JOIN rag.chunk_sets s USING(chunk_set_id) JOIN rag.documents d USING(document_id)"
            " WHERE m.index_id=%s",(b.index_id,))}
        assert set(members)==set(catalog.bindings)
        chunker=make_chunker(config.chunking)
        for doc in manifest.documents:
            policy.assert_active()
            pkey=verified.payload.parsers[doc.mime]
            assert members[doc.document_id]==(doc.sha256,doc.metadata.model_dump(mode="json",exclude_none=True),pkey)
            artifact=store.read(f"parsed/{doc.sha256}/{pkey}.json")
            cache = RagRepository(conn).parsed(doc.sha256,pkey)
            assert cache is not None and cache[2]==sha256_hex(artifact)
            segments=read_segments(artifact)
            expected={c.chunk_id:c for c in chunker.chunk(doc.document_id,pkey,segments)}
            assert expected and not chunk_ids.intersection(expected)
            assert reader.authorize(list(expected),[doc.document_id])==(set(expected),{doc.document_id})
            actual=reader.hydrate(list(expected))
            assert actual==expected
            if config.chunking==original.chunking:
                assert original_reader.hydrate(list(expected))==expected
            chunk_ids.update(actual)
            locators+=sum(len(c.locators) for c in actual.values())
            char_counts.extend(len(c.text) for c in actual.values())
            token_counts.extend(len(t) for t in model._inner._model.tokenizer(
                [config.embedding.passage_prefix+c.text for c in actual.values()],truncation=False)["input_ids"])
        vectors=conn.execute(
            "SELECT e.chunk_id,vector_dims(e.embedding),vector_norm(e.embedding)"
            " FROM rag.chunk_embeddings e JOIN rag.chunks c USING(chunk_id)"
            " JOIN rag.index_members m USING(chunk_set_id) WHERE m.index_id=%s AND e.model_key=%s",
            (b.index_id,reader.model_key)).fetchall()
        assert len(chunk_ids)==len(vectors) and {cid for cid,_,_ in vectors}==chunk_ids
        assert all(n==config.embedding.dimension and math.isfinite(norm) and abs(norm-1)<1e-6 for _,n,norm in vectors)
        assert len(token_counts)==len(char_counts)==len(chunk_ids)
        if len(chunk_ids)==vector_counter["new"]:
            assert sum(n>512 for n in token_counts)==index_info["new_vector_truncations"]
        env=conn.execute("SELECT current_setting('server_version'),extversion FROM pg_extension WHERE extname='vector'").fetchone()
        assert env[0].split()[0]=="17.12" and env[1]=="0.8.7"
        sizes=conn.execute(
            "SELECT sum(pg_column_size(e.embedding)) FROM rag.chunk_embeddings e JOIN rag.chunks c USING(chunk_id)"
            " JOIN rag.index_members m USING(chunk_set_id) WHERE m.index_id=%s AND e.model_key=%s",
            (b.index_id,reader.model_key)).fetchone()[0]
        hnsw=conn.execute("SELECT pg_relation_size(to_regclass(%s))",
                         ("rag.chunk_embeddings_hnsw_"+reader.model_key[:16],)).fetchone()[0]
        return index_info | {
            "index_identity":index_identity(reader.binding_sha256,reader.member_digest),
            "member_digest":reader.member_digest,"content_digest":reader.content_digest,
            "model_key":reader.model_key,"documents":105,"chunks":len(chunk_ids),"vectors":len(vectors),
            "postgres":env[0],"pgvector":env[1],"locators_exact_roundtrip":locators,
            "e000_exact_boundaries":config.chunking==original.chunking,
            "chunks_chars":stats(char_counts),"chunks_tokens":stats(token_counts),
            "truncated_chunks":sum(n>512 for n in token_counts),"vector_payload_bytes":sizes,
            "hnsw_model_relation_bytes_shared_db":hnsw,
        }


def read_segments(data):
    return [Segment(s["text"],s["locator"],s["kind"],tuple(s["section_path"]),tuple(s.get("source_locators") or ()))
            for s in json.loads(data)["segments"]]


def run_eval(path, config, verified, model, url, catalog):
    from e000_model_preflight import memory
    dev, qrel, files = evidence_inputs(set(catalog.bindings))
    past={x["qid"]:x for line in (BASE/"rankings.jsonl").read_bytes().splitlines() if (x:=json.loads(line))}
    base_latency=read(BASE/"metrics.json")["latency_ms"]["encode_search_authorize"]
    assert len(past)==len(dev)==73 and past.keys()==dev.keys()
    rows=[]
    with connect(url) as conn, (path/"rankings.jsonl").open("xb") as output:
        conn.execute("SET default_transaction_read_only=on")
        conn.execute("SET enable_indexscan=off")
        conn.execute("SET enable_bitmapscan=off")
        idx=verified.payload.binding.index_id
        reader=PgIndexSearch(conn,idx)
        doc_map=dict(conn.execute("SELECT c.chunk_id,c.document_id FROM rag.chunks c"
                                  " JOIN rag.index_members m USING(chunk_set_id) WHERE m.index_id=%s",(idx,)))
        policy=ApprovalPolicy(verified,source=RagRepository(conn),min_epoch=5)
        policy.assert_active()
        for q in ("synthetic search warmup","kiểm tra truy vấn khởi động","synthetic final warmup"):
            assert len(reader.search_dense(model.embed_query(q),50))==50
        for qid,(q,groups) in dev.items():
            assert qrel[qid]==past[qid]["qrels"]
            policy.assert_active()
            start=perf_counter()
            vector=model.embed_query(q)
            ranked=reader.search_dense(vector,50)
            assert len(ranked)==len({cid for cid,_ in ranked})==50
            ids=[cid for cid,_ in ranked]
            docs={doc_map[cid] for cid in ids}
            assert reader.authorize(ids,sorted(docs))==(set(ids),docs)
            policy.assert_active()
            end=perf_counter()
            grades=qrel[qid]
            chunks=[{"chunk_id":cid,"document_id":doc_map[cid],"cosine":score,
                     "judgment":grades.get(doc_map[cid],"UNJUDGED")} for cid,score in ranked]
            assert all(math.isfinite(c["cosine"]) for c in chunks)
            e=evaluate([c["document_id"] for c in chunks],grades)
            for s,k in SERIES.items():
                for m,v in independently_score(chunks[:k],grades).items():
                    assert math.isclose(v,e[s]["metrics"][m],abs_tol=1e-14)
            def positive(items):
                return {c["document_id"] for c in items if grades.get(c["document_id"],0)>0}
            old50,old10=positive(past[qid]["chunk_top50"]),positive(past[qid]["chunk_top10"])
            new50,new10=positive(chunks),positive(chunks[:10])
            tags=groups+[f"topic:{t}" for t, phrases in {
                "eligibility":("điều kiện","đủ điều kiện","eligib","đối tượng","gpa","ứng viên"),
                "deadline":("deadline","hạn nộp","hạn cuối","thời hạn","khi nào"),
                "application":("hồ sơ","application","giấy tờ","đăng ký","nộp đơn"),
                "funding":("funding","tài trợ","chi phí","trợ cấp","học phí","quyền lợi"),
                "multi_condition":("đồng thời","cả hai","đồng thời","cần những","multiple"),
            }.items() if any(term in q.casefold() for term in phrases)]
            row={"qid":qid,"groups":tags,"chunk_top50":chunks,"chunk_top10":chunks[:10],"series":e,
                 "latency_ms":(end-start)*1000,"qrels":grades,"e000_missed_positive_candidate":not old50,
                 "positive_candidate_added":sorted(new50-old50),"positive_candidate_lost":sorted(old50-new50),
                 "positive_final_added":sorted(new10-old10),"positive_final_lost":sorted(old10-new10),
                 "had_positive_final":bool(old10),"has_positive_final":bool(new10),"has_positive_candidate":bool(new50)}
            output.write(canonical_json(row)+b"\n")
            output.flush()
            rows.append(row)
    assert len(rows)==73
    rankings={s:aggregate([r["series"][s]["metrics"] for r in rows]) for s in SERIES}
    diagnostics={}
    comparisons={}
    for s,k in SERIES.items():
        obs=[r["series"][s] for r in rows]
        n=sum(m["chunk_count"] for m in obs)
        d=sum(m["unique_depth"] for m in obs)
        coverage = [len({c["document_id"] for c in r["chunk_top50"][:k] if r["qrels"].get(c["document_id"],0)>0})/
                    sum(v>0 for v in r["qrels"].values()) for r in rows]
        diagnostics[s]={"unique_depth":stats([m["unique_depth"] for m in obs]),"duplicate_share":1-d/n,
                        "unjudged_share":sum(m["unjudged_documents"] for m in obs)/d,
                        "queries_with_positive":sum(v>0 for v in coverage),"macro_positive_recall_at_budget":mean(coverage)}
        comparisons[s]={m:paired([r["series"][s]["metrics"][m] for r in rows],
                                  [past[r["qid"]]["series"][s]["metrics"][m] for r in rows]) for m in METRICS}
    groups={}
    for group in sorted({g for row in rows for g in row["groups"]}):
        subset=[r for r in rows if group in r["groups"]]
        groups[group]={"n":len(subset),"deltas_primary":{m:mean(r["series"]["docs_from_top10_chunks"]["metrics"][m]-
            past[r["qid"]]["series"]["docs_from_top10_chunks"]["metrics"][m] for r in subset) for m in METRICS}}
    latency=stats([r["latency_ms"] for r in rows])
    return {"status":"COMPLETE","queries":73,"failed_queries":0,"metrics":rankings,"diagnostics":diagnostics,
            "paired_e000":comparisons,"projection_files":files,"groups":groups,"latency_ms":latency,
            "latency_deltas_e000":{k:{"absolute":latency[k]-base_latency[k],
                                     "relative":(latency[k]-base_latency[k])/base_latency[k]} for k in ("mean","p50","p95")},
            "e000_top50_miss_rescued":sum(r["e000_missed_positive_candidate"] and r["has_positive_candidate"] for r in rows),
            "final_positive_queries_added":sum(not r["had_positive_final"] and r["has_positive_final"] for r in rows),
            "final_positive_queries_lost":sum(r["had_positive_final"] and not r["has_positive_final"] for r in rows),
            "memory_after_eval":memory(),"independent_recompute":"PASS"}


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("eid",choices=APPROVED)
    ap.add_argument("--port",type=int,required=True)
    ap.add_argument("--attempt",required=True)
    args=ap.parse_args()
    assert __debug__ and args.attempt.isalnum() and os.environ["PYTHONHASHSEED"]=="0"
    assert subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()==CANDIDATE
    path=OUT/"runs"/args.attempt/args.eid/str(uuid4())
    path.mkdir(parents=True)
    cpu=process_time()
    stage="evidence"
    try:
        baseline()
        verify_tape(PREVIOUS,"COMPLETION_SHA256SUMS.txt","35b7420a128ce2c7e2b4b2e3f1ff5e49981bd302414a80d3a7cb7874190cfee0")
        base_configs=dict(controls())
        base=base_configs["extended"]
        folder,unsigned,config,payload=load_package(args.eid,base)
        owner=Path(os.environ["LOCALAPPDATA"])/"ScholarLens/phase9c-owner"
        public=(owner/"owner.ed25519.pub").read_text(encoding="ascii").strip()
        assert sha256_hex(base64.urlsafe_b64decode(public+"="))==FINGERPRINT
        keys=trusted_keys(f"{OWNER}={public}")
        runtime=Path(read(ROOT/"e000-owner-approved-local-storage.json")["owner_local_runtime"])
        urls={}
        for name in ("strict","extended"):
            stored=read(runtime/f"{name}.private-connections.json")
            assert all(conninfo_to_dict(v)["host"]=="127.0.0.1" for v in stored.values())
            urls[name]={k:make_conninfo(v,port=args.port) for k,v in stored.items()}
        reference=read(ROOT/"e000-owner-approved-execution.json")
        old=verify_previous(urls,owner,keys,reference,base_configs)
        assert old["extended"]["floor"]<=5 and payload.allowlist_id not in old["extended"]["revoked"]
        save(path/"start.json",{"run_id":path.name,"eid":args.eid,"utc":datetime.now(UTC).isoformat(),
                                "candidate":CANDIDATE,"previous":old,"experiment":read(folder/"experiment.json"),
                                "config":config.model_dump(mode="json")})
        stage="sign"
        signed=owner/f"wave2-{args.eid.lower()}.epoch5.signed.json"
        if not signed.exists():
            check(unsigned,APPROVED[args.eid])
            subprocess.run([sys.executable,"-m","sarag.jobs.cli","sign-allowlist","--payload",str(unsigned),"--key",
                            str(owner/"owner.ed25519.key"),"--key-id",OWNER,"--out",str(signed)],check=True,
                           stdout=subprocess.DEVNULL)
        envelope=signed.read_bytes()
        verified=verify_allowlist(envelope,keys,corpus_label=payload.corpus_label,min_epoch=5)
        assert verified.payload==payload and verified.digest==APPROVED[args.eid]
        with connect(urls["extended"]["reader"]) as conn:
            ApprovalPolicy(verified,source=RagRepository(conn),min_epoch=5).assert_active()
        stage="model_preflight"
        model,preflight=prepare_model(args.eid,config)
        save(path/"model.json",preflight)
        stage="build"
        index=build(path,config,verified,envelope,keys,base,urls["extended"],runtime,model)
        save(path/"index.json",index)
        print(f"{args.eid} sealed {index['chunks']} chunks",flush=True)
        stage="eval"
        metrics=run_eval(path,config,verified,model,urls["extended"]["reader"],base[0])
        stage="postverify"
        assert verify_previous(urls,owner,keys,reference,base_configs)==old
        delta=metrics["paired_e000"]["docs_from_top10_chunks"]
        decision=("KEEP_CANDIDATE" if delta["doc_recall_at_5"]["absolute"]>0 and delta["doc_ndcg_linear_at_10"]["absolute"]>=0
                  else "REFINE" if any(item["absolute"]>0 for item in delta.values()) else "REJECT")
        save(path/"metrics.json",metrics|{"decision":decision,"process_cpu_total_s":process_time()-cpu})
        print(f"{args.eid} complete {path.name} {decision}",flush=True)
    except BaseException as error:
        from e000_model_preflight import memory
        save(path/"failure.json",{"eid":args.eid,"stage":stage,"type":type(error).__name__,
                                  "memory":memory(),"utc":datetime.now(UTC).isoformat()})
        raise


if __name__=="__main__":
    main()
