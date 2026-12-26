"""Recompute the full experiment comparison from the saved Dev rankings."""

from collections import Counter
import csv
import json
from math import isclose
import os
from pathlib import Path
from statistics import mean
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
sys.path[:0]=[str(ROOT),str(ROOT/"wave1")]
from e000_metrics import METRICS, SERIES
from wave1 import BASE, baseline, independently_score, paired

ORDER=("E000","E001L","E002R","E003D","E011S","E011O","E004M","E001","E004Q")
MODELS=("E000","E004M","E004Q")
LABELS={"E000":"Multilingual E5-small","E004M":"BGE-M3","E004Q":"Qwen3-Embedding-0.6B"}
DESIGNS={
    "E000":"E5 fixed 1200/0, dense",
    "E001L":"Application BM25 only on E000 chunks",
    "E002R":"E5 + BM25, RRF(60), 50 each, 50 fused",
    "E003D":"Offline first distinct document on E000 candidates kept at ten",
    "E011S":"E5 fixed 900/0, dense",
    "E011O":"E5 fixed 1200/150, dense",
    "E004M":"BGE-M3 fixed 1200/0, dense",
    "E001":"Structural Gold parser + section-aware 1200/0, E5 dense",
    "E004Q":"Qwen3 bfloat16 fixed 1200/0, dense",
}
ALT={"E002R":"E001L","E004Q":"E004M","E004M":"E004Q","E001":"E011O"}


def read(path):
    return json.loads(path.read_bytes())


def save(path,value):
    with path.open("x",encoding="utf-8") as out:
        json.dump(value,out,indent=2,ensure_ascii=False,sort_keys=True)
        out.write("\n")


def relative(path):
    return Path(os.path.relpath(path,HERE)).as_posix()


def paths():
    out={"E000":BASE}
    for eid in ("E001L","E002R"):
        out[eid],=(ROOT/"wave1_completion/attempt-official2"/eid).iterdir()
    replay=read(ROOT/"wave1/E003D/official_run.json")["run_id"]
    out["E003D"]=ROOT/"wave1/E003D/runs"/replay
    for eid in ("E011S","E011O","E004M"):
        out[eid],=(ROOT/"wave2_execution/runs/official1"/eid).iterdir()
    for eid in ("E001","E004Q"):
        hits=sorted((HERE/"runs").glob(f"*/{eid}/*/metrics.json"))
        if hits:
            out[eid]=hits[-1].parent
    return out


def positives(record,budget):
    grade=record["qrels"]
    return {x["document_id"] for x in record[f"chunk_top{budget}"] if grade.get(x["document_id"],0)>0}


def compare(eid, other, qids, ranks):
    return {s:{m:paired([ranks[eid][q]["series"][s]["metrics"][m] for q in qids],
                        [ranks[other][q]["series"][s]["metrics"][m] for q in qids])
               for m in METRICS} for s in SERIES}


def runtime_summary(eid,path,info):
    if eid=="E003D":
        return {"kind":"OFFLINE_REPLAY","latency_ms":None,
                "selector_overhead_ms":info["selector_paired_overhead_ms"],"chunks":438,
                "config":relative(path/"configuration.json"),"storage":"E000 snapshot replay"}
    if eid=="E000":
        base=read(ROOT/"e000-owner-approved-execution.json")["indexes"]["extended"]
        return {"kind":"OFFICIAL","latency_ms":info["latency_ms"]["encode_search_authorize"],
                "chunks":base["chunks"],"model_key":base["model_key"],"index_id":base["index_id"],
                "index_identity":base["index_identity"],"storage":base["storage_relation_bytes"],
                "build":base["timing"],"peak_working_set_bytes":info["memory_after"]["peak_working_set_bytes"],
                "resource_evidence":relative(ROOT/"e000-owner-approved-execution.json"),
                "config":relative(ROOT/"E000_UNSIGNED_RUNTIME/extended/pipeline.json")}
    idx=read(path/"index.json")
    tr=info["latency_ms"]
    memory=info.get("memory_after_eval") or info.get("memory_after")
    model=read(path/"model.json") if (path/"model.json").is_file() else {}
    return {"kind":"OFFICIAL","latency_ms":tr,"chunks":idx["chunks"],"vectors":idx["vectors"],
            "model_key":idx["model_key"],"index_id":idx["binding"]["index_id"],
            "index_identity":idx["index_identity"],"peak_working_set_bytes":memory["peak_working_set_bytes"],
            "build":idx.get("elapsed_s",idx.get("seal_wall_s")),"embedding_s":idx.get("embed_batches_total_s",0),
            "first_synthetic_encode_including_load_s":model.get("first_synthetic_encode_including_load_s"),
            "memory_before_model":model.get("memory_before"),"memory_after_model":model.get("memory_after"),
            "memory_after_build":idx.get("memory_after_build"),"memory_after_eval":memory,
            "tokens":idx.get("chunks_tokens"),"characters":idx.get("chunks_chars"),
            "truncated_chunks":idx.get("truncated_chunks"),
            "exact_chunk_duplicate_excess":idx.get("exact_text_duplicate_excess"),
            "hnsw_model_relation_bytes":idx.get("hnsw_model_relation_bytes_shared_db"),
            "vector_payload_bytes":idx.get("vector_payload_bytes"),"resource_evidence":relative(path/"index.json"),
            "model_evidence":relative(path/"model.json") if (path/"model.json").is_file() else None,
            "config":relative(path/"start.json")}


