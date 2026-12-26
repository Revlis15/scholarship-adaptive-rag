"""Count duplicate exact chunk text in approved inputs, retaining only aggregate evidence."""

import json
from pathlib import Path
import sys

OUT=Path(__file__).resolve().parent
ROOT=OUT.parent
sys.path.insert(0,str(ROOT))
from e000_execution import controls, save
from sarag.adapters.parsers.gold_json import GoldEltInputStore, GoldJsonImporter
from sarag.pipeline.chunkers import Segment, make_chunker
from sarag.pipeline.config import PipelineConfig


if __name__=="__main__":
    catalog, manifest, _, base, approval, _=dict(controls())["extended"]
    run_config=ROOT/"wave1_completion/wave2_unsigned"
    variants={"E000":base, **{eid:PipelineConfig.load(run_config/eid/"pipeline.json") for eid in ("E011S","E011O")}}
    runtime=json.loads((ROOT/"e000-owner-approved-local-storage.json").read_bytes())["owner_local_runtime"]
    store=GoldEltInputStore(Path(runtime)/"extended/input",catalog,approval.binding.manifest_key)
    parser=GoldJsonImporter(catalog)
    body_by_eid={eid:{} for eid in variants}
    for document in manifest.documents:
        parsed=parser.import_segments(store.read(document.raw_key),document.document_id)
        segments=[Segment(r["text"],r["locator"],r["kind"],tuple(r["section_path"])) for r in parsed]
        for eid, config in variants.items():
            chunker=make_chunker(config.chunking)
            body_by_eid[eid].update({c.chunk_id:c.text_sha256 for c in chunker.chunk(
                document.document_id,approval.parsers[document.mime],segments)})
    baseline=ROOT/"official_e000/runs/90188da8-f189-447a-b474-7600e51858a9"
    results={}
    for eid, mapping in body_by_eid.items():
        if eid=="E000":
            path=baseline/"rankings.jsonl"
        else:
            latest=sorted((OUT/"runs").glob(f"*/{eid}/*/metrics.json"))[-1]
            path=latest.parent/"rankings.jsonl"
        rows=[json.loads(line) for line in path.read_bytes().splitlines()]
        assert len(rows)==73
        total_by_budget={}
        for budget in (10,50):
            data=[[mapping[c["chunk_id"]] for c in r[f"chunk_top{budget}"]] for r in rows]
            total_by_budget[budget]=sum(len(s)-len(set(s)) for s in data)
        results[eid]={"chunks":len(mapping),"duplicate_exact_text_global":len(mapping)-len(set(mapping.values())),
                      "duplicate_exact_text_pooled_by_budget":total_by_budget}
    save(OUT/"chunk_redundancy.json",results)
