"""Consolidates frozen Stage A-G results into data/*.csv. Reads frozen files only; runs no experiment and no judge.
Numbers copied from a report table are checked: every one must occur in the cited frozen file, or the build stops."""
import csv,json,hashlib,os,re
from pathlib import Path
O=Path(__file__).resolve().parents[1]; X=Path(os.environ.get('SL_HANDOFF') or O.parent/'SCHOLARLENS_CODEX_HANDOFF_20261123/local_execution_20261123')
R=X/'phase11_research_initialization/research_profile_20261215'; A=R.parent/'gcp_stage_a_20261209'; F=X/'dataset_final_acceptance/frozen_evaluation/SL26-HISTORICAL-EVAL-FROZEN-V1'
rows=[]; cache={}; n_checked=0
def src(p):
    if p not in cache: b=p.read_bytes(); cache[p]=(b.decode('utf8','replace').replace('−','-').replace('+',''),hashlib.sha256(b).hexdigest())
    return cache[p]
rel=lambda p:p.relative_to(X/'phase11_research_initialization').as_posix() if 'phase11' in str(p) else p.relative_to(X).as_posix()
def chk(p,*v):
    global n_checked
    t=src(p)[0]
    for x in v:
        if x is None: continue
        s=str(x).replace('.',',')
        if not re.search(r'(?<![\d,])'+re.escape(s)+r'(?!\d)',t): raise SystemExit(f'{s} not in {p}')
        n_checked+=1
def add(stage,exp,label,split,n,metric,judge,kind,v,lo,hi,ref,cls,p,extra='',check=True):
    if check: chk(p,v,lo,hi)
    rows.append(dict(stage=stage,experiment=exp,label=label,split=split,n=n,metric=metric,judge=judge,kind=kind,value=v,ci95_low=lo,ci95_high=hi,reference=ref,evidence_class=cls,note=extra,source=rel(p),source_sha256=src(p)[1]))
f=lambda s:s.replace(',','.').replace('−','-').replace('+','').strip()
# ---- Stage A
p=A/'85_STAGE_A_CONSOLIDATED_AND_HANDOFF.md'
LA={'E000':'E5-small dense (baseline)','E011S':'E5, 900-char chunks','E011O':'E5 + overlap 150','E001':'E5 + structural chunking','E001L':'BM25','E002R':'E5 + BM25 hybrid RRF','E003D':'E5 + dedup (offline replay)','E004M':'BGE-M3 dense (C00)','E004Q':'Qwen3 embedding dense','E021H':'BGE-M3 + BM25 RRF','E021O':'BGE-M3 + overlap 150','E021T':'BGE-M3 + structural'}
for l in p.read_text('utf8').splitlines():
    m=re.match(r'\| \**(E0\w+)\** \|',l)
    if m and l.count('|')>9:
        c=[x.strip().replace('*','') for x in l.strip('| \n').split('|')]; e=m[1]
        for k,v in zip(('Recall@5','MRR@10','nDCG@10'),c[2].split('/')): add('A',e,LA[e],'DEV',73,k,'','level',f(v),None,None,'','replication limitation' if e=='E004Q' else 'exploratory',p)
        d=re.match(r'([+−-]?[\d,]+) \[([^;]+); ([^\]]+)\]',c[8])
        if d: add('A',e,LA[e],'DEV',73,'nDCG@10','','difference',f(d[1]),f(d[2]),f(d[3]),'E004M','replication limitation' if e=='E004Q' else 'exploratory',p)
# ---- Stage B
p=R/'02_STAGE_B_SYNTHESIS.md'
B=[('C00','Dense (control)',.7763,.7991,.7962),('R50','Dense + rerank 50',.8123,.8813,.8139),('C01/R30','Dense + rerank 30',.8092,.8744,.8128),('W90','RRF 0.9/0.1',.7724,.8402,.7741),('E021H','RRF 0.5/0.5',.6852,.7306,.6619),('BM25','BM25',.5742,.6256,.5696),('TOK512','Token chunks 512/64',.7757,.8333,.8000),('C11','TOK512 + rerank 30',.8301,.8607,.8513)]
for e,l,a,b,c in B:
    for k,v in zip(('nDCG@10','Recall@5','MRR@10'),(a,b,c)): add('B',e,l,'DEV',73,k,'','level',f'{v:.4f}',None,None,'','exploratory',p)
