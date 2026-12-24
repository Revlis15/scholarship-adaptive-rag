"""Draws figures/FIGxx.{svg,png} from EXPERIMENT_RESULTS_MASTER.csv and data/*.csv only. No experiment is run."""
import csv
from pathlib import Path
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt, matplotlib.ticker
from matplotlib.patches import FancyBboxPatch
O=Path(__file__).resolve().parents[1]
C=['#257de0','#f47230','#00b894','#f2a600']; INK,SEC,GRID,SUR='#191919','#666666','#e4e4e4','#ffffff'
plt.rcParams.update({'font.family':'Segoe UI','font.size':10,'text.color':INK,'axes.labelcolor':SEC,'xtick.color':SEC,'ytick.color':INK,'axes.edgecolor':GRID,'axes.spines.top':False,'axes.spines.right':False,'axes.spines.left':False,'svg.fonttype':'none','svg.hashsalt':'sl26','figure.facecolor':SUR,'axes.facecolor':SUR,'axes.axisbelow':True})
L=lambda n:list(csv.DictReader(open(O/n,encoding='utf-8-sig'))); M=L('EXPERIMENT_RESULTS_MASTER.csv')
from decimal import Decimal as D,ROUND_HALF_UP
vn=lambda x,d=3:str(D(repr(round(float(x),6))).quantize(D(1).scaleb(-d),ROUND_HALF_UP)).replace('.',',').replace('-','−')
def sel(**k): return [r for r in M if all(r[a]==str(b) for a,b in k.items())]
def one(**k):
    r=sel(**k); assert len(r)==1,(k,len(r)); r=r[0]; g=lambda x:float(r[x]) if r[x] else None; return g('value'),g('ci95_low'),g('ci95_high')
def fig(w,h,n=1,**k):
    f,a=plt.subplots(1,n,figsize=(w,h),**k); return f,a
def head(f,t,s): f.text(.02,.985,t,fontsize=13,fontweight='semibold',va='top'); f.text(.02,.985-.32/f.get_figheight(),s,fontsize=9.5,color=SEC,va='top')
def save(f,n,note,top=.80,**k):
    f.subplots_adjust(top=1-(.85+k.pop('extra',0))/f.get_figheight(),bottom=k.pop('bottom',.95/f.get_figheight()),**k); f.text(.02,.12/f.get_figheight(),note,fontsize=8,color=SEC,va='bottom')
    q=O/f'figures/{n}.svg'; f.savefig(q,metadata={'Date':None}); q.write_bytes(q.read_bytes().replace(b'\r\n',b'\n')); f.savefig(O/f'figures/{n}.png',dpi=200); plt.close(f)
def forest(a,labels,series,names,ref=None,refname='',xl=''):
    """series: list (one per judge) of (v,lo,hi) lists"""
    m=len(series); off=[0] if m==1 else [-.16,.16]
    for i,(S,nm) in enumerate(zip(series,names)):
        for y,p in enumerate(S):
            if p is None or p[0] is None: continue
            yy=y+off[i]
            if p[1] is not None: a.plot([p[1],p[2]],[yy,yy],color=C[i],lw=2,solid_capstyle='round',zorder=2)
            a.plot(p[0],yy,'o',ms=8,color=C[i],mec=SUR,mew=1.5,zorder=3,label=nm if y==next(j for j,q in enumerate(S) if q) else None)
    if ref is not None:
        a.axvline(ref,color=SEC,lw=1.2,ls=(0,(6,4)),zorder=1)
    a.set_yticks(range(len(labels)),labels); a.set_ylim(len(labels)-.5,-.5); a.grid(axis='x',color=GRID,lw=.8); a.tick_params(length=0); a.set_xlabel(xl)
    a.xaxis.set_major_locator(matplotlib.ticker.MultipleLocator(.05)); a.xaxis.set_major_formatter(lambda x,_:vn(x,2))
    if m>1: a.legend(loc='lower right',bbox_to_anchor=(1,1.0),ncol=2,frameon=False,fontsize=9,handletextpad=.2)
