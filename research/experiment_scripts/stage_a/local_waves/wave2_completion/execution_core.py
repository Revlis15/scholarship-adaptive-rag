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

def build(path, config, verified, envelope, keys, base, urls, runtime, model, parser):
    from e000_model_preflight import memory
    catalog, manifest, manifest_body, original, allow0, _ = base
    b = verified.payload.binding
    with connect(urls["approver"]) as conn:
        approval = approve_seal(conn,allowlist_bytes=envelope,keys=keys,manifest_bytes=manifest_body,
                                manifest_key=b.manifest_key,config=config,index_id=b.index_id,min_epoch=6)
    work=runtime/"extended"
    store=LocalBlobStore(work/"derived")
    raw=GoldEltInputStore(work/"input",catalog,b.manifest_key)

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
                       index_id=b.index_id,allowlist=verified,policy=ApprovalPolicy(verified,source=repo,min_epoch=6),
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
    text_digests, structural_digests = Counter(), {}
    structural_chunk_counts = Counter()
    with connect(urls["reader"]) as conn:
        conn.execute("SET default_transaction_read_only=on")
        policy=ApprovalPolicy(verified,source=RagRepository(conn),min_epoch=6)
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
            from hashlib import sha256
            chunk_ids.update(actual)
            text_digests.update(sha256(c.text.encode("utf-8")).hexdigest() for c in actual.values())
            structural_digests[doc.document_id] = [c.chunk_id for c in expected.values()]
            if config.chunking.strategy == "section_aware":
                for c in actual.values():
                    scopes = {tuple(segments[a["block_ordinal"]].section_path) for a in c.locators}
                    assert len(scopes) == 1
                    scope, = scopes
                    structural_chunk_counts["UNKNOWN" if scope[0] == "section:UNKNOWN" else "EXPLICIT"] += 1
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
        if config.chunking.strategy == "section_aware":
            observed = sha256()
            for doc in manifest.documents:
                observed.update(canonical_json({"document":doc.document_id,"chunks":structural_digests[doc.document_id]}))
            assert observed.hexdigest() == "82257bc42fd7ed0d73ef69a2612032c391eeba01b8caf67da7a55825c00847e4", "E001 chunk identities diverged from rehearsal"
            assert len(chunk_ids) == 673, "E001 count differs from rehearsal"
        else:
            assert len(chunk_ids) == 438, "E004Q must retain all baseline chunks"
        return index_info | {
            "exact_text_duplicate_excess":sum(n-1 for n in text_digests.values()),
            "structural_chunk_counts":dict(structural_chunk_counts),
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
    base_latency=json.loads((BASE/"metrics.json").read_bytes())["latency_ms"]["encode_search_authorize"]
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
        policy=ApprovalPolicy(verified,source=RagRepository(conn),min_epoch=6)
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



