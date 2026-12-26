"""Read-only boundary geometry diagnostic. Does not assign relevance to chunks."""

from pathlib import Path
import json
import sys

OUT=Path(__file__).resolve().parent
ROOT=OUT.parent
sys.path.insert(0,str(ROOT))
from e000_execution import controls, save
from sarag.adapters.parsers.gold_json import GoldEltInputStore, GoldJsonImporter
from sarag.pipeline.config import PipelineConfig


def offsets(length,size,overlap):
    for start in range(0,length,size-overlap):
        end=min(length,start+size)
        yield start,end
        if end==length:
            break


if __name__=="__main__":
    catalog, manifest, _, base, approved, _=dict(controls())["extended"]
    runtime=json.loads((ROOT/"e000-owner-approved-local-storage.json").read_bytes())["owner_local_runtime"]
    raw=GoldEltInputStore(Path(runtime)/"extended/input",catalog,approved.binding.manifest_key)
    parser=GoldJsonImporter(catalog)
    path=ROOT/"wave1_completion/wave2_unsigned"
    variants={"E000":base, **{k:PipelineConfig.load(path/k/"pipeline.json") for k in ("E011S","E011O")}}
    widths=(25,50,75)
    results={k:{"windows":0,"repeated_input_characters":0,
                "e000_boundary_neighborhoods_contained":dict.fromkeys(widths,0)} for k in variants}
    boundaries=0
    for doc in manifest.documents:
        data=raw.read(doc.raw_key)
        parts=[row["text"].strip() for row in parser.import_segments(data,doc.document_id) if row["text"].strip()]
        length=len("\n".join(parts))
        points=range(1200,length,1200)
        boundaries+=len(points)
        for name, conf in variants.items():
            windows=list(offsets(length,conf.chunking.size_chars,conf.chunking.overlap_chars))
            results[name]["windows"]+=len(windows)
            results[name]["repeated_input_characters"]+=sum(end-start for start,end in windows)-length
            for width in widths:
                results[name]["e000_boundary_neighborhoods_contained"][width]+=sum(
                    any(s<=max(0,p-width) and min(length,p+width)<=e for s,e in windows) for p in points)
    assert results["E000"]["windows"]==438 and results["E000"]["e000_boundary_neighborhoods_contained"][25]==0
    save(OUT/"boundary_diagnostic.json",{"scope":"Window geometry, before .strip() and tokenization; not relevance",
        "baseline_internal_boundaries":boundaries,"variants":results})