PROV='PROVISIONAL_NOT_HUMAN_VALIDATED. '
D0='Đường gạch: 0, không chênh lệch'
# 01
f,(a,b)=fig(11,4.6,2,gridspec_kw={'width_ratios':[1.25,1]}); R=L('data/dataset_composition.csv'); sp=['DEVELOPMENT','VALIDATION','TEST']; kd=['DIRECT','MULTI_SOURCE','SOURCE_CONFLICT','ABSTENTION_OR_INSUFFICIENT_EVIDENCE']; kn=['Trực tiếp','Nhiều nguồn','Nguồn mâu thuẫn','Cần từ chối']
left=[0]*3
for i,k in enumerate(kd):
    v=[int(next(r['questions'] for r in R if r['split']==s and r['answer_kind']==k)) for s in sp]; a.barh(range(3),v,left=left,height=.42,color=C[i],edgecolor=SUR,linewidth=2,label=kn[i])
    for y,x in enumerate(v):
        if x>=5: a.text(left[y]+x/2,y,x,ha='center',va='center',fontsize=9,color=SUR if i==0 else INK)
    left=[p+q for p,q in zip(left,v)]
for y,x in enumerate(left): a.text(x+1,y,x,va='center',fontweight='semibold')
a.set_yticks(range(3),['Dev','Validation','Test']); a.invert_yaxis(); a.set_xlim(0,82); a.grid(axis='x',color=GRID,lw=.8); a.tick_params(length=0); a.set_xlabel('Số câu hỏi'); a.legend(ncol=2,frameon=False,loc='lower left',bbox_to_anchor=(0,1.0),fontsize=9)
Q=L('data/corpus_by_month.csv'); x=[r['month'] for r in Q]; v=[int(r['documents']) for r in Q]; b.barh(range(len(x)),v,height=.6,color=C[0])
for i,z in enumerate(v): b.text(z+.5,i,z,va='center',fontsize=9)
b.set_yticks(range(len(x)),['Không rõ ngày' if r=='UNKNOWN' else f'{r[5:]}/{r[:4]}' for r in x]); b.invert_yaxis(); b.set_xticks([]); b.spines['bottom'].set_visible(False); b.tick_params(length=0); b.set_title('Tài liệu trong corpus theo tháng công bố',loc='left',fontsize=10,color=SEC)
head(f,'Thành phần dữ liệu nghiên cứu','139 câu hỏi (cấu hình Extended) và 105 tài liệu, đã khóa bằng SHA-256'); save(f,'FIG01_dataset_corpus','Nguồn: SL26-HISTORICAL-EVAL-FROZEN-V1. Dữ liệu sản phẩm cập nhật sau 16/11/2026 không nằm trong hình này.',left=.09,right=.97,wspace=.32,extra=.35)
# diagrams
def boxes(f,a,B,E,fs=9):
    a.axis('off'); P={}
    for k,x,y,w,h,t,c in B:
        a.add_patch(FancyBboxPatch((x,y),w,h,boxstyle='round,pad=0,rounding_size=.012',fc=c or '#f4f7fb',ec='none',transform=a.transData)); a.text(x+w/2,y+h/2,t,ha='center',va='center',fontsize=fs,linespacing=1.35); P[k]=(x,y,w,h)
    for s,d,t in E:
        A,Z=P[s],P[d]
        if Z[0]>=A[0]+A[2]-1e-6: p,q=(A[0]+A[2],A[1]+A[3]/2),(Z[0],Z[1]+Z[3]/2)
        elif Z[1]<A[1]: p,q=(A[0]+A[2]/2,A[1]),(Z[0]+Z[2]/2,Z[1]+Z[3])
        else: p,q=(A[0]+A[2]/2,A[1]+A[3]),(Z[0]+Z[2]/2,Z[1])
        a.annotate('',q,p,arrowprops=dict(arrowstyle='-|>',color=SEC,lw=1.2,shrinkA=2,shrinkB=2)); 
        if t: a.text((p[0]+q[0])/2,(p[1]+q[1])/2+.025,t,ha='center',fontsize=8.5,color=SEC)
    a.set_xlim(0,1); a.set_ylim(0,1)
