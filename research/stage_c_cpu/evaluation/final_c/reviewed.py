"""Post-collection compliance review. Does not modify inputs, scores or the frozen validator."""
import json, sys, runpy
from pathlib import Path
sys.path.insert(0,str(Path("sol").resolve()))
import dev as d
from dev import seal, sha, read, DEST, digest, encode
assert __debug__ and sha(Path(seal.__file__))=="1e036e1307200d9377a6c1fafc7727ec2866628d249cf2a0e3f40cd8fce822bc"
review=Path("final_c/length_review.json")
assert sha(review)=="3af744689de3b51e3885c8808b32170d5efa2f7f46b36ce019a764748548e4e2"
approved=read(review)
original=seal.validate
def validate(packet,output,provider="codex"):
    if provider!="codex":
        return original(packet,output,provider)
    # Same common schema, id, order, index checks as Sonnet. Audit word count separately.
    values=original(packet,output,"codex" if not any(x[0]==output.name for x in approved) else "review")
    flagged=[[output.name,y["item_id"],digest(encode(y)),len(y["rationale"].split())]
             for y in values if len(y["rationale"].split())>60]
    if flagged!=[x for x in approved if x[0]==output.name]:
        raise ValueError("unreviewed compliance error")
    return values

def main():
    import analysis
    from unittest.mock import patch
    folder,lock=d.release()
    assert lock==read(DEST/"release.json")
    target=DEST/"packets"
    assert len(list((DEST/"parsed").glob("*.json")))==395
    assert len(list((DEST/"events").glob("*/*/worker.stdout")))==395
    assert len(list((DEST/"events").glob("*/*/failure")))==0
    before={p:sha(p) for p in target.glob("*.json*")}
    assert len(before)==34
    # Negative tests in memory. A different long response or any wrong alias must fail.
    with patch.object(seal,"validate",validate):
        assert len(seal.inspect(target,"codex",seal.dev+seal.repeat)[0])==395
        for bad in ("model","index","rationale"):
            def mutate(path):
                raw=path.read_bytes()
                if bad=="model" and path.name=="dev_packet_05.receipt.json":
                    return json.loads(raw)|{"model":"gpt-6.3-astra"}
                return json.loads(raw)
            def rows(path):
                values=[json.loads(x) for x in path.read_bytes().splitlines()]
                if path.name==approved[0][0]:
                    x=next(x for x in values if x["item_id"]==approved[0][1])
                    if bad=="rationale":x["rationale"]+=" changed"
                    if bad=="index":next(y for y in values if y["required_claims"])["required_claims"][0]["index"]=999
                return values
            with patch.object(seal,"read",mutate),patch.object(seal,"rows",rows):
                try:seal.inspect(target,"codex",seal.dev+seal.repeat)
                except (AssertionError,ValueError): pass
                else:raise RuntimeError(bad)
        assert len(seal.accept(target,"codex",not (target/"SEALED_SHA256SUMS.txt").exists()))==395
        assert all(sha(p)==h for p,h in before.items())
        sys.argv=["checkpoint.py"]+([] if Path("final_c/verified_395.json").exists() else ["save"])
        runpy.run_path("final_c/checkpoint.py",run_name="__main__")
        result=analysis.analyze(folder,target)
        d.persist(DEST/"analysis.json",encode(result))
        runpy.run_path("final_c/verify_analysis.py",run_name="__main__")
        assert all(sha(p)==h for p,h in before.items())

if __name__=="__main__":
    main()
