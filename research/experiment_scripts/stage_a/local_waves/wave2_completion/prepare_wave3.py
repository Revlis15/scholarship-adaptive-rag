"""Prepare exact unsigned controlled-combination payloads. No signing or retrieval."""

from datetime import UTC, datetime
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
sys.path[:0]=[str(ROOT),str(ROOT/"wave1")]
from sarag.contracts.ids import canonical_json, sha256_hex
from sarag.jobs.admission import AllowlistPayload
from sarag.pipeline.config import PipelineConfig
from summarize import paths
from wave1 import baseline

MANIFEST="f777e6a8774d77961f8197260c6af6800510ef2718477f96746908d214ca6556"


def read(path):
    return json.loads(path.read_bytes())


def write(path,data):
    with path.open("xb") as out:
        out.write(canonical_json(data))


def main():
    import argparse
    ap=argparse.ArgumentParser()
    ap.add_argument("anchor",choices=("E004M","E004Q"))
    ap.add_argument("--rationale",required=True)
    args=ap.parse_args()
    baseline()
    loc=paths()
    assert args.anchor in loc
    model_path=(ROOT/"wave1_completion/wave2_unsigned/E004M" if args.anchor=="E004M"
                else ROOT/"wave2_execution/next_unsigned/E004Q")
    parent=PipelineConfig.load(model_path/"pipeline.json")
    pin=AllowlistPayload.model_validate_json((model_path/"allowlist-v2.unsigned.json").read_bytes())
    assert read(loc[args.anchor]/"index.json")["model_key"]==parent.embedding.model_key
    assert read(loc[args.anchor]/"metrics.json")["queries"]==73
    assert parent.retrieval.mode=="dense" and parent.chunking.size_chars==1200 and parent.chunking.overlap_chars==0
    manifest=(model_path/"manifest.json").read_bytes()
    assert sha256_hex(manifest)==MANIFEST
    rrf=PipelineConfig.load(ROOT/"wave1/E002R/pipeline.json").retrieval
    assert rrf.mode=="hybrid_rrf" and rrf.dense_k==rrf.bm25_k==50 and rrf.top_k==10 and rrf.rrf_k==60
    plans=[
        ("E021O","Overlap",{"chunking":parent.chunking.model_copy(update={"overlap_chars":150})},pin.parsers,
         "E011O","A stronger encoder may still benefit from context retained across chunk boundaries.",
         "Expect 469 chunks from the verified E011O geometry. Re-embed new chunk identities unless exact cache keys are already present."),
        ("E021H","Hybrid RRF",{"retrieval":rrf},pin.parsers,"E002R",
         "Lexical exact-term matches may still recover positives missed by the stronger dense encoder.",
         "Expect 438 chunks. Reuse the exact parent chunks and model vectors after verifying content and cache identity."),
    ]
    optional="E001 structural combination deferred pending gain and coverage evidence."
    if "E001" in loc:
        structural_metrics=read(loc["E001"]/"metrics.json")["paired_e000"]["docs_from_top10_chunks"]
        if (structural_metrics["doc_recall_at_5"]["absolute"]>0
                and structural_metrics["doc_ndcg_linear_at_10"]["absolute"]>0):
            st=ROOT/"wave2_execution/next_unsigned/E001"
            struct=AllowlistPayload.model_validate_json((st/"allowlist-v2.unsigned.json").read_bytes())
            plans.append(("E021T","Structural parser + section-aware",
                          {"chunking":PipelineConfig.load(st/"pipeline.json").chunking},struct.parsers,
                          "E001","Proven heading boundaries may improve evidence retention even with a stronger encoder.",
                          "Expect 673 chunks from the verified E001 structure. Use the exact E001 candidate commit and the anchor model key."))
            optional="E001 qualified for a separate third, conditional structure experiment."
    folder=HERE/"wave3_unsigned"
    folder.mkdir()
    output=[]
    when=datetime(2026,12,22,14,tzinfo=UTC)
    assert datetime.now(UTC)<when
    for eid,desc,change,parsers,comparator,hypothesis,resources in plans:
        idx=f"sl26-wave3-{eid.lower()}-{args.anchor.lower()}-ext-v1"
        c=parent.model_copy(update={**change,"pipeline_id":f"wave3-{eid.lower()}-{args.anchor.lower()}-extended"})
        assert c.embedding==parent.embedding
        binding=pin.binding.model_copy(update={"index_id":idx,"pipeline_config_hash":c.config_hash})
        control=pin.model_copy(update={"approval_epoch":7,"binding":binding,
            "allowlist_id":idx+"-local","parsers":parsers,"expires_at":when})
        raw=canonical_json(control.model_dump(mode="json",by_alias=True))
        assert AllowlistPayload.model_validate_json(raw)==control
        assert control.entries==pin.entries and len(control.entries)==105 and control.remote_embedding is None
        sub=folder/eid
        sub.mkdir()
        with (sub/"manifest.json").open("xb") as f:
            f.write(manifest)
        with (sub/"allowlist-v2.unsigned.json").open("xb") as f:
            f.write(raw)
        write(sub/"pipeline.json",c.model_dump(mode="json"))
        spec={"experiment":eid,"treatment":desc,"hypothesis":hypothesis,"parent":args.anchor,
              "comparator_secondary":comparator,"comparator_reference":"E000","run_id_parent":loc[args.anchor].name,
              "controlled_variables":["same frozen Extended corpus and 73 Dev query IDs","SL26_DOC_E000_V1",
                                      "local CPU and same anchor model","50 candidate chunks and final ten chunks"],
              "resources":resources,"pipeline_hash":c.config_hash,"model_key":c.embedding.model_key,
              "parser_keys":parsers,"index_id":idx,"payload_sha256":sha256_hex(raw),"manifest_sha256":MANIFEST,
              "issued_at":control.issued_at.isoformat(),"expires_at":when.isoformat(),"epoch":7,
              "status":"UNSIGNED_PENDING_OWNER","preflight":"CANONICAL_BINDING_AND_PARENT_EVIDENCE_PASS",
              "required_live_gates":["Owner signature for this digest","independent approval","expiry and revocation",
                                     "local CPU memory headroom","artifact/model cache integrity","sealed restricted reader"],
              "source_commit":("1ec2a8935fd578307b57d3693bf8e09fc1b7c767" if eid=="E021T"
                               else "45816586d0f2899735f9fd7123539e7abd759eee")}
        write(sub/"package.json",spec)
        output.append(spec)
    write(folder/"PACKAGE_REGISTER.json",output)
    lines=["# ScholarLens · Consolidated Wave 3 approval packet","",
           f"Experimental anchor **{args.anchor}** on the frozen Extended Development projection. {args.rationale}",
           "The anchor is a controlled comparison choice. Keep lightweight E5-small and existing high-quality candidates "
           "for later authorized Validation.",
           "",f"Common manifest SHA-256 is `{MANIFEST}`. Proposed epoch **7** is scoped to each control. "
           f"Validity is {pin.issued_at.isoformat()} through {when.isoformat()}.",
           "", "| Priority | Experiment | Treatment | Parent | Secondary comparator | Exact index ID | Unsigned SHA-256 |",
           "|---|---|---|---|---|---|---|"]
    for i,v in enumerate(output,1):
        lines.append(f"| {i} | {v['experiment']} | {v['treatment']} | {v['parent']} | {v['comparator_secondary']} "
                     f"| `{v['index_id']}` | `{v['payload_sha256']}` |")
    for v in output:
        lines.extend(["", f"### {v['experiment']}", "",
                      f"{v['hypothesis']} {v['resources']} "
                      "Before any future run verify the signed binding, CPU headroom and the existing seal. "
                      "Recompute paired A/B deltas and latency against the single-variable parent. "
                      f"[Exact package](wave3_unsigned/{v['experiment']}/package.json)."])
    lines.extend(["","E021H retains 50 dense, 50 lexical, RRF constant 60, then caps to 50 fused before final ten. "
                  "Keep each original leg and the fused rank. Treat compute over the union as a separate measured cost.",
                  "",optional, "Embedding-dependent chunk size is deferred. The current overlap and structural "
                  "contrasts provide a smaller, more interpretable set. The unsigned controls do not authorize a run."])
    (HERE/"WAVE3_DECISION_PACKET.md").write_text("\n".join(lines)+"\n",encoding="utf-8")


if __name__=="__main__":
    main()