BL='#cce3fd'
f,a=fig(11.5,4.6)
B=[('d',0,.62,.15,.3,'Corpus 105 tài liệu\nGolden 139 câu\nKhóa',BL)]+[(k,.19+i*.137,.62,.122,.3,t,None) for i,(k,t) in enumerate([('A','Stage A\nEmbedding,\nchunking'),('B','Stage B\nRerank, RRF,\ntiền xử lý'),('C','Stage C\nGenerator\nChọn G010B'),('D','Stage D\nContext\nGiữ C00'),('E','Stage E\nCấu hình cố định\nChọn G024'),('F','Stage F\nAdaptive\nKhóa ngưỡng')])]
B+=[('G1',.19,.1,.2,.28,'Khóa giao thức\ngiả thuyết, biên 0,05',None),('G2',.43,.1,.16,.28,'Validation\n30 câu',BL),('G3',.63,.1,.16,.28,'Test\n36 câu',BL),('G4',.83,.1,.17,.28,'Chấm ẩn nhánh một đợt\nMở nhãn một lần\nGộp 66 câu',None)]
boxes(f,a,B,[('d','A',''),('A','B',''),('B','C',''),('C','D',''),('D','E',''),('E','F',''),('G1','G2',''),('G2','G3',''),('G3','G4','')])
a.plot([.936,.936,.29],[.62,.5,.5],color=SEC,lw=1.2); a.annotate('',(.29,.385),(.29,.5),arrowprops=dict(arrowstyle='-|>',color=SEC,lw=1.2)); a.text(.19,.95,'Phát triển: chỉ 73 câu Dev',fontsize=9.5,color=SEC); a.text(.43,.41,'Xác nhận: Stage G',fontsize=9.5,color=SEC)
head(f,'Quy trình nghiên cứu','Mọi lựa chọn cấu hình dừng ở Dev; tập giữ kín chỉ mở sau khi khóa giao thức'); save(f,'FIG02_methodology','Cổng lặp T1 ở Validation không đạt; owner chấp nhận sai lệch trước khi chấm điểm (PROTOCOL_DEVIATION_REGISTER.md).',left=.02,right=.98,bottom=.1)
# 03 matrix
f,a=fig(11.5,5.2); a.axis('off'); T=[('Stage','Câu hỏi','Phạm vi thử','Dữ liệu','Kết quả'),('A','Embedding, chunking','12 thí nghiệm retrieval','73 Dev','BGE-M3 hơn E5'),('B','Rerank, trộn điểm, chunk token','6 đợt, B-R1 đến B-R6','73 Dev','Rerank tăng Recall@5; RRF không hơn dense'),('B-PP','Tiền xử lý','5 biến thể và 1 replay','73 Dev','Header giúp, dồn vào một tài liệu'),('C','Generator','5 model','73 Dev','Giữ G010B; model 4B kém hơn'),('D','Context','3 context','73 Dev','Chưa xác lập; giữ C00'),('E','Cấu hình cố định','7 biến thể và C00','73 Dev','Chọn G024, bằng chứng mỏng'),('F0, A002','Định tuyến, replay','2 tín hiệu chính','73 Dev','Chưa xác lập; A002 âm'),('F1','Adaptive','3 chính sách','73 Dev','Đủ điều kiện kiểm tra'),('G','H1, H2, H3','4 cấu hình','30 Val + 36 Test','Không giả thuyết nào được xác lập')]
X=[0,.1,.36,.57,.71]
for i,r in enumerate(T):
    y=.96-i*.1; 
    for x,t in zip(X,r): a.text(x,y,t,fontsize=9.5,va='center',color=SEC if i==0 else INK,fontweight='semibold' if i and x==0 else 'normal')
    a.plot([0,1],[y-.05]*2,color=GRID,lw=.8)
