"""Offline blinded Dev package and planning token proxy, no judge API."""
import hashlib,json,random,shutil,sys
from pathlib import Path
from tokenizers import Tokenizer
from v3 import g

out = Path('full/evaluation')
blind = out/'packets'
private = out/'TREATMENT_MAPPING_SEALED.jsonl'
def lines(f):
    return f.read_text('utf8').splitlines()
def read(f):
    return json.loads(f.read_bytes())

meta = read(blind/'PACKETS_MANIFEST.json')
assert g.sha_file(private)==meta['mapping_sha256']
dev=[]
for name,v in meta['packets'].items():
    assert g.sha_file(blind/name)==v['sha256']
    dev.extend(lines(blind/name))
ids = {json.loads(x)['item_id'] for x in dev}
assert len(ids)==len(dev)==365
sample = read(Path('../execution/judge/REPEATABILITY_SAMPLE_V1.json'))['pairs']
pairs = {(x['config'],x['qid']) for x in sample}
repeat_ids = {r['item_id'] for r in map(json.loads,lines(private)) if (r['config'],r['qid']) in pairs}
rep = [line for line in dev if json.loads(line)['item_id'] in repeat_ids]
assert len(rep)==30
for i in range(0,30,25):
    (blind/f'repeat_packet_{i//25+1:02}.jsonl').write_bytes(('\n'.join(rep[i:i+25])+'\n').encode())
support = ['JUDGE_PROMPT_V2_1.md','JUDGE_OUTPUT_SCHEMA_V2.json']
for name in support:
    shutil.copyfile(Path('../judge')/name,blind/name)
files = [*sorted(blind.glob('*.jsonl')),*[blind/x for x in support]]
(blind/'PACKAGE_SHA256SUMS.txt').write_bytes(''.join(g.sha_file(f)+'  '+f.name+'\n' for f in files).encode())
# Pinned local proxy supplied on stdin, never transmits packets.
data=sys.stdin.buffer.read()
assert g.sha_bytes(data)==read(Path('configs/G010A.json'))['tokenizer_sha256']['tokenizer.json']
tok=Tokenizer.from_str(data.decode())
count=lambda s:len(tok.encode(s,add_special_tokens=False).ids)
overhead=sum(count((blind/x).read_text('utf8')) for x in support)
cal = Path('../execution/judge')
fixtures = [s for p in (cal/'packets_calibration').glob('cal_*.jsonl') for s in lines(p)]
judgments = [s for p in (cal/'claude_v21').glob('cal_*.judgments.jsonl') for s in lines(p)]
assert len(judgments)==len(fixtures)==140
mean=sum(map(count,judgments))/len(judgments)
for name,items,calls in [('Claude',dev+rep,17),('Codex',dev+rep,395),('Codex calibration',fixtures,140)]:
    print(name,len(items),calls,sum(map(count,items))+calls*overhead,round(mean*len(items)))
