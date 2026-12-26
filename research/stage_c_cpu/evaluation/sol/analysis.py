"""Offline analysis functions. No judge dispatch and no ranking."""
from collections import Counter
from statistics import mean,correlation
from pathlib import Path
from random import Random
from audit import H,dev,repeat,mapping,rows,read,integrity,inspect_packets
from seal import accept
import stagec_gas as gas
import stagec_judge_schema as schema

ARMS=["G010"+letter for letter in "ABCDE"]


def agreement(pairs):
    if not pairs:
        return dict(n=0,agreement=None,kappa=None)
    a,b=zip(*pairs)
    n=len(pairs)
    observed=sum(x==y for x,y in pairs)/n
    cnt=Counter(b)
    expected=sum(cnt[x] for x in a)/(n*n)
    return dict(n=n,agreement=observed,kappa=(observed-expected)/(1-expected) if expected!=1 else None)


def spearman(pairs):
    pts=[(a,b) for a,b in pairs if a is not None and b is not None]
    def ranks(v):
        ordered=sorted(v)
        return [ordered.index(x)+(ordered.count(x)-1)/2 for x in v]
    r=None
    if pts:
        x,y=zip(*pts)
        if min(len(set(x)),len(set(y)))>1:
            r=correlation(ranks(x),ranks(y))
    return dict(n=len(pts),dropped=len(pairs)-len(pts),rho=r)


def paired(a,b):
    if not any(x is not None and y is not None for x,y in zip(a,b,strict=True)):
        return dict(n_pairs=0,dropped_pairs=len(a),absolute=None,paired_bootstrap_95=None)
    return gas.paired(a,b)


def dimensions(pairs):
    usable=[(a,b) for a,b in pairs if a is not None and b is not None]
    statuses=[]
    support=[]
    for a,b in usable:
        by_index=lambda j:{c["index"]:c["status"] for c in j["required_claims"]}
        x,y=by_index(a),by_index(b)
        assert x.keys()==y.keys()
        statuses.extend((x[i],y[i]) for i in x)
        fraction=lambda j:mean(c["support"]=="supported" for c in j["answer_claims"]) if j["answer_claims"] else None
        support.append((fraction(a),fraction(b)))
    return {k:agreement([(a[k],b[k]) for a,b in usable]) for k in
            ("abstention","context_sufficiency","conflict_handling","vietnamese_usability")} | dict(
            required=agreement(statuses),binary=agreement([(x=="correct",y=="correct") for x,y in statuses]),
            supported_fraction=spearman(support),dropped_items=len(pairs)-len(usable))


def score(x,j000,judgment):
    assert (x["gold_expected_behaviour"]=="ABSTAIN")==(j000["gold_answer_kind"]==gas.ABSTAIN_KIND)
    return gas.score_item(j000["gold_answer_kind"],len(x["gold_required_claims"]),j000["generation_failure"],
                          judgment,schema.check)


def intervals(values):
    """Question-level resampling with the same percentile convention as gas.paired."""
    result={}
    for key in ("gas","correctness","correct_strict","completeness","faithfulness",
                "unsupported_claims","contradicted_claims","citation_support_precision","vietnamese_usability"):
        v=[row.get(key) for row in values]
        result[key]=paired(v,[0]*len(v))
    for name,conditioning,target in (("precision","judge_abstained","abstain_item"),
                                     ("recall","abstain_item","judge_abstained")):
        rng=Random(1103)
        ok=[row for row in values if row["failure"] is None]
        boot=[]
        for _ in range(10000):
            selected=[r[target] for r in rng.choices(ok,k=len(ok)) if r[conditioning]]
            if selected:
                boot.append(mean(selected))
        boot.sort()
        result["abstention_"+name]=dict(defined=len(boot),undefined=10000-len(boot),
            ci95=[boot[249],boot[9749]] if len(boot)==10000 else None)
    return result


def compare(series):
    return {f"{a}-{b}":paired(series[a],series[b]) for a,b in gas.DECLARED_CONTRASTS}


def bias(delta):
    # Each matched question contributes one interaction. Require all four Qwen deltas.
    common=[mean(row) if None not in row else None for row in zip(*(delta[a] for a in ARMS[:4]),strict=True)]
    return paired(delta["G010E"],common)


def analyze(claude_dir,codex_dir):
    """Call only after owner verification of eligibility and both independent seals."""
    integrity()
    inspect_packets()
    judges={name:accept(Path(folder),name) for name,folder in (("claude",claude_dir),("codex",codex_dir))}
    ids={(x["config"],x["qid"]):x["item_id"] for x in rows(mapping)}
    items={x["item_id"]:x for p in dev for x in rows(p)}
    repeats=[x["item_id"] for p in repeat for x in rows(p)]
    questions=sorted(q for a,q in ids if a==ARMS[1])
    assert len(questions)==73
    j0={ids[a,r["qid"]]:r for a in ARMS for r in rows(H/f"full/j000/{a}.j000.jsonl")}
    result={"generation_repeat":{a:d["same_tokens"] for a,d in read(H/"STAGE_C_GENERATION_SUMMARY.json").items()}}
    scores={}
    for name,j in judges.items():
        series={}
        summary={}
        for a in ARMS:
            keys=[ids[a,q] for q in questions]
            values=[score(items[i],j0[i],j["main",i]) for i in keys]
            scores.update({(name,i):v["gas"] for i,v in zip(keys,values)})
            series[a]=[v["gas"] for v in values]
            summary[a]=dict(metrics=gas.aggregate(values),intervals=intervals(values),length=spearman([(j0[i]["answer_chars"],scores[name,i]) for i in keys]),
                            j000=read(H/f"full/j000/{a}.j000_summary.json"))
        diffs=[]
        for i in repeats:
            x=scores[name,i]
            y=score(items[i],j0[i],j["repeat",i])["gas"]
            if x is not None and y is not None:
                diffs.append(abs(x-y))
        result[name]=dict(arms=summary,contrasts=compare(series),
                          repeat_dimensions=dimensions([(j["main",i],j["repeat",i]) for i in repeats]),
                          repeat_abs_gas=diffs,dropped_repeats=len(repeats)-len(diffs))
    differences={}
    delta={}
    for a in ARMS:
        keys=[ids[a,q] for q in questions]
        x,y=([scores[k,i] for i in keys] for k in ("claude","codex"))
        differences[a]=paired(x,y)
        delta[a]=[v-u if None not in (u,v) else None for u,v in zip(x,y)]
    result["agreement_by_arm"]={a:dimensions([(judges["claude"]["main",ids[a,q]],
        judges["codex"]["main",ids[a,q]]) for q in questions]) for a in ARMS}
    result["claude_minus_codex"]=differences
    result["exploratory_interaction"]=bias(delta)
    result["agreement"]=dimensions([(judges["claude"]["main",i],judges["codex"]["main",i]) for i in items])
    gaps=[(abs(scores["claude",i]-scores["codex",i]),i) for i in items
          if None not in (scores["claude",i],scores["codex",i])]
    result["disagreement_review_ids"]=[i for _,i in sorted(gaps,key=lambda row:-row[0])[:15]]
    return result