a.set_xlim(0,1); a.set_ylim(0,1.02); head(f,'Ma trận thí nghiệm','Chín nhóm thí nghiệm từ Stage A đến G'); save(f,'FIG03_experiment_matrix','Chi tiết từng thí nghiệm: EXPERIMENT_MATRIX_FINAL.md.',left=.03,right=.98,bottom=.08)
# 04
ids=['E000','E004M','E004Q','E021O','E021T','E021H']; nm=['E5-small, dense','BGE-M3, dense (C00)','Qwen3-Embedding, dense','BGE-M3, chồng lấn 150 ký tự','BGE-M3, chunk theo cấu trúc','BGE-M3 + BM25, RRF']
def lv(st,e,m): return [float(r['value']) for r in sel(stage=st,experiment=e,metric=m,kind='level')][0]
f,(a,b)=fig(11,4.4,2,sharey=True,gridspec_kw={'width_ratios':[1,1.15]}); v=[lv('A',e,'nDCG@10') for e in ids]; a.barh(range(6),v,height=.45,color=C[0])
for i,z in enumerate(v): a.text(z+.012,i,vn(z),va='center',fontsize=9)
a.set_xlim(0,1); a.set_yticks(range(6),nm); a.tick_params(length=0); a.grid(axis='x',color=GRID,lw=.8); a.set_xlabel('nDCG@10'); a.xaxis.set_major_formatter(lambda x,_:vn(x,1))
S=[]
for e in ids:
    r=sel(stage='A',experiment=e,metric='nDCG@10',kind='difference'); S.append((float(r[0]['value']),float(r[0]['ci95_low']),float(r[0]['ci95_high'])) if r else None)
forest(b,nm,[S],[''],0,xl='Chênh nDCG@10 so với BGE-M3 dense, CI95'); b.text(.004,1,'mốc',fontsize=9,color=SEC,va='center'); head(f,'So sánh embedding: BGE-M3 hơn E5-small rõ rệt trên Dev','73 câu Dev, bootstrap ghép cặp. '+D0); save(f,'FIG04_embedding','Qwen3-Embedding chưa tái lập được giữa hai phần cứng. CI chứa 0 không có nghĩa tương đương. Nguồn: Stage A, tài liệu 85.',left=.2,right=.97,wspace=.08)
# 05
ids=['BM25','E021H','W90','TOK512','C01/R30','R50','C11']; nm=['BM25','RRF 0,5/0,5','RRF 0,9/0,1','Chunk 512 token','Rerank 30','Rerank 50','Chunk 512 token + rerank 30']
f,(a,b)=fig(11,4.6,2,sharey=True); vals=[(lv('B',e,'nDCG@10'),lv('B',e,'Recall@5')) for e in ids]
for i,(m,k) in enumerate((('nDCG@10',0),('Recall@5',1))): a.plot([z[k] for z in vals],range(7),'o',ms=9,color=C[i],mec=SUR,mew=1.5,label=m)
c0=(lv('B','C00','nDCG@10'),lv('B','C00','Recall@5'))
for i in(0,1): a.axvline(c0[i],color=C[i],lw=1.2,ls=(0,(6,4)),alpha=.7,zorder=1)
a.set_yticks(range(7),nm); a.set_ylim(6.5,-.5); a.grid(axis='x',color=GRID,lw=.8); a.tick_params(length=0); a.xaxis.set_major_formatter(lambda x,_:vn(x,2)); a.legend(ncol=2,frameon=False,loc='lower right',bbox_to_anchor=(1,1),fontsize=9); a.set_xlabel('Điểm; đường gạch là dense C00')
S=[None,one(stage='A',experiment='E021H',metric='nDCG@10',kind='difference')]+[one(stage='B',experiment=e,metric='nDCG@10',kind='difference') for e in ids[2:]]; forest(b,nm,[S],[''],0,xl='Chênh nDCG@10 so với C00, CI95'); b.text(.004,0,'không báo cáo CI',fontsize=9,color=SEC,va='center')
head(f,'So sánh truy hồi: rerank tăng Recall@5; trộn BM25 không hơn dense','73 câu Dev, thăm dò, không hiệu chỉnh đa so sánh. '+D0); save(f,'FIG05_retrieval','C11 có CI trên 0 ở cách tính chính nhưng chứa 0 ở cách tính phụ (Series B). Nguồn: 02_STAGE_B_SYNTHESIS.md, Stage A.',left=.2,right=.97,wspace=.08,extra=.15)
# 06-08
def judged(n,st,ids,nm,j2,title,sub,note,kind='level',h=4.2,both=True):
    f,ax=fig(11,h,2,sharey=True) if both else fig(9.5,h); a=ax[0] if both else ax
    G=lambda k:[[one(stage=st,experiment=e,metric='GAS',judge=j,kind=k) if sel(stage=st,experiment=e,metric='GAS',judge=j,kind=k) else None for e in ids] for j in('Sonnet',j2)]
    J=['Sonnet (chính)',j2+' (độc lập)']
    if both: forest(a,nm,G('level'),J,xl='GAS'); a.get_legend().remove(); forest(ax[1],nm,G('difference'),J,0,xl='Chênh GAS so với mốc, CI95')
    else: forest(a,nm,G('difference'),J,0,xl='Chênh GAS so với C00, CI95')
    head(f,title,sub); save(f,n,note,left=.24,right=.97,wspace=.08,extra=.15)
