import hashlib
import json
import subprocess
import sys
from pathlib import Path

from lxml import html

p=Path.cwd()
f=p.parent.parent/'dataset_final_acceptance/frozen_evaluation/SL26-HISTORICAL-EVAL-FROZEN-V1'
doc=json.loads((f/'research_corpus/documents/V22G-005.json').read_bytes())
row=next(x for x in map(json.loads,(f/'ELT_SANITIZED_HANDOFF_MAPPING.jsonl').read_bytes().splitlines()) if x['document_id']=='V22G-005')
url=f"{row['historical_origin']}#{row['historical_generation']}"
args=[sys.argv[1],'storage','cat',url,'--project=scholarlens-dev','--quiet']
received=subprocess.run(args,capture_output=True)
if received.returncode:
    print(received.stderr.decode(errors='replace')[:1000],file=sys.stderr)
    sys.exit(received.returncode)
raw=received.stdout
assert hashlib.sha256(raw).hexdigest()==doc['raw_sha256'], 'pinned raw digest mismatch'
tree=html.fromstring(raw,parser=html.HTMLParser(encoding='utf-8'))
def norm(s): return ' '.join(s.split())
comparisons=[]
for i,b in enumerate(doc['blocks']):
    locator=b['locator']
    nodes=tree.xpath(locator) if isinstance(locator,str) and locator.startswith('/') else []
    matches=any(norm(x if isinstance(x,str) else x.text_content())==norm(b['text']) for x in nodes)
    comparisons.append({'ordinal':i,'locator':locator,'nodes':len(nodes),'exact_normalized_text':matches})
result={'sha256':doc['raw_sha256'],'generation':row['historical_generation'],'bytes':len(raw),'title_match':any(norm(x).casefold()==norm(doc['title']).casefold() for x in tree.xpath('//title/text()|//h1//text()')),
        'match_count':sum(x['exact_normalized_text'] for x in comparisons),'resolved_count':sum(bool(x['nodes']) for x in comparisons),'blocks':comparisons}
(p/'preprocessing/closeout_20261216/raw_v22g005_verification.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({k:v for k,v in result.items() if k!='blocks'}))