for e,l,v,lo,hi in [('R50','Dense + rerank 50','0.036','-0.021','0.096'),('C01/R30','Dense + rerank 30','0.033','-0.023','0.093'),('W90','RRF 0.9/0.1','-0.004','-0.038','0.031'),('TOK512','Token chunks 512/64','-0.001','-0.023','0.023'),('C11','TOK512 + rerank 30','0.054','0.001','0.111')]: add('B',e,l,'DEV',73,'nDCG@10','','difference',v,lo,hi,'C00','exploratory',p)
p=R/'01_RP1_B-R1_RESULTS.md'; t=src(p)[0]
for v in('0.0822','0.0137','0.1507'):
    if v not in t: raise SystemExit(v)
add('B','R50','Dense + rerank 50','DEV',73,'Recall@5','','difference','0.0822','0.0137','0.1507','C00','exploratory',p,check=False)
p=R/'preprocessing/PREPROCESSING_PHASE1_RESULTS.md'
for e,l,v,lo,hi,x in [('P01','Noise cleaning','-0.003','-0.016','0.007',''),('P02','Document header','0.080','0.022','0.145','Holm p 0.012; gain sits in one document: +0.007 [-0.023; 0.038] without it'),('P02P','Wrong header (placebo)','-0.116','-0.167','-0.067',''),('P03','Table header context','-0.004','-0.013','0.001',''),('P06','P01+P02+P03','0.084','0.023','0.150','Holm p 0.012; +0.012 [-0.023; 0.047] without one document')]: add('B-PP',e,l,'DEV',73,'nDCG@10','','difference',v,lo,hi,'P00','exploratory',p,x)
# ---- Stage C
p=R/'stage_c/evaluation/final_c/STAGE_C_FINAL_ANALYSIS.md'
GEN={'G010A':'Qwen3-4B BF16','G010B':'Qwen3-8B BF16','G010C':'Qwen3-8B FP8 (W8A16)','G010D':'Qwen3-14B FP8 (W8A16)','G010E':'gpt-oss-20b MXFP4 (exploratory)'}
T=p.read_text('utf8')
for k,g in zip('ABCDE',GEN):
    m=re.search(rf'^\|{k}(?: thăm dò)?\|([\d,]+) \[([\d,]+) đến ([\d,]+)\]\|([\d,]+) \[([\d,]+) đến ([\d,]+)\]',T,re.M)
    for j,i in(('Sonnet',1),('Sol',4)): add('C',g,GEN[g],'DEV',73,'GAS',j,'level',f(m[i]),f(m[i+1]),f(m[i+2]),'','failed equivalence pilot' if k=='E' else 'exploratory',p)
    if k!='B':
        m=re.search(rf'^\|{k}−B(?: thăm dò)?\|([−\d,]+) \[([−\d,]+) đến ([−\d,]+)\]\|([−\d,]+) \[([−\d,]+) đến ([−\d,]+)\]',T,re.M)
        for j,i in(('Sonnet',1),('Sol',4)): add('C',g,GEN[g],'DEV',73,'GAS',j,'difference',f(m[i]),f(m[i+1]),f(m[i+2]),'G010B','failed equivalence pilot' if k=='E' else ('negative' if k=='A' else 'insufficient evidence'),p)
# ---- Stage D
p=R/'stage_d/STAGE_D_FINAL_ANALYSIS.md'; T=p.read_text('utf8'); LD={'C00':'Dense top 5','C01':'Rerank 30, top 5','C11':'TOK512 + rerank 30, top 5'}
N=r'([+−\d,]+)'
for e in LD:
    m=re.search(rf'^\| {e} \| {N} \[{N}; {N}\] \| {N} \[{N}; {N}\] \|',T,re.M)
    for j,i in(('Sonnet',1),('Sol',4)): add('D',e,LD[e],'DEV',73,'GAS',j,'level',f(m[i]),f(m[i+1]),f(m[i+2]),'','exploratory',p)