judged('FIG06_generator','C',['G010A','G010B','G010C','G010D','G010E'],['Qwen3-4B BF16','Qwen3-8B BF16 (mốc, được giữ)','Qwen3-8B FP8','Qwen3-14B FP8','gpt-oss-20b MXFP4, thăm dò'],'Sol','So sánh generator: chỉ model 4B có CI nằm hẳn dưới mốc 8B','73 câu Dev, cùng context và prompt. '+D0,PROV+'Lượng tử hóa và kích thước thay đổi cùng lúc ở một số nhánh. Nguồn: STAGE_C_FINAL_ANALYSIS.md.')
judged('FIG07_context','D',['C00','C01','C11'],['C00: dense, 5 đoạn (mốc)','C01: rerank 30, 5 đoạn','C11: chunk 512 token + rerank'],'Sol','Tối ưu context: chưa xác lập cấu hình nào hơn C00','73 câu Dev, generator G010B. '+D0,PROV+'C00 dùng lại điểm Stage C; đợt chấm khác nhau có thể làm lệch điểm Sol. Nguồn: STAGE_D_FINAL_ANALYSIS.md.',h=3.6)
judged('FIG08_fixed_ablation','E',['G024','G023','G005','G021','G002','G001','G003'],['G024: từ chối hẹp','G023: trích dẫn tùy chọn','G005: Qwen3-Embedding','G021: evidence 1.500 token','G002: BM25','G001: E5 dense','G003: hybrid RRF'],'Sol','Ablation RAG cố định: G024 vừa đủ điều kiện chọn, truy hồi yếu làm giảm điểm','73 câu Dev, bảy so sánh không hiệu chỉnh. '+D0,PROV+'Cận dưới của G024 chỉ +0,0008 theo Sonnet; judge Sol không xác nhận. Nguồn: STAGE_E_FINAL_ANALYSIS.md.',h=4.8,both=False)
# 09
f,a=fig(11.5,4.4); B=[('q',0,.36,.1,.28,'Câu hỏi',BL),('r',.14,.36,.15,.28,'BGE-M3 dense\ntop 50',None),('m',.33,.36,.18,.28,'Biên cosine\nhạng 1 − hạng 2\n< 0,0089?',BL),('k',.57,.68,.17,.26,'Rerank 30 đoạn\nbge-reranker-v2-m3',None),('n',.57,.06,.17,.26,'Giữ thứ tự dense',None),('p',.79,.36,.1,.28,'5 đoạn đầu\nprompt G024',None),('g',.92,.36,.08,.28,'Qwen3-8B',None)]
boxes(f,a,B,[('q','r',''),('r','m',''),('m','k',''),('m','n',''),('k','p',''),('n','p',''),('p','g','')]); a.text(.525,.72,'Có\n13/66 câu',ha='center',fontsize=9,color=SEC); a.text(.525,.2,'Không\n53/66 câu',ha='center',fontsize=9,color=SEC)
head(f,'Kiến trúc định tuyến Adaptive','Chỉ rerank khi truy hồi dense phân vân giữa hai đoạn đứng đầu; ngưỡng học trên 73 câu Dev rồi khóa'); save(f,'FIG09_adaptive_routing','Nguyên mẫu nghiên cứu, không phải kiến trúc của ScholarLens Public Beta. Nguồn: FINAL_ADAPTIVE_POLICY.json.',left=.02,right=.98,bottom=.12)
# 10
f,ax=fig(11,4,2,sharey=True); lb=['Dev (73)','Validation (30)','Test (36)','Gộp giữ kín (66)']
for a,e,ref,t,dv in((ax[0],'ADAPTIVE','G024','Adaptive − G024','F1'),(ax[1],'G024','C00','G024 − C00','E')):
    S=[]
    for j in('Sonnet','Luna'):
        q=[one(stage='F1',experiment=e,reference=ref,judge=j,kind='difference') if dv=='F1' else (one(stage='E',experiment='G024',judge='Sonnet',kind='difference') if j=='Sonnet' else None)]
        S.append(q+[one(stage='G',experiment=e,reference=ref,judge=j,kind='difference',split=s) for s in('VALIDATION','TEST','HELD_OUT_POOLED')])
    forest(a,lb,S,['Sonnet (chính)','Luna (độc lập)'],0,xl='Chênh GAS, CI95'); a.set_title(t,loc='left',fontsize=10.5)
