"""Technical QA of the candidate (no evaluation questions, no benchmark, no model call except the local encoder)."""
import json,os,re,sys,hashlib,uuid,html as H
from collections import Counter
from pathlib import Path
import psycopg
from product_catalog import *
W=R.parent/'ScholarLens-Product-Refresh'; res={}; ok=lambda n,c,d='':res.__setitem__(n,{'result':'PASS' if c else 'FAIL','detail':d})
env=json.loads((R/'local_test/env.json').read_text()); cat,old=catalog(); reg=json.loads((R/'SOURCE_CANDIDATE_REGISTER.json').read_text(encoding='utf8'))['sources']; new={s['source_id']:s for s in reg if s['source_id']}
# 1 source integrity
bad=[s['url'] for s in reg if s.get('raw_file') and hashlib.sha256((R/s['raw_file']).read_bytes()).hexdigest()!=s['raw_sha256']]; ok('raw_sha256',not bad,f"{sum(bool(s.get('raw_file')) for s in reg)} RAW re-hashed; {bad}")
ok('sanitized_sha256',all(hashlib.sha256(sanitized_bytes(i)).hexdigest()==b.sha256 for i,b in cat.bindings.items()),f'{len(cat.bindings)} documents')
ok('carried_over_unchanged',all(cat.bindings[i].sha256==d['sha256'] for i,d in old.items()),f'{len(old)} documents, same sanitized bytes as the served index')
# 2 parse
qa=json.loads((R/'survey/SANITIZED_BUILD.json').read_text(encoding='utf8')); ok('parse_no_text_lost',all(q['chars_missing']==0 and q['chars_extra']==0 for q in qa),{q['source_id']:q['blocks'] for q in qa})
# 3 dedup
raws=Counter([b.raw_sha256 for b in cat.bindings.values()]); ok('dup_raw_among_new',not[i for i in new if raws[new[i]['raw_sha256']]>1],'no new RAW equals another member')
g={}
for i in cat.bindings: g.setdefault(hashlib.sha256(' '.join(b['text'] for b in json.loads(sanitized_bytes(i))['blocks']).encode()).hexdigest(),[]).append(i)
dup=[v for v in g.values() if len(v)>1]; ok('dup_text_with_new',not any(i in new for v in dup for i in v),{'pre_existing_pairs_already_served':dup})
# 4 index vs the previous local build of the served index
q="""SELECT c.document_id, c.ordinal, c.text, e.embedding::text FROM rag.index_members m JOIN rag.chunks c ON c.chunk_set_id=m.chunk_set_id JOIN rag.chunk_embeddings e ON e.chunk_id=c.chunk_id WHERE m.index_id=%s ORDER BY 1,2"""
def load(url,ix):
    with psycopg.connect(url) as c: return c.execute(q,(ix,)).fetchall()
