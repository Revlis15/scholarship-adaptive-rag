import csv
import hashlib
import json
import math
from collections import Counter
from pathlib import Path
from random import Random
from statistics import mean

P = Path(__file__).resolve().parents[2]
O = Path(__file__).resolve().parent
PP = P / "preprocessing"
F = P.parent.parent / "dataset_final_acceptance/frozen_evaluation/SL26-HISTORICAL-EVAL-FROZEN-V1"
TARGET = "V22G-005"

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def read(path):
    return json.loads(path.read_bytes())

def rows(path):
    return [json.loads(line) for line in path.read_bytes().splitlines() if line.strip()]

def tape(path, base):
    checked, issues, seen = 0, [], set()
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        h, name = line.split("  ", 1)
        f = (base / name).resolve()
        if not f.is_relative_to(base.resolve()) or name.casefold() in seen or not f.is_file() or digest(f) != h:
            issues.append(name)
        else:
            checked += 1
        seen.add(name.casefold())
    return {"verified": checked, "issues": issues, "tape_sha256": digest(path)}

integrity = {
    "phase1_results": tape(PP / "SHA256SUMS_PP_PHASE1_RESULTS.txt", PP),
    "phase1_freeze": tape(PP / "SHA256SUMS_PP_PHASE1_FREEZE.txt", PP),
    "stage_c_preparation": tape(P / "stage_c/SHA256SUMS_STAGE_C_PREP.txt", P),
    "stage_c_judge": tape(P / "stage_c/judge/SHA256SUMS_JUDGE_V2.txt", P / "stage_c"),
    "snapshot": tape(F / "SHA256SUMS.txt", F),
}
prior = read(PP / "evaluation/pp_phase1_evaluation.json")
replay = O / "recomputed_frozen_evaluation/pp_phase1_evaluation.json"
integrity["recomputed_sha256"] = digest(replay)
integrity["historical_sha256"] = digest(PP / "evaluation/pp_phase1_evaluation.json")
integrity["recomputed_identical"] = read(replay) == prior
integrity["evaluator_sha256"] = digest(PP / "scripts/evaluate_pp.py")
gold = {r["question_id"]: r for r in rows(F / "benchmark/extended/GOLDEN_CORE.jsonl") if r["frozen_split"] == "DEVELOPMENT"}
qrel = {q: {} for q in gold}
for row in rows(F / "benchmark/extended/QREL_DOCUMENT_LEVEL.jsonl"):
    if row["qid"] in gold:
        assert row["docid"] not in qrel[row["qid"]]
        qrel[row["qid"]][row["docid"]] = row["relevance"]
pos = {q: {d for d, g in v.items() if g > 0} for q, v in qrel.items()}
assert len(gold) == 73 and all(pos.values())
claim_rows = [x for x in rows(F / "benchmark/extended/QREL_CLAIM_LEVEL.jsonl") if x["question_id"] in gold and x["grade"] > 0]
doc_meta = {x["source_id"]: x for x in rows(F / "SourceManifest.jsonl")}
base = rows(P / "stage_c/inputs/e004m_chunks.jsonl")
chunks = {"P00": {r["chunk_id"]: r for r in base}}
ranking_paths = {"P00": P / "evidence/main/rankings.jsonl"}
for arm in ("P02", "P06"):
    ranking_paths[arm] = PP / f"evidence/runs/{arm}/rankings.jsonl"
    chunks[arm] = {r["chunk_id"]: r for r in rows(PP / f"representations/{arm}.chunks.jsonl")}
rank = {arm: {r["qid"]: r["chunk_top50"] for r in rows(path)} for arm, path in ranking_paths.items()}
assert all(set(v) == set(gold) for v in rank.values())
sub = read(PP / "inputs/DEV73_SUBGROUPS_V1.json")["subgroups"]
selected = sorted(q for q in gold if TARGET in pos[q])
programme = sub["programme_or_cycle_disambiguation"]
nd = prior["per_query_ndcg10_A"]
deltas = {q: nd[q]["P02"] - nd[q]["P00"] for q in gold}

def unique(values):
    return list(dict.fromkeys(values))

def metrics(q, arm, k):
    candidates = rank[arm][q][:k]
    ds = unique(r["document_id"] for r in candidates)
    return {"unique_documents": len(ds), "positive_document_recall": len(set(ds) & pos[q])/len(pos[q]),
            "same_doc_chunk_share": (k-len(ds))/k,
            "unjudged_chunk_share": sum(r["document_id"] not in qrel[q] for r in candidates)/k}