ax[0].get_legend().remove(); head(f,'Dev so với tập giữ kín: lợi thế không lặp lại đều','Lợi thế của Adaptive chủ yếu nằm ở Validation; lợi thế của G024 trên Dev mất ở tập giữ kín. '+D0); save(f,'FIG10_dev_vs_heldout',PROV+'G024 − C00 trên Dev chấm bằng Sonnet và Sol, không có Luna. Nguồn: Stage E, F1, G.',left=.13,right=.97,wspace=.08,extra=.15)
# 11
f,ax=fig(11,3.9,3,sharex=True,sharey=True); cf=['C00','G024','G024R','ADAPTIVE']; cn=['C00','G024','G024R','Adaptive']
for a,s,t in zip(ax,('VALIDATION','TEST','HELD_OUT_POOLED'),('Validation, 30 câu','Test, 36 câu','Gộp, 66 câu')):
    for i,j in enumerate(('Sonnet','Luna')):
        v=[one(stage='G',experiment=e,label=e,judge=j,kind='level',split=s)[0] for e in cf]; ys=[y+(-.17,.17)[i] for y in range(4)]; a.barh(ys,v,height=.31,color=C[i],edgecolor=SUR,linewidth=1.5,label=['Sonnet (chính)','Luna (độc lập)'][i])
        for y,z in zip(ys,v): a.text(z+.012,y,vn(z),va='center',fontsize=8.5)
    a.set_yticks(range(4),cn); a.set_ylim(3.5,-.5); a.set_xlim(0,.75); a.grid(axis='x',color=GRID,lw=.8); a.tick_params(length=0); a.set_title(t,loc='left',fontsize=10.5); a.xaxis.set_major_formatter(lambda x,_:vn(x,1)); a.set_xlabel('GAS trung bình')
