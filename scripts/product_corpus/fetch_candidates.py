"""Fetch candidate notices + linked documents (public GET). RAW bytes are immutable, keyed by SHA-256."""
import json,re,hashlib,html
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
from pathlib import Path
from urllib.parse import urljoin,urlsplit,quote
import urllib.request,urllib.error
from lxml import html as LH
R=Path(__file__).resolve().parent.parent; (R/'raw').mkdir(exist_ok=True)
B='https://hust.edu.vn/vi/hop-tac-doi-ngoai/tin-tuc-hoc-bong/'
N={
'SIT':B+'thong-bao-tuyen-ung-vien-hoc-bong-thac-si-sit-asia-scholarship-2027-tai-nhat-ban-653470.html',
'FULBRIGHT':B+'thong-bao-cac-chuong-trinh-hoc-bong-fulbright-nam-hoc-2028-2029-va-cac-chuong-trinh-trao-doi-ho-tro-giao-duc-cua-chinh-phu-hoa-ky-653469.html',
'PIONEER':B+'hoc-bong-toan-phan-pioneer-scholarship-programme-tai-university-of-oxford-vuong-quoc-anh-653468.html',
'PIONEER_FAMI':'https://fami.hust.edu.vn/thong-bao-sinh-vien/thong-tin-hoc-bong-pioneer-scholarship-programme-university-of-oxford/',
'AGH':B+'thong-bao-dang-ky-tham-gia-khoa-hoc-quoc-te-modern-trenchless-technologies-tai-ba-lan-nam-2027-653467.html',
'CCU':B+'thong-bao-chuong-trinh-thuc-tap-nghien-cuu-quoc-te-nam-2027-tai-dai-hoc-quoc-lap-trung-chinh-dai-loan-653466.html',
'CCU_SMSE':'https://smse.hust.edu.vn/vi/tuyen-dung-hoc-bong/co-hoi-hoc-bong/thong-bao-cac-chuong-trinh-thuc-tap-quoc-te-va-thac-si-tai-national-chung-cheng-university-dai-loan-nam-2027-75.html',
'NCKU':'https://hust.edu.vn/en/cooperation/scholarship/phd-opportunities-in-ai-and-robotics-at-national-cheng-kung-university-ncku-taiwan-fall-2027-651449.html',
'FSL':'https://hust.edu.vn/en/cooperation/scholarship/invitation-to-participate-in-the-future-sustainability-leaders-program-2027-651450.html',
'SEM_WARN':'https://sem.hust.edu.vn/canh-bao-gia-mao-van-ban-thong-tin-ve-cac-hoc-bong-va-chuong-trinh-chuyen-tiep-quoc-te.sem'}
def get(u):
    try:
        rq=urllib.request.Request(quote(u,safe=':/?&=%#+,;@()~'),headers={'User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64)','Accept':'*/*'})
        with urllib.request.urlopen(rq,timeout=45) as r: return r.status,r.geturl(),r.headers.get_content_type(),r.read(25_000_000)
    except urllib.error.HTTPError as x: return x.code,u,'',b''
    except Exception as x: return 0,u,type(x).__name__,b''
def keep(k,u,t,parent=None):
    s,f,m,b=get(u); r=dict(key=k,kind=t,url=u,final_url=f,status=s,mime=m,bytes=len(b),sha256=hashlib.sha256(b).hexdigest() if b else None,fetched_at=datetime.now(timezone.utc).isoformat(),parent=parent)
    if b:
        e={'application/pdf':'pdf','text/html':'html'}.get(m) or (urlsplit(f).path.rsplit('.',1)[-1][:5] if '.' in urlsplit(f).path[-6:] else 'bin')
        p=R/'raw'/f"{r['sha256']}.{e}"; p.write_bytes(b); r['path']=str(p.relative_to(R)).replace('\\','/')
    return r,b
def body(b):
    d=LH.document_fromstring(b,parser=LH.HTMLParser(encoding='utf-8'))
    for x in ["//*[@id='news-bodyhtml']","//article","//*[contains(@class,'entry-content')]","//main"]:
        e=d.xpath(x)
        if e: return d,e[0]
    return d,d.body
if __name__!="__main__": N={}
with ThreadPoolExecutor(8) as ex: got=dict(zip(N,ex.map(lambda i:keep(i[0],i[1],'notice'),N.items())))
rows=[];att=[]
for k,(r,b) in got.items():
    if b:
        d,e=body(b); r['published_meta']=(d.xpath("//meta[@property='article:published_time']/@content") or [''])[0]; r['modified_meta']=(d.xpath("//meta[@property='article:modified_time']/@content") or [''])[0]
        r['title']=' '.join((d.xpath('//h1//text()') and ''.join(d.xpath('(//h1)[1]//text()')) or d.findtext('.//title') or '').split())
        L=[]
        for a in d.xpath("//a[@href]|//iframe[@src]"):
            h=urljoin(r['final_url'],a.get('href') or a.get('src')); inside=e in a.iterancestors()
            if (inside or re.search(r'\.(pdf|docx?|xlsx?|pptx?)($|\?)',h,re.I)) and h.startswith('http'): L.append((h,' '.join(a.text_content().split())[:80]))
        r['links']=list(dict.fromkeys(L))
        for h,t in r['links']:
            if re.search(r'\.(pdf|docx?|xlsx?|pptx?)($|\?)',h,re.I) and 'hust.edu.vn' in h or 'drive.google.com/file' in h: att.append((k,h,r['url']))
    rows.append(r)
with ThreadPoolExecutor(8) as ex: rows+= [x[0] for x in ex.map(lambda a:keep(a[0],a[1],'attachment',a[2]),dict.fromkeys(att))]
if __name__=="__main__": (R/'survey/FETCH_CANDIDATES.json').write_text(json.dumps(rows,ensure_ascii=False,indent=1),encoding='utf8')
if __name__=='__main__':
    for r in rows:
        print('#####',r['key'],r['kind'],r['status'],r['mime'],r['bytes'],r.get('published_meta'),r.get('modified_meta'),r.get('title','')[:120], r['url'][-90:] if r['kind']=='attachment' else '')
        for h,t in r.get('links',[]): print('    ->',t[:60],h[:170])