for e in('C01','C11'):
    m=re.search(rf'^\| {e} − C00 \| {N} \[{N}; {N}\] \|[^|]*\| {N} \[{N}; {N}\] \|',T,re.M)
    for j,i in(('Sonnet',1),('Sol',4)): add('D',e,LD[e],'DEV',73,'GAS',j,'difference',f(m[i]),f(m[i+1]),f(m[i+2]),'C00','insufficient evidence',p)
# ---- Stage E
p=R/'stage_e/STAGE_E_FINAL_ANALYSIS.md'; T=p.read_text('utf8'); LE={'C00':'BGE-M3 dense (anchor)','G021':'Evidence cap 1,500','G023':'Optional citation','G024':'Narrow abstention (Best Fixed)','G001':'E5 dense','G002':'BM25','G003':'Hybrid RRF','G005':'Qwen3 embedding'}
for e in LE:
    m=re.search(rf'^\| {e} [^|]*\| {N} \| (?:–|{N} \[{N}; {N}\]) \| {N} \| (?:–|{N} \[{N}; {N}\]) \|',T,re.M); g=m.groups()
    for j,i in(('Sonnet',0),('Sol',4)):
        add('E',e,LE[e],'DEV',73,'GAS',j,'level',f(g[i]),None,None,'','exploratory',p)
        if g[i+1]: add('E',e,LE[e],'DEV',73,'GAS',j,'difference',f(g[i+1]),f(g[i+2]),f(g[i+3]),'C00','negative' if e in('G001','G002','G003') else ('selected on Dev, not replicated' if e=='G024' else 'insufficient evidence'),p,'7 comparisons, no multiplicity correction')
# ---- Stage F
p=R/'stage_f/F0_REPORT.md'
for j,v,lo,hi in(('Sonnet','0.0183','-0.0240','0.0651'),('Sol','0.0285','-0.0297','0.0913')): add('F0','margin12','Selective rerank, offline replay','DEV',73,'GAS',j,'difference',v,lo,hi,'C00','insufficient evidence',p,'offline replay, not a deployed policy')
p=R/'stage_f/a002/A002_REPORT.md'
add('F-A002','A002','Lexical routing to hybrid','DEV',73,'GAS','Sonnet','difference','-0.0103','-0.0308','0','C00','negative',p,'6/73 questions routed',check=False); chk(p,'0.0103','0.0308')
p=R/'stage_f/F1_REPORT.md'
for e,l,s,u in(('G024','Always G024','0.510','0.464'),('G024R','Always G024 + rerank','0.485','0.478'),('ADAPTIVE','Adaptive, out of fold','0.532','0.500')):
    for j,v in(('Sonnet',s),('Luna',u)): add('F1',e,l,'DEV',73,'GAS',j,'level',v,None,None,'','exploratory',p)
for e,ref,s,u in(('ADAPTIVE','G024',('0.022','-0.038','0.082'),('0.035','-0.021','0.095')),('ADAPTIVE','G024R',('0.047','-0.015','0.112'),('0.021','-0.044','0.088')),('G024R','G024',('-0.025','-0.112','0.063'),('0.014','-0.072','0.101'))):
    for j,v in(('Sonnet',s),('Luna',u)): add('F1',e,f'{e} - {ref}','DEV',73,'GAS',j,'difference',*v,ref,'insufficient evidence',p)