ax[2].legend(ncol=2,frameon=False,loc='lower right',bbox_to_anchor=(1.02,1.1),fontsize=9); head(f,'GAS cuối cùng của bốn cấu hình','Điểm trung bình; kết luận dựa trên chênh lệch ghép cặp ở hình 12, không dựa trên hình này'); save(f,'FIG11_final_gas',PROV+'Nguồn: FINAL_RESULT.json.',left=.09,right=.97,wspace=.1,extra=.25)
# 12
H=L('data/hypotheses.csv'); f,a=fig(10.5,4.4); lb=['H1: Adaptive − G024\nHolm p = 0,086','H2: G024 − C00\nHolm p = 0,908','H3: Adaptive − G024R\ncận dưới một phía −0,071']; S=[[tuple(float(r[k]) for k in('delta','ci_low','ci_high')) for r in H if r['judge']==j] for j in('Sonnet','Luna')]
forest(a,lb,S,['Sonnet (chính)','Luna (độc lập)'],0,xl='Chênh GAS trên 66 câu giữ kín, CI95 hai phía'); a.plot([-.05,-.05],[1.55,2.45],color=SEC,lw=1.5); a.text(-.052,1.62,'biên −0,05',ha='right',fontsize=9,color=SEC,va='center'); a.set_xlim(-.13,.2)
head(f,'Không giả thuyết nào được xác lập','H1 có CI theo câu trên 0 nhưng p hiệu chỉnh vượt 0,05; CI theo cụm nguồn chứa 0. '+D0); save(f,'FIG12_hypotheses',PROV+'H3 đánh giá bằng cận dưới một phía 95 % (−0,071), thấp hơn biên −0,05. Nguồn: FINAL_RESULT.json.',left=.22,right=.97,extra=.15)
# 13
T={r['config']:r for r in L('data/latency_pooled.csv')}; f,ax=fig(11,4.3,2,sharey=True); g={'G024':'G024','ADAPTIVE':'Adaptive','G024R':'G024R (luôn rerank)'}
for a,k,t in((ax[0],'mean','Trung bình'),(ax[1],'p95','Phân vị 95')):
    for c,l in g.items():
        x=float(T[c][k]); y=one(stage='G',experiment=c,label=c,judge='Sonnet',kind='level',split='HELD_OUT_POOLED')[0]; a.plot(x,y,'o',ms=11,color=C[0],mec=SUR,mew=1.5); r=x>12; dy=.007 if c=='ADAPTIVE' and k=='p95' else 0
        a.annotate(f'{l}\n{vn(x,2)} s',(x,y),xytext=(-10 if r else 10,-14 if c=='ADAPTIVE' and k=='p95' else (12 if c=='G024R' and k=='p95' else 0)),textcoords='offset points',ha='right' if r else 'left',va='center',fontsize=9)
    a.set_title(t,loc='left',fontsize=10.5); a.set_xlabel('Giây từ câu hỏi đến khi có prompt'); a.grid(color=GRID,lw=.8); a.tick_params(length=0); a.set_xlim(-.8,18); a.set_xticks([0,5,10,15]); a.set_ylim(.40,.52); a.yaxis.set_major_formatter(lambda x,_:vn(x,2))