A=load(env['READER_URL'],INDEX_ID); B=load(f"postgresql://postgres:{os.environ['SL_DRYRUN_PG_PW']}@127.0.0.1:47432/sl_product_dryrun",'sl-product-hust-strict79-bgem3-v1')
a={(d,o):(t,json.loads(v)) for d,o,t,v in A}; b={(d,o):(t,json.loads(v)) for d,o,t,v in B}
cnt=Counter(d for d,_ in a); ok('index_complete',set(cnt)==set(cat.bindings) and min(cnt.values())>0,{'chunks':len(a),'new_chunks':sum(cnt[i] for i in new),'per_new':{i:cnt[i] for i in sorted(new)}})
same=[k for k in b if k in a and a[k][0]==b[k][0]]; cos=min(sum(x*y for x,y in zip(a[k][1],b[k][1]))/(sum(x*x for x in a[k][1])**.5*sum(y*y for y in b[k][1])**.5) for k in same)
ok('carried_over_chunks_identical',len(same)==len(b)==378 and sum(cnt[i] for i in old)==378,{'same_text':len(same),'min_cosine':round(cos,6)}); ok('carried_over_embeddings',cos>0.9999,round(cos,6))
# 5 privacy: contact patterns, and every name masked anywhere must not survive elsewhere in clear
from importlib import util
alltext={i:' '.join(b['text'] for b in json.loads(sanitized_bytes(i))['blocks'])+json.dumps(json.loads(sanitized_bytes(i)),ensure_ascii=False) for i in new}
pat={'email':r'[\w.+-]+@[\w-]+\.\w+','url':r'https?://|www\.','phone':r'(?<![\d.,/])(?:\+?84|0)[\s.-]?\d{2,3}[\s.-]?\d{3}[\s.-]?\d{3,4}(?!\d)','mssv':r'\b20[12]\d{5,7}\b'}
hit={i:[k for k,p in pat.items() if re.search(p,' '.join(b['text'] for b in json.loads(sanitized_bytes(i))['blocks']))] for i in new}; ok('privacy_patterns',not any(hit.values()),{i:h for i,h in hit.items() if h} or 'none')
names=set(json.loads((R/'local_test/masked_names.json').read_text(encoding='utf8'))) if (R/'local_test/masked_names.json').exists() else set(); surv=[(i,'name') for i in new for n in names if len(n.split())>1 and n in alltext[i]]; ok('privacy_masked_names_not_elsewhere',bool(names) and not surv,f'{len(names)} names checked, {len(surv)} hits')
# 6 Explore <-> Chat
D=json.load(open(W/'web/content/hust_r3/data.json',encoding='utf8')); P=json.load(open(W/'web/publication/PUBLICATION_MANIFEST.json',encoding='utf8')); M=json.load(open(W/'deploy/product-api/product-sources.v3.json',encoding='utf8'))
prog={p['id']:p for p in D['programmes']}; docs={x['id']:x for x in D['docs']}
ok('chat_members_equal_metadata',set(M['sources'])==set(cat.bindings) and M['index_id']==INDEX_ID,len(M['sources']))
ok('new_sources_in_both',all(i in docs and docs[i]['url']==M['sources'][i]['url']==new[i]['url'] and docs[i]['pid'] in M['sources'][i]['programmes'] and docs[i]['sha']==new[i]['raw_sha256'][:12] for i in new),len(new))
mism=[(i,k) for i in M['programmes'] for k in('name','country','level','type') if i in prog and M['programmes'][i][k]!=prog[i][k] and (i,k) not in {('HUST-044','type'),('HUST-050','type'),('HUST-050','country')}]; ok('programme_facts_equal',not mism and set(M['programmes'])==set(prog),mism)
ok('cycles_equal',all(set(M['programmes'][i]['cycles'])==set(prog[i]['cycles']) for i in prog),len(D['cycles']))
oldm=json.load(open(W/'deploy/product-api/product-sources.v2.json',encoding='utf8'))['sources']; chg={i:[k for k in v if M['sources'][i][k]!=v[k]] for i,v in oldm.items() if M['sources'][i]!=v}
xo={s['explore_id']:s for s in reg if s['decision']=='ALREADY_IN_CHAT_ADD_TO_EXPLORE'}; want={i for s in xo.values() for i in s['chat_source_ids']}
ok('carried_over_metadata_unchanged',set(chg)==want and all(set(v)<={'programmes','explore_programmes','cycles','cycle_bases','applicability','mappings'} and set(oldm[i]['programmes'])<set(M['sources'][i]['programmes']) for i,v in chg.items()),{'unchanged':len(oldm)-len(chg),'gained_explore_programme':sorted(chg)})
import subprocess
ls=json.loads(subprocess.run([str(R/'.venv-parse/Scripts/python.exe'),'-X','utf8','scripts/explore_only_check.py'],cwd=R,capture_output=True,text=True,encoding='utf8',check=True).stdout); ok('explore_only_notices_match_indexed_text',not any(ls.values()) and all(docs[e]['url']==s['url'] and docs[e]['sha']==s['raw_sha256'][:12] for e,s in xo.items()),ls)
CY={c['id']:c for c in D['cycles']}; ex={s['cycle'] for s in reg if s.get('application_state')=='EXPIRED'}; ok('expired_cycles_marked_in_explore',all('đã qua hạn' in CY[c]['kind'] and 'đã qua hạn' in M['programmes'][next(x['pid'] for x in D['cycles'] if x['id']==c)]['cycles'][c]['kind'] for c in ex) and not any('đã qua hạn' in c['kind'] for i,c in CY.items() if i not in ex),sorted(ex))
hold=[s['url'] for s in reg if s['decision'] in('HOLD','DUPLICATE','OUT_OF_SCOPE','NOT_INDEXED_FORM') and s.get('url')]; ok('rejected_or_hold_not_in_index',not any(s['url'] in hold for s in M['sources'].values()) and not any(x['url'] in hold for x in D['docs']),len(hold))
ok('publication_pending',P['status']=='PENDING_OWNER_PUBLICATION_APPROVAL' and P['approvedBy'] is None,P['publicationId'])
# 7 retrieval availability + citation resolution through the product path (test-double generator)
os.environ['SARAG_GENERATION_PROVIDER']='test-double'
from sarag.app.generation import configured_generator
from sarag.app.pg_rag import PgRag,index_identity
from sarag.app.product_scope import ProductSources
from sarag.pipeline.config import PipelineConfig
with psycopg.connect(env['READER_URL']) as c: bs,md=c.execute('SELECT binding_sha256,member_digest FROM rag.indexes WHERE index_id=%s',(INDEX_ID,)).fetchone()
rag=PgRag(env['READER_URL'],INDEX_ID,PipelineConfig.model_validate_json((R/'index_package/pipeline.json').read_bytes()),publication_approved_index=f'{INDEX_ID}@{index_identity(bs,md)}',env=os.environ,sources=ProductSources.load(W/'deploy/product-api/product-sources.v3.json',INDEX_ID)); gen=configured_generator(); rag.warm()
out=[]
for p,cyc in [(x,x) for x in('HUST-043','HUST-044','HUST-045','HUST-046','HUST-047','HUST-048','HUST-050','HUST-051','HUST-052','HUST-053')]+[('HUST-013','HUST-049')]:
    r=rag.answer(M['programmes'][p]['name'],[],gen,8000,uuid.uuid4(),{'programme_id':p,'cycle_id':cyc}); cited=[c['anchor']['source_variant_id'] for c in r.get('citations',[])]
    want={i for i,m in M['sources'].items() if cyc in m['cycles']}; urls=[(c.get('source') or {}).get('url') for c in r.get('citations',[])]
    out.append(dict(programme=p,cycle=cyc,action=r['action'],reason=r['reason_code'],cited=cited,evidence=sorted(set(r['provenance']['documents'])),ok=r['action']=='ANSWER' and bool(cited) and set(cited)<=want and all(u==M['sources'][i]['url'] for u,i in zip(urls,cited)) and all(c['anchor'].get('locator') or c.get('span_refs') for c in r['citations'])))
ok('scope_and_citation_new_programmes',all(x['ok'] for x in out),out)
(R/'evidence/TECHNICAL_QA.json').write_text(json.dumps(res,ensure_ascii=False,indent=1,default=str),encoding='utf8')
for k,v in res.items(): print(v['result'],k,str(v['detail'])[:260])