# ---- Stage G (from JSON, full precision)
p=R/'stage_g/joint/evaluation/FINAL_RESULT.json'; J=json.loads(p.read_bytes()); HY={'ADAPTIVE-G024':'H1','G024-C00':'H2','ADAPTIVE-G024R':'H3'}
for sp,b in J['by_split'].items():
    for j in('sonnet','luna'):
        for e,v in b['gas'][j].items(): add('G',e,e,sp if sp!='POOLED' else 'HELD_OUT_POOLED',b['questions'],'GAS',j.title(),'level',round(v,6),None,None,'','confirmatory' if sp=='POOLED' else 'descriptive by split',p,check=False)
        for c,v in b['contrasts'][j].items():
            e,ref=c.split('-'); lo,hi=v['paired_bootstrap_95']
            add('G',e,c,sp if sp!='POOLED' else 'HELD_OUT_POOLED',b['questions'],'GAS',j.title(),'difference',round(v['absolute'],6),round(lo,6),round(hi,6),ref,('insufficient evidence' if HY.get(c)!='H3' else 'not established') if sp=='POOLED' and c in HY else 'descriptive',p,HY.get(c,''),check=False)
W=lambda n,rs:(lambda h:[h.writeheader(),h.writerows(rs)])(csv.DictWriter(open(O/n,'w',encoding='utf-8-sig',newline=''),list(rs[0]),lineterminator='\n'))
W('EXPERIMENT_RESULTS_MASTER.csv',rows)
# ---- other sources of the figures
from collections import Counter
g=[json.loads(l) for l in open(F/'benchmark/extended/GOLDEN_CORE.jsonl',encoding='utf8') if l.strip()]; K=Counter((x['frozen_split'],x['answer_kind']) for x in g); sp=('DEVELOPMENT','VALIDATION','TEST'); ak=('DIRECT','MULTI_SOURCE','SOURCE_CONFLICT','ABSTENTION_OR_INSUFFICIENT_EVIDENCE')
W('data/dataset_composition.csv',[dict(split=s,answer_kind=a,questions=K[s,a]) for s in sp for a in ak])
S=[json.loads(l) for l in open(F/'SourceManifest.jsonl',encoding='utf8') if l.strip()]; y=Counter((x['published_at'] or 'UNKNOWN')[:7] for x in S); W('data/corpus_by_month.csv',[dict(month=k,documents=v) for k,v in sorted(y.items())])
lat=json.loads((R/'stage_g/LATENCY_POOLED.json').read_bytes()); W('data/latency_pooled.csv',[dict(config=c,**lat[k]) for c,k in(('G024','never'),('ADAPTIVE','adaptive'),('G024R','always'))])
p=R/'stage_f/F1_REPORT.md'; chk(p,'20/73','27.4','15/73','20.5')
W('data/rerank_utilisation.csv',[dict(split='Dev (out of fold)',questions=73,reranked=20)]+[dict(split=k.title(),questions=v['questions'],reranked=v['reranked']) for k,v in J['by_split'].items() if k!='POOLED']+[dict(split='Held-out pooled',questions=66,reranked=J['by_split']['POOLED']['reranked'])])
LR,RN=J['luna_reliability'],J['repeat_noise']; pj=R/'stage_f/judge_luna/LUNA_REPORT.md'; pf=R/'stage_g/joint/evaluation/FINAL_RESULT.json'
jr=[dict(measure='Sonnet vs Sol, claim correct (Stage C)',type='agreement',n=660,equal_pct=90.30,source='STAGE_C_FINAL_ANALYSIS.md'),dict(measure='Sonnet vs Luna, same GAS (Stage F1)',type='agreement',n=146,equal_pct=round(110/146*100,1),source='F1_REPORT.md'),dict(measure='Sonnet vs Luna median, same GAS (Stage G)',type='agreement',n=168,equal_pct=round(LR['sonnet_vs_median']['equal']/168*100,1),source=pf.name),
 dict(measure='Sonnet repeat (Stage E)',type='repeat',n=30,equal_pct=round(26/30*100,1),source=pj.name),dict(measure='Sol repeat (Stage E)',type='repeat',n=30,equal_pct=round(29/30*100,1),source=pj.name),dict(measure='Sonnet repeat (Stage F1)',type='repeat',n=20,equal_pct=90.0,source=pj.name),dict(measure='Luna repeat, one pass (Stage F1)',type='repeat',n=20,equal_pct=70.0,source=pj.name),
 dict(measure='Sonnet repeat (Stage G)',type='repeat',n=20,equal_pct=RN['sonnet']['equal']*5.0,source=pf.name),dict(measure='Luna median repeat (Stage G)',type='repeat',n=20,equal_pct=RN['luna_median']['equal']*5.0,source=pf.name),dict(measure='Luna three passes all equal (Stage G)',type='repeat',n=168,equal_pct=round(LR['all_three_equal']/168*100,1),source=pf.name)]