ax[0].set_ylabel('GAS Sonnet, 66 câu giữ kín'); head(f,'Đánh đổi: Adaptive giảm thời gian trung bình, p95 gần như giữ nguyên','So với luôn rerank; đo trên CPU 8 vCPU, tuần tự. Không phải độ trễ end-to-end'); save(f,'FIG13_quality_latency',PROV+'Chênh GAS giữa ba cấu hình chưa được xác lập. Thời gian sinh câu trả lời không nằm trong số đo. Trục tung không bắt đầu từ 0.',left=.08,right=.97,wspace=.07)
# 14
R=L('data/rerank_utilisation.csv'); f,a=fig(9.5,3.6); v=[int(r['reranked'])/int(r['questions'])*100 for r in R]; a.barh(range(4),[100]*4,height=.42,color='#eef3f9'); a.barh(range(4),v,height=.42,color=C[0])
for i,r in enumerate(R): a.text(v[i]+1.2,i,f"{r['reranked']}/{r['questions']} câu ({vn(v[i],1)} %)",va='center',fontsize=9.5)
a.set_yticks(range(4),['Dev (ngoài fold)','Validation','Test','Gộp giữ kín']); a.invert_yaxis(); a.set_xlim(0,100); a.tick_params(length=0); a.set_xlabel('% câu được rerank; nền nhạt là luôn rerank (100 %)'); head(f,'Adaptive rerank khoảng một phần năm số câu','Tỷ lệ câu được chính sách chuyển sang rerank'); save(f,'FIG14_rerank_utilisation','Chính sách cuối khi học lại trên 73 câu Dev: 15/73 (20,5 %). Tỷ lệ trên dữ liệu khác không được bảo đảm. Nguồn: F1_REPORT.md, FINAL_RESULT.json.',left=.17,right=.96)
# 15
R=L('data/judge_reliability.csv'); f,a=fig(10.5,5); vm={'Sonnet vs Sol, claim correct (Stage C)':'Sonnet và Sol, claim đúng hay không (C)','Sonnet vs Luna, same GAS (Stage F1)':'Sonnet và Luna, cùng GAS (F1)','Sonnet vs Luna median, same GAS (Stage G)':'Sonnet và Luna trung vị, cùng GAS (G)','Sonnet repeat (Stage E)':'Sonnet chấm lại (E)','Sol repeat (Stage E)':'Sol chấm lại (E)','Sonnet repeat (Stage F1)':'Sonnet chấm lại (F1)','Luna repeat, one pass (Stage F1)':'Luna chấm lại, một lượt (F1)','Sonnet repeat (Stage G)':'Sonnet chấm lại (G)','Luna median repeat (Stage G)':'Luna trung vị chấm lại (G)','Luna three passes all equal (Stage G)':'Luna, ba lượt trùng nhau (G)'}
for i,r in enumerate(R):
    v=float(r['equal_pct']); k=r['type']=='repeat'; a.barh(i,v,height=.5,color=C[k],label={0:'Đồng thuận giữa hai judge',1:'Lặp lại của cùng judge'}[int(k)] if i in(0,3) else None); a.text(v+1,i,f"{vn(v,1)} % (n={r['n']})",va='center',fontsize=9)
a.set_yticks(range(len(R)),[vm[r['measure']] for r in R]); a.invert_yaxis(); a.set_xlim(0,115); a.set_xticks([0,25,50,75,100]); a.tick_params(length=0); a.grid(axis='x',color=GRID,lw=.8); a.set_xlabel('% trùng'); a.legend(ncol=2,frameon=False,loc='lower right',bbox_to_anchor=(1,1),fontsize=9)
head(f,'Đồng thuận và độ lặp của judge','Mẫu và đơn vị đo khác nhau giữa các dòng, không so trực tiếp'); save(f,'FIG15_judge_reliability','Mọi judge đều là LLM; đồng thuận không chứng minh đúng theo người. Chưa có human audit. Luna thay Sol từ F1, không gộp điểm hai judge.',left=.31,right=.97,extra=.15)
# 16
R=L('data/research_cost.csv'); K={}
for r in R: s='B' if r['stage'].startswith('B') else ('F' if r['stage'][0]=='F' else r['stage'][0]); K[s]=K.get(s,0)+float(r['usd'])
f,a=fig(9.5,4); a.barh(range(len(K)),list(K.values()),height=.5,color=C[0])
for i,v in enumerate(K.values()): a.text(v+.06,i,vn(v,2),va='center',fontsize=9.5)
a.set_yticks(range(len(K)),[f'Stage {k}' for k in K]); a.invert_yaxis(); a.set_xlim(0,5.3); a.tick_params(length=0); a.grid(axis='x',color=GRID,lw=.8); a.xaxis.set_major_formatter(lambda x,_:vn(x,0)); a.set_xlabel('USD, ước tính theo giá niêm yết')
head(f,f'Chi phí cloud của nghiên cứu: khoảng {vn(sum(K.values()),2)} USD','Theo Stage; Stage A là cận trên theo giây chạy'); save(f,'FIG16_research_cost','Không phải hóa đơn. Không gồm hạn mức gói Claude và ChatGPT dùng để chấm (0 USD phí API). Nguồn: các sổ chi phí từng Stage.',left=.1,right=.97)
print('total',sum(K.values()),K)
