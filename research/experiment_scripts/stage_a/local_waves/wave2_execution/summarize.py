"""Produce registry and human-readable comparison from verified receipts."""

import csv
import json
from pathlib import Path
import sys

OUT=Path(__file__).resolve().parent
ROOT=OUT.parent
sys.path.insert(0,str(ROOT))
from e000_metrics import SERIES, METRICS

BASE=ROOT/"official_e000/runs/90188da8-f189-447a-b474-7600e51858a9"
EIDS=("E011S","E011O","E004M")


def read(p):
    return json.loads(p.read_bytes())


def main():
    entries={}
    for eid in EIDS:
        paths=sorted((OUT/"runs").glob(f"*/{eid}/*/metrics.json"))
        if paths:
            path=paths[-1].parent
            values=read(path/"metrics.json")
            index=read(path/"index.json")
            assert values["queries"]==73 and values["failed_queries"]==0
            assert index["documents"]==105 and index["chunks"]==index["vectors"]
            assert values["independent_recompute"]=="PASS"
            entries[eid]=(path,values,index)
    baseline=read(BASE/"metrics.json")
    comparisons=[]
    for eid,(path,metrics,index) in entries.items():
        for label,series in zip("AB",SERIES,strict=True):
            row={"id":eid,"parent":"E000","series":label,"projection":"EXTENDED_DEV","run":path.name,
                 "status":"COMPLETE","decision":metrics["decision"],"mean_ms":metrics["latency_ms"]["mean"],
                 "p50_ms":metrics["latency_ms"]["p50"],"p95_ms":metrics["latency_ms"]["p95"],
                 "delta_mean_ms":metrics["latency_deltas_e000"]["mean"]["absolute"],
                 "documents":index["documents"],"chunks":index["chunks"],"vectors":index["vectors"],
                 "model_key":index["model_key"],"index_identity":index["index_identity"],
                 "evidence":str((path/"metrics.json").relative_to(OUT).as_posix())}
            for key in METRICS:
                row[key]=metrics["metrics"][series][key]["value"]
                delta=metrics["paired_e000"][series][key]
                row[f"{key}_abs_delta"]=delta["absolute"]
                row[f"{key}_rel_delta"]=delta["relative"]
                row[f"{key}_queries_up"]=delta["improved"]
                row[f"{key}_queries_down"]=delta["declined"]
                row[f"{key}_queries_same"]=delta["unchanged"]
                row[f"{key}_paired_ci"]=json.dumps(delta["paired_bootstrap_95"])
            comparisons.append(row)
    with (OUT/"official_registry.csv").open("x",encoding="utf-8",newline="") as handle:
        writer=csv.DictWriter(handle,fieldnames=list(comparisons[0]))
        writer.writeheader()
        writer.writerows(comparisons)
    lines=["# ScholarLens · Wave 2 official comparison","",
           "Both series retain the frozen Extended Development projection and SL26_DOC_E000_V1. "
           "A uses deduplication of Top-10 chunks. B uses unique document ranks from Top-50 chunks.",
           "", "| Experiment | Series | Recall@5 | MRR best@10 | nDCG linear@10 | Warm mean / p50 / p95 ms | Decision |",
           "|---|---|---:|---:|---:|---|---|"]
    for letter, s in zip("AB",SERIES,strict=True):
        r,m,n=(baseline["metrics"][s][k]["value"] for k in METRICS)
        lines.append(f"| E000 | {letter} | {r:.6f} | {m:.6f} | {n:.6f} | 42.35 / 42.19 / 50.20 | KEEP_REFERENCE |")
    for row in comparisons:
        r,m,n=(row[k] for k in METRICS)
        lines.append(f"| {row['id']} | {row['series']} | {r:.6f} | {m:.6f} | {n:.6f} | "
                     f"{row['mean_ms']:.2f} / {row['p50_ms']:.2f} / {row['p95_ms']:.2f} | {row['decision']} |")
    for eid in EIDS:
        if eid not in entries:
            lines.append(f"| {eid} | — | — | — | — | — | BLOCKED · see failure evidence |")
    lines+=["","## Resources and end-to-end verification","",
            "| Experiment | Chunks / vectors | New vectors | Truncated | Chunk token p50 / p95 | First synthetic encode incl. model load (s) | Build / embed (s) | Vector payload B | Model HNSW relation B | Peak process WS MiB |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
            "| E000 | 438 | 438 | 1 | 279 / 348 | — | 103.02 / 95.81 | — | 901,120 at E000 | ≈ 1,913 |"]
    for eid,(path,m,idx) in entries.items():
        model=read(path/"model.json")
        tokens=idx["chunks_tokens"]
        lines.append(f"| {eid} | {idx['chunks']} | {idx['new_vectors']} | {idx['truncated_chunks']} | "
                     f"{tokens['p50']:.1f} / {tokens['p95']:.1f} | {model['first_synthetic_encode_including_load_s']:.2f} | "
                     f"{idx['elapsed_s']:.2f} / {idx['embed_batches_total_s']:.2f} | {idx['vector_payload_bytes']:,} | "
                     f"{idx['hnsw_model_relation_bytes_shared_db']:,} | {m['memory_after_eval']['peak_working_set_bytes']/2**20:.0f} |")
    lines+=["","HNSW measurements are model-level relations in a shared database. The two E5 experiments use the same relation. "
            "They do not represent the storage of an individual experiment. Exact cosine latency was measured without ANN. "
            "The vector payload column measures only member vectors.","","## Primary paired analysis",""]
    for eid,(path,m,idx) in entries.items():
        pos=m["diagnostics"]["unique_docs_from_top50_chunks"]
        final=m["diagnostics"]["docs_from_top10_chunks"]
        lines.extend([f"### {eid}","",
                      f"Top-50 positives in {pos['queries_with_positive']}/73, macro positive coverage {pos['macro_positive_recall_at_budget']:.3f}; "
                      f"{m['e000_top50_miss_rescued']}/11 E000 candidate misses recovered. Final positive query gains/losses "
                      f"{m['final_positive_queries_added']}/{m['final_positive_queries_lost']}. Final mean unique depth "
                      f"{final['unique_depth']['mean']:.2f}; duplicate share {final['duplicate_share']:.2%}; unjudged "
                      f"{final['unjudged_share']:.2%}. Candidate mean unique depth {pos['unique_depth']['mean']:.2f}; duplicate "
                      f"share {pos['duplicate_share']:.2%}; unjudged {pos['unjudged_share']:.2%}.",""])
        for key,item in m["paired_e000"]["docs_from_top10_chunks"].items():
            low,high=item["paired_bootstrap_95"]
            lines.append(f"- {key}: {item['absolute']:+.6f} ({item['relative']:+.2%}); "
                         f"up/down/same {item['improved']}/{item['declined']}/{item['unchanged']}; "
                         f"paired 95% bootstrap [{low:+.5f}, {high:+.5f}].")
        for g,item in m["groups"].items():
            if g.startswith("topic:") or g.startswith("answer_kind:"):
                r=item["deltas_primary"]["doc_recall_at_5"]
                lines.append(f"- {g}, n={item['n']}, primary Recall delta {r:+.4f}.")
        rel=path.relative_to(OUT).as_posix()
        lines.extend(["",f"[Metrics and diagnostics]({rel}/metrics.json) · [Per-query ranks and errors]({rel}/rankings.jsonl) "
                      f"· [Index, resource and locator evidence]({rel}/index.json).",""])
    lines+=["Topic labels use overlapping query keywords and are exploratory. Positively judged documents and boundary-window "
            "containment do not establish chunk-level evidence adequacy. Unjudged is preserved as its own label.",
            "", "[Boundary geometry diagnostic](boundary_diagnostic.json) · [Official per-series registry](official_registry.csv)."]
    with (OUT/"WAVE2_OFFICIAL_COMPARISON.md").open("x",encoding="utf-8") as handle:
        handle.write("\n".join(lines)+"\n")
    print(f"Completed {len(entries)}/3 approved experiments; {len(comparisons)} official metric series.")


if __name__=="__main__":
    main()