summary = {}
for label, qs in {"all": list(gold), "target": selected, "programme_cycle": programme,
                  "other_than_target": sorted(set(gold)-set(selected))}.items():
    summary[label] = {"n": len(qs), "arms": {}}
    for arm in rank:
        summary[label]["arms"][arm] = {str(k): {m: mean(metrics(q, arm, k)[m] for q in qs)
                                                  for m in metrics(qs[0], arm, k)} for k in (5, 10)}
        summary[label]["arms"][arm]["nDCG10_A"] = mean(nd[q][arm] for q in qs)

def trace(q, arm, focal=None):
    found = []
    for n, r in enumerate(rank[arm][q], 1):
        d = r["document_id"]
        if n <= 5 or d in pos[q] or d == focal:
            ch = chunks[arm][r["chunk_id"]]
            found.append({"chunk_rank": n, "document": d, "chunk_id": r["chunk_id"],
                          "ordinal": ch["ordinal"], "cosine": r.get("cosine", r.get("score")),
                          "qrel": qrel[q].get(d), "locator_count": len(ch["locators"])})
    docs = unique(x["document_id"] for x in rank[arm][q][:10])
    return {"first_positive_document_rank_series_a": next((i for i, d in enumerate(docs, 1) if d in pos[q]), None),
            "nDCG10_A": nd[q][arm], "top50_selected": found}

detail = {q: {"delta": deltas[q], "positives": sorted(pos[q]), "arms": {a: trace(q, a, TARGET if q in selected else None) for a in rank}}
          for q in sorted(set(selected) | set(programme))}
doc_counts = Counter(d for ds in pos.values() for d in ds)
def bootstrap(vals):
    rng = Random(1103)
    samples = sorted(mean(rng.choices(vals, k=len(vals))) for _ in range(10000))
    return [samples[250], samples[9750]]
leave_out = []
for document in sorted(doc_counts):
    remainder = [deltas[q] for q in sorted(gold) if document not in pos[q]]
    leave_out.append({"document_id": document, "queries_excluded": doc_counts[document],
                      "remaining": len(remainder), "mean_delta": mean(remainder), "ci95_exploratory": bootstrap(remainder)})
leave_out.sort(key=lambda x: x["mean_delta"])

prov = {r["chunk_id"]:r for r in rows(PP / "representations/P02.provenance.jsonl")}
target_chunks = []
for cid, ch in chunks["P02"].items():
    if ch["document_id"] != TARGET:
        continue
    link = prov[cid]
    par = chunks["P00"][link["parent_chunk_id"]]
    target_chunks.append({"ordinal": ch["ordinal"], "p00_id": par["chunk_id"], "p02_id": cid,
                          "base_text_chars": len(par["text"]), "P00_input_tokens": par["input_tokens"],
                          "P02_input_tokens": ch["input_tokens"], "prefix": link["metadata_prefix"],
                          "year_source":link["year_source"], "unchanged_body_suffix": ch["text"].endswith(par["text"]),
                          "same_locator_bytes": ch["locators"] == par["locators"], "locators": par["locators"]})
docs_dir = F / "research_corpus/documents"
profiles = {}
for d in {r["document_id"] for r in base}:
    src = read(docs_dir / f"{d}.json")
    profiles[d] = (src, [r for r in base if r["document_id"] == d])
src, ts = profiles[TARGET]
def shape(data):
    return (len(data[0]["blocks"]), len(data[1]), data[0]["blocks"][0]["kind"])
analogs = []
for d,(source, cc) in profiles.items():
    if d != TARGET and len(cc) >= 2 and shape((source,cc))[2] == shape(profiles[TARGET])[2]:
        analogs.append({"doc":d,"title":source["title"],"blocks":len(source["blocks"]),"chunks":len(cc),
                        "positive_queries":doc_counts[d],
                        "mean_delta":mean(deltas[q] for q in gold if d in pos[q]) if doc_counts[d] else None,
                        "distance":abs(len(cc)-len(ts))*5+abs(len(source["blocks"])-len(src["blocks"]))})