def main():
    baseline()
    locations=paths()
    ranks={eid:{r["qid"]:r for line in (loc/"rankings.jsonl").read_text(encoding="utf-8").splitlines() if (r:=json.loads(line))}
           for eid,loc in locations.items()}
    master=ranks["E000"]
    qids=list(master)
    assert len(qids)==73 and all(qs.keys()==master.keys() for qs in ranks.values())
    info={eid:read(loc/"metrics.json") for eid,loc in locations.items()}
    resources={eid:runtime_summary(eid,loc,info[eid]) for eid,loc in locations.items()}
    comparisons={}
    per_query=[]
    for eid in locations:
        for qid,r in ranks[eid].items():
            assert r["qrels"]==master[qid]["qrels"]
            for s,limit in SERIES.items():
                exact=independently_score(r[f"chunk_top{limit}"],r["qrels"])
                assert all(isclose(v,r["series"][s]["metrics"][m],abs_tol=1e-14) for m,v in exact.items())
        comparisons[eid]={}
        if eid!="E000":
            comparisons[eid]["E000"]=compare(eid,"E000",qids,ranks)
            if ALT.get(eid) in locations:
                comparisons[eid][ALT[eid]]=compare(eid,ALT[eid],qids,ranks)
        for s,limit in SERIES.items():
            for m in METRICS:
                actual=mean(ranks[eid][q]["series"][s]["metrics"][m] for q in qids)
                assert isclose(actual,info[eid]["metrics"][s][m]["value"],abs_tol=1e-14)
        for q in qids:
            row=ranks[eid][q]
            per_query.append({"id":eid,"qid":q,"groups":row["groups"],
                            "candidate_gained":sorted(positives(row,50)-positives(master[q],50)),
                            "candidate_lost":sorted(positives(master[q],50)-positives(row,50)),
                            "final_gained":sorted(positives(row,10)-positives(master[q],10)),
                            "final_lost":sorted(positives(master[q],10)-positives(row,10)),
                            "metric_delta":{s:{m:row["series"][s]["metrics"][m]-master[q]["series"][s]["metrics"][m]
                                               for m in METRICS} for s in SERIES}})
    with (HERE/"per_query_gain_loss.jsonl").open("x",encoding="utf-8") as f:
        for line in per_query:
            f.write(json.dumps(line,ensure_ascii=False,sort_keys=True)+"\n")
    save(HERE/"paired_comparisons.json",comparisons)
    save(HERE/"resource_comparison.json",resources)
    rows=[]
    for eid in ORDER:
        if eid not in locations:
            continue
        decision="KEEP_REFERENCE" if eid=="E000" else info[eid]["decision"]
        for label,series in zip("AB",SERIES,strict=True):
            m=[info[eid]["metrics"][series][key]["value"] for key in METRICS]
            d0=[comparisons[eid].get("E000",{}).get(series,{}).get(key,{}) for key in METRICS]
            da=companions(comparisons[eid],ALT.get(eid),series)
            rt=resources[eid]
            lat=rt["latency_ms"] or {}
            latency0=latency_delta(lat,resources["E000"]["latency_ms"]) if eid!="E000" else {}
            latency_alt=latency_delta(lat,resources[ALT[eid]]["latency_ms"]) if ALT.get(eid) in resources else {}
            r={"experiment":eid,"parent":"—" if eid=="E000" else "E000","comparator":ALT.get(eid,"—"),
               "series":label,"configuration":DESIGNS[eid],"recall":m[0],"mrr":m[1],"ndcg":m[2],
               "delta_recall":d0[0].get("absolute"),"delta_mrr":d0[1].get("absolute"),"delta_ndcg":d0[2].get("absolute"),
               "relative_delta_vector":json.dumps([j.get("relative") for j in d0]),
               "comparator_delta_vector":json.dumps(da),"paired_details":json.dumps(d0),
               "mean_ms":lat.get("mean"),"p50_ms":lat.get("p50"),"p95_ms":lat.get("p95"),
               "latency_delta_e000":json.dumps(latency0),"latency_delta_comparator":json.dumps(latency_alt),
               "candidate_coverage":sum(bool(positives(ranks[eid][q],50)) for q in qids),
               "run_id":locations[eid].name,"decision":decision,"index_id":rt.get("index_id"),
               "resource_evidence":rt.get("resource_evidence"),"exact_config":rt["config"],
               "metrics_file":relative(locations[eid]/"metrics.json")}
            rows.append(r)
    with (HERE/"FULL_EXPERIMENT_HISTORY.csv").open("x",encoding="utf-8",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    misses=[q for q in qids if not positives(master[q],50)]
    assert len(misses)==11
    models=[eid for eid in MODELS if eid in locations]
    cue={}
    counts=Counter()
    for q in qids:
        retrieval={eid:sorted(positives(ranks[eid][q],50)) for eid in models}
        key="".join("1" if retrieval[eid] else "0" for eid in models)
        counts[key]+=1
        cue[q]={"signature":key,"e000_miss":q in misses,"positive_top50":retrieval}
    cases={}
    if len(models)==3:
        for label,bits in {
            "qwen_only_all_models":{"001"},"bge_positive_qwen_miss":{"010","110"},
            "qwen_positive_bge_miss":{"001","101"},"all_positive":{"111"},"all_miss":{"000"},
        }.items():
            cases[label]=[q for q in qids if cue[q]["signature"] in bits]
    save(HERE/"three_model_complementarity.json",{"model_order":models,"patterns":dict(counts),"cases":cases,
              "e000_misses":{q:cue[q] for q in misses},"all_dev_queries":cue})
    structure={}
    if "E001" in locations:
        selection=read(locations["E001"]/"structure_and_frozen_slices.json")
        assert selection["qid_slices"].keys()==master.keys()
        for k in ("UNKNOWN_ONLY","EXPLICIT_ONLY","MIXED"):
            selected=[q for q in qids if selection["qid_slices"][q]==k]
            structure[k]={"queries":len(selected),"paired_e000":compare("E001","E000",selected,ranks) if selected else None}
        save(HERE/"e001_scope_slice_results.json",{"definition":selection["definition"],"results":structure,
             "segments_and_cells":selection["counts"],
             "chunk_scopes":read(locations["E001"]/"index.json")["structural_chunk_counts"]})
    create_report(rows,models,resources,cases,counts,structure,locations,info,comparisons)
    save(HERE/"workbook_rows.json",rows)


def companions(comparison,other,series):
    return [comparison.get(other,{}).get(series,{}).get(key,{}).get("absolute") for key in METRICS]


def latency_delta(current,parent):
    if not current or not parent:
        return {}
    return {k:{"absolute_ms":current[k]-parent[k],"relative":current[k]/parent[k]-1}
            for k in ("mean","p50","p95")}


def create_report(rows,models,resources,cases,patterns,structure,locations,info,comparisons):
    lines=["# ScholarLens · Final Wave 2 comparison","",
           "SL26_DOC_E000_V1 on the same 73 Extended Development questions. "
           "A deduplicates the final ten chunks. B creates unique document ranks from the fifty candidates. "
           "All decisions are provisional.","",
           "| Experiment | Series | Recall@5 | MRR best@10 | Linear nDCG@10 | p95 CPU ms | Decision |",
           "|---|---|---:|---:|---:|---:|---|"]
    for r in rows:
        p95=f"{r['p95_ms']:.2f}" if r["p95_ms"] is not None else "NOT_RUN"
        lines.append(f"| {r['experiment']} | {r['series']} | {r['recall']:.6f} | {r['mrr']:.6f} | {r['ndcg']:.6f} | {p95} | {r['decision']} |")
    lines+=["","## Embedding models","",
            "| Model | A Recall / MRR / nDCG | Top-50 queries with positives | Mean / p50 / p95 ms | Peak process GiB | Build / embed s | Vector payload B |",
            "|---|---|---:|---|---:|---|---:|"]
    for eid in models:
        r=next(r for r in rows if r["experiment"]==eid and r["series"]=="A")
        x=resources[eid]
        build=("103.02 / 95.81" if eid=="E000" else f"{x['build']:.2f} / {x['embedding_s']:.2f}")
        lines.append(f"| {LABELS[eid]} | {r['recall']:.6f} / {r['mrr']:.6f} / {r['ndcg']:.6f} | {r['candidate_coverage']}/73"
                     f" | {r['mean_ms']:.2f} / {r['p50_ms']:.2f} / {r['p95_ms']:.2f} "
                     f"| {x['peak_working_set_bytes']/2**30:.2f} | {build} | {x.get('vector_payload_bytes','—')} |")
    frontier=[]
    primary={eid:next(r for r in rows if r["experiment"]==eid and r["series"]=="A") for eid in models}
    for eid,m in primary.items():
        if not any(other!=eid and all(n[k]>=m[k] for k in ("recall","mrr","ndcg")) and
                   n["p95_ms"]<=m["p95_ms"] and (
                       any(n[k]>m[k] for k in ("recall","mrr","ndcg")) or n["p95_ms"]<m["p95_ms"]
                   ) for other,n in primary.items()):
            frontier.append(eid)
    lines+=["",f"The observed Dev Pareto set across the three metrics and p95 includes {', '.join(frontier)}. "
             "Storage, peak memory and build costs are listed separately. CPU samples are from separate local runs. "
             "E5-small stays the lightweight reference. BGE-M3 and Qwen3 have independent vector identities. "
             "Qwen3 uses the approved bfloat16 and query instruction. These model comparisons include the "
             "encoder-specific pooling, tokenization and precision. Final model choice requires separate Validation approval.",
             "",f"Top-50 positive-hit signatures (model order {', '.join(models)}): {dict(sorted(patterns.items()))}. "
             "A 1 indicates at least one judged positive for that query. [Per-query complementarity](three_model_complementarity.json).",
             "", ", ".join(f"{k} = {len(v)}" for k,v in cases.items()) + "." if cases else ""]
    lines+=["", "## Structural coverage slices",""]
    if structure:
        proof=read(locations["E001"]/"structure_and_frozen_slices.json")
        idx=read(locations["E001"]/"index.json")
        counts=proof["counts"]
        lines.extend([f"{counts['heading_segments']:,}/{counts['segments']:,} segments contain approved heading context, "
                      f"from {len(proof['heading_documents'])}/105 documents. "
                      f"The rehearsal preserved {counts['cell_locators']:,} table cell locators. "
                      f"The {idx['chunks']} persisted chunks match the preflight IDs, with "
                      f"{idx['structural_chunk_counts'].get('EXPLICIT',0)} explicit and "
                      f"{idx['structural_chunk_counts'].get('UNKNOWN',0)} UNKNOWN.",
                      ""])
    for k,v in structure.items():
        lines.append(f"- {k}: {v['queries']} queries"+(
            f", A Recall delta {v['paired_e000']['docs_from_top10_chunks']['doc_recall_at_5']['absolute']:+.6f}."
            if v["queries"] else "."))
    lines+=["","E001 changes the structural parser and chunker together. Slice membership was frozen from E000 final "
             "candidate documents and structural heading coverage before E001 retrieval. QREL never controls the parser or retrieval.",
             "", "[History and comparator deltas](FULL_EXPERIMENT_HISTORY.csv) · [Paired bootstrap](paired_comparisons.json) · "
             "[Per-query gains and losses](per_query_gain_loss.jsonl) · [Resource evidence](resource_comparison.json)."]
    for eid in ("E001","E004Q"):
        if eid in locations:
            base=relative(locations[eid])
            lines.append(f"- {eid} [metrics]({base}/metrics.json), [ranks]({base}/rankings.jsonl), [seal]({base}/index.json).")
        else:
            lines.append(f"- {eid} is blocked. See the run failure evidence.")
    for eid in ("E004Q","E001"):
        if eid not in locations:
            continue
        m=info[eid]
        x=resources[eid]
        lines.extend(["",f"## {eid} · Official Dev analysis","",
                      f"Top-50 positives rescued from E000 misses: {m['e000_top50_miss_rescued']}/11. "
                      f"Final positive-query gains/losses: {m['final_positive_queries_added']}/{m['final_positive_queries_lost']}. "
                      f"Chunks/vectors: {x['chunks']}/{x['vectors']}. "
                      f"Truncated inputs: {x['truncated_chunks']}/{x['chunks']}. "
                      f"Global exact-text duplicate excess: {x['exact_chunk_duplicate_excess']}.",
                      "", "| Series | Positive queries | Macro positive recall at budget | Mean unique docs | Duplicate share | Unjudged share |",
                      "|---|---:|---:|---:|---:|---:|"])
        for label,series in zip("AB",SERIES,strict=True):
            d=m["diagnostics"][series]
            lines.append(f"| {label} | {d['queries_with_positive']}/73 | {d['macro_positive_recall_at_budget']:.4f} "
                         f"| {d['unique_depth']['mean']:.2f} | {d['duplicate_share']:.2%} | {d['unjudged_share']:.2%} |")
        lines.extend(["", "| Comparator | A metric | Delta | Queries up / down / unchanged |",
                      "|---|---|---:|---:|"])
        for comp,results in comparisons[eid].items():
            for key,value in results[next(iter(SERIES))].items():
                lines.append(f"| {comp} | {key} | {value['absolute']:+.6f} | "
                             f"{value['improved']} / {value['declined']} / {value['unchanged']} |")
        lines.extend(["", "| Query group | n | A ΔRecall | A ΔMRR | A ΔnDCG |","|---|---:|---:|---:|---:|"])
        for group,row in sorted(m["groups"].items()):
            values=row["deltas_primary"]
            lines.append(f"| {group} | {row['n']} | "+
                         " | ".join(f"{values[key]:+.4f}" for key in METRICS)+" |")
        pre=x["memory_before_model"]
        after=x["memory_after_model"]
        lines.extend(["",f"First synthetic encode including model load: {x['first_synthetic_encode_including_load_s']:.2f} s. "
                      f"Host available memory before/after model preflight: {pre['system_available_bytes']/2**30:.2f} / "
                      f"{after['system_available_bytes']/2**30:.2f} GiB. "
                      f"Elapsed ELT and seal: {x['build']:.2f} s, embedding: {x['embedding_s']:.2f} s. "
                      f"CPU time for the evaluation process: {m['process_cpu_total_s']:.2f} s."])
        if m.get("evaluation_resumed_from_existing_seal"):
            lines.extend(["", "The first evaluation invocation stopped before writing any rankings because the local "
                          "runner referenced an undefined JSON helper. The corrected invocation verified and reused the "
                          "same sealed index and signed approval. It computed zero document vectors. "
                          "The preserved failure and reader-only recovery receipts are in the run directory."])
    load=HERE/"QWEN_STARTUP_DIAGNOSTIC.json"
    if load.is_file():
        timing=read(load)
        lines.extend(["", "## Separate Qwen3 startup measurement", "",
                      f"In the offline synthetic process, loading the cached weights and tokenizer took "
                      f"{timing['weights_tokenizer_load_seconds']:.2f} s after "
                      f"{timing['library_import_seconds']:.2f} s of library import. The first synthetic encode after "
                      f"load took {timing['first_synthetic_encode_seconds_after_load']:.2f} s. "
                      "[Startup receipt](QWEN_STARTUP_DIAGNOSTIC.json)."])
    (HERE/"FINAL_WAVE2_REPORT.md").write_text("\n".join(lines)+"\n",encoding="utf-8")


if __name__=="__main__":
    main()