chk(R/'stage_c/evaluation/final_c/STAGE_C_FINAL_ANALYSIS.md','90.30'); chk(R/'stage_f/F1_REPORT.md','110/146'); chk(pj,'14/20','18/20','26/30','29/30'); W('data/judge_reliability.csv',jr)
q=lambda n:json.loads((R/n).read_bytes()); led=json.loads((A/'10_RESOURCE_AND_COST_LEDGER.json').read_bytes()); cp=q('stage_c/execution_cpu/budget/STAGEC_CPU_COST_LEDGER.json')
chk(R/'02_STAGE_B_SYNTHESIS.md','1.65'); chk(R/'preprocessing/PREPROCESSING_PHASE1_RESULTS.md','0.43')
full=q('stage_c/execution_cpu/STAGE_C_FULL_COST_LEDGER.json')['incremental_estimate']
W('data/research_cost.csv',[dict(stage=a,usd=b,basis=c) for a,b,c in[('A',led['incurred_estimated_usd'],'10_RESOURCE_AND_COST_LEDGER.json, upper bound'),('B',1.65,'02_STAGE_B_SYNTHESIS.md'),('B preprocessing',0.43,'PREPROCESSING_PHASE1_RESULTS.md'),('C model fetch',cp['stagec_compute_spent_before_usd'],'STAGEC_CPU_COST_LEDGER.json'),('C pilot',cp['summary']['total_usd_estimate'],'STAGEC_CPU_COST_LEDGER.json'),('C full run',full,'STAGE_C_FULL_COST_LEDGER.json'),('D',q('stage_d/STAGE_D_COST_LEDGER.json')['total_estimate'],'STAGE_D_COST_LEDGER.json'),('E',q('stage_e/STAGE_E_COST_LEDGER.json')['total_estimate'],'STAGE_E_COST_LEDGER.json'),('F0 and A002',0,'offline replay'),('F1',q('stage_f/F1_COST_LEDGER.json')['total_estimate'],'F1_COST_LEDGER.json'),('G Validation',q('stage_g/V001_COST_LEDGER.json')['total_estimate'],'V001_COST_LEDGER.json'),('G Test',q('stage_g/T900_COST_LEDGER.json')['total_estimate'],'T900_COST_LEDGER.json')]])
D=J['descriptive']['sonnet']['POOLED']; W('data/heldout_secondary.csv',[dict(config=k,**{a:(round(b,4) if isinstance(b,float) else b) for a,b in v.items()}) for k,v in D.items()])
PO=J['pooled']['official']; W('data/hypotheses.csv',[dict(hypothesis=h,contrast=c,judge=j.title(),delta=v['absolute'],ci_low=v['paired_bootstrap_95'][0],ci_high=v['paired_bootstrap_95'][1],cluster_low=v['cluster_bootstrap_95'][0],cluster_high=v['cluster_bootstrap_95'][1],one_sided_lower=v['lower_one_sided_95'],raw_p=v['sign_flip_p'],holm_p=PO['primary'].get(c,{}).get('holm_p') if j=='sonnet' else None,improved=v['improved'],declined=v['declined'],unchanged=v['unchanged']) for c,h in HY.items() for j in('sonnet','luna') for v in[PO['contrasts'][j][c]]])
W('data/SOURCES.csv',[dict(source=rel(k),sha256=v[1]) for k,v in cache.items()])
print(len(rows),'result rows;',n_checked,'copied numbers found in their source; Stage C full',full)