analogs.sort(key=lambda x:(x["distance"], x["doc"]))
stage_bundle = rows(P / "stage_c/bundle/c00_e004m_dense_top5.bundle.jsonl")
stage_manifest = read(P / "stage_c/bundle/c00_e004m_dense_top5.manifest.json")
assert set(x["qid"] for x in stage_bundle) == set(gold)
assert all(x["question"] == gold[x["qid"]]["question"] and len(x["passages"]) == 5 for x in stage_bundle)
assert all([b["chunk_id"] for b in x["passages"]] == [r["chunk_id"] for r in rank["P00"][x["qid"]][:5]] for x in stage_bundle)
assert stage_manifest["bundle_sha256"] == digest(P / "stage_c/bundle/c00_e004m_dense_top5.bundle.jsonl")
assert all(set(x) == {"context_config","context_sha256","k","passages","prompt_sha256","prompt_version","qid","question","user_message_sha256"} for x in stage_bundle)
assert all(x["context_sha256"] == stage_manifest["context_sha256_by_qid"][x["qid"]] for x in stage_bundle)
stage = {"queries":len(stage_bundle),"passages":sum(len(x["passages"]) for x in stage_bundle),
         "dev_gold_states":dict(Counter(x["ground_truth_acceptance"] for x in gold.values())),
         "answer_kinds":dict(Counter(x["answer_kind"] for x in gold.values())),
         "required_components":sum(len(x["components"]) for x in gold.values()),
         "positive_claim_relations":len(claim_rows),
         "primary_agent_matches_frozen":digest(Path("D:/VSC/Đồ án 2026/.claude/agents/sl-stage-c-judge.md")) == digest(P/"stage_c/judge/sl-stage-c-judge.agent.md"),
         "passage_keys":sorted({k for x in stage_bundle for b in x["passages"] for k in b})}
def xpath(v):
    if not isinstance(v,str):
        return None
    canonical = v.split(";",1)[0].strip()
    return canonical if canonical.startswith("/html/") else None

locator_sets = {arm: {cid: {xpath(loc.get("locator")) for loc in chunk["locators"]} - {None}
                      for cid,chunk in mapping.items()} for arm,mapping in chunks.items()}
known = {(ch["document_id"],x) for cid,ch in chunks["P00"].items() for x in locator_sets["P00"][cid]}
eligible = [r for r in claim_rows if (r["source_id"],xpath(r["frozen_locator"])) in known]
links = {}
for arm in rank:
    links[arm] = {}
    for k in (5,10):
        hits = sum(any(r["document_id"] == c["source_id"] and
                       xpath(c["frozen_locator"]) in locator_sets[arm][r["chunk_id"]]
                       for r in rank[arm][c["question_id"]][:k]) for c in eligible)
        links[arm][str(k)] = {"matched_claim_doc_locator_relations":hits,
                             "eligible_relations":len(eligible),
                             "rate":hits/len(eligible) if eligible else None}
for q in selected:
    expected = [c for c in eligible if c["question_id"]==q and c["source_id"]==TARGET]
    for arm in rank:
        for r in detail[q]["arms"][arm]["top50_selected"]:
            r["positive_claim_xpath_matches"] = sum(xpath(c["frozen_locator"]) in locator_sets[arm][r["chunk_id"]]
                                                     for c in expected if r["document"]==TARGET)
out = {"xpath_coverage_proxy":{"positive_claim_relations":len(claim_rows),"eligible":len(eligible),"results":links},"integrity":integrity,"stage_c_checks":stage,"diversity":summary,"queries":detail,
       "v22g005":{"source":{k:doc_meta[TARGET][k] for k in ("raw_sha256","generation","edition","published_at","programme_cycles")},
                  "block_types":dict(Counter(b["kind"] for b in src["blocks"])),"chunks":target_chunks,
                  "share_of_net_delta":sum(deltas[q] for q in selected)/sum(deltas.values()),
                  "structural_analogs":analogs[:8]},
       "programme_subgroup_classification":dict(Counter("up" if deltas[q]>1e-12 else "down" if deltas[q]<-1e-12 else "same" for q in programme)),
       "leave_one_document_out":leave_out,"frozen_sensitivity":prior["sensitivity"]["P02-P00"],
       "p06_minus_p02_exploratory":{"mean":mean(nd[q]["P06"]-nd[q]["P02"] for q in gold),
                                  "ci95":bootstrap([nd[q]["P06"]-nd[q]["P02"] for q in sorted(gold)])}}
(O/"robustness.json").write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
with (O/"query_diagnostics.csv").open("w",newline="",encoding="utf-8-sig") as file:
    writer=csv.writer(file)
    writer.writerow(["qid","arm","raw_chunk_k","unique_docs","positive_doc_recall","duplicate_share","unjudged_share","ndcg10_A","v22g005","programme_cycle"])
    for q in sorted(gold):
        for a in rank:
            for k in (5,10):
                writer.writerow([q,a,k,*metrics(q,a,k).values(),nd[q][a],q in selected,q in programme])
print(json.dumps({"integrity":integrity,"stage":stage,"summary":summary,"v22g005":out["v22g005"]["share_of_net_delta"],
                  "min_loo":leave_out[:2],"max_loo":leave_out[-1],"p06_vs_p02":out["p06_minus_p02_exploratory"]},ensure_ascii=True))


