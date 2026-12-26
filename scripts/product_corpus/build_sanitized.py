"""Build the sanitized documents of the refresh candidate + parse/privacy QA records."""
import json,re,hashlib,sys; sys.path.insert(0,'scripts')
from pathlib import Path
from parse_lib import html_blocks,pdf_blocks,mask,clean
R=Path('.'); rows=json.load(open('survey/FETCH_CANDIDATES.json',encoding='utf8'))
def title_locator(raw):
    from lxml import html
    d=html.document_fromstring(raw,parser=html.HTMLParser(encoding='utf-8')); return d.getroottree().getpath(d.xpath("//meta[@property='og:title']")[0])+'/@content'
NB="//*[@id='news-bodyhtml']"
# id, programme, cycle, survey key, url fragment, root xpath/None(pdf), title override
SPEC=[('HUST-043','HUST-043','HUST-043','SIT','653470',NB),('DOC-028','HUST-043','HUST-043','SIT','application_guidelines.pdf',None),
('HUST-044','HUST-044','HUST-044','FULBRIGHT','653469',NB),('HUST-045','HUST-045','HUST-045','PIONEER','653468',NB),
('HUST-046','HUST-046','HUST-046','AGH','653467',NB),
('HUST-047','HUST-047','HUST-047','CCU','653466',NB),('DOC-029','HUST-047','HUST-047','CCU','research-topics_20261006.pdf',None),
('HUST-048','HUST-048','HUST-048','NCKU','651449',NB),('DOC-030','HUST-048','HUST-048','NCKU','2027_fall.pdf',None),
('HUST-049','HUST-013','HUST-049','CCU_SMSE','nam-2027-75',NB),
('HUST-050','HUST-050','HUST-050','DAAD','653461',NB),('DOC-031','HUST-051','HUST-051','TOKYO_SUMMER','2aotule_cfa_program_outline_2027.pdf',None),('HUST-053','HUST-053','HUST-053','SNU','653465',NB)]
EDITION={'HUST-043':'Thông báo HUST 21/12/2026 — SIT Asia Scholarship 2027','DOC-028':'SIT Asia Scholarship Application Guidelines — 2027 Fall','HUST-044':'Thông báo HUST 16/12/2026 — Fulbright 2028–2029','HUST-045':'Thông báo HUST 26/11/2026 — Pioneer Scholarship, University of Oxford','HUST-046':'Thông báo HUST 21/11/2026 — Modern Trenchless Technologies 2027','HUST-047':'Thông báo HUST 17/11/2026 — CCU International Internship 2027','DOC-029':'2027 CCU/CoE International Internship Program — Research Topics (06/10/2026)','HUST-048':'Thông báo HUST 20/11/2026 — NCKU NRSL PhD Fall 2027','DOC-030':'PhD Position Announcement — NRSL, NCKU, 2027 Fall','HUST-049':'Thông báo Trường Vật liệu 27/11/2026 — CCU TEEP 2027 và INTENSE Fall 2027','HUST-050':'Thông báo HUST 22/10/2026 — DAAD: học bổng cho người Đức và tài trợ dự án hợp tác','HUST-053':'Thông báo HUST 11/11/2026 — học bổng Đại học Quốc gia Seoul, kỳ Thu 2027','DOC-031':'AOTULE Summer Program — Call for Applications 2027 (Institute of Science Tokyo)'}
TITLES={'DOC-031':'AOTULE Summer Program — Call for Applications, 1 June – 31 August 2027 (Institute of Science Tokyo)','DOC-028':'SIT Asia Scholarship — Application Guidelines (Additional Applications), 2027 Fall Enrollment','DOC-029':'2027 CCU/CoE International Internship Program — Research Topics','DOC-030':'PhD Positions in AI Robotics at NRSL, NCKU, Taiwan (2027 Fall)'}
# names shown without an honorific (contact lines, mentor cells): found by reading every block; matched literally
NAMES=json.loads((R/'scripts/person_names.json').read_text(encoding='utf8')) if (R/'scripts/person_names.json').exists() else {}
out=R/'sanitized'; out.mkdir(exist_ok=True); qa=[]
for sid,pid,cyc,key,frag,root in SPEC:
    r=[x for x in rows if x['key']==key and x['url'].replace('.html','').endswith(frag)or x['key']==key and frag in x['url']][0]
    raw=Path(r['path']).read_bytes(); assert hashlib.sha256(raw).hexdigest()==r['sha256']
    if root: bl,full=html_blocks(raw,root); prof='PUBLISHER_DOM_XPATH'; pages=None
    else:
        bl,ptxt=pdf_blocks(r['path'],{2:[(300,760,188)],3:[(235,640,242)]} if sid=='DOC-029' else {}); full=' '.join(ptxt); prof='PDF_PHYSICAL_PAGES_TEXT_AND_PAGE_LOCAL_TABLES'; pages=len(ptxt)
    title=clean(TITLES.get(sid) or r['title'].split(' - ')[0] if sid in TITLES else r['title'])
    if root: bl=[{'kind':'h1','text':title,'locator':title_locator(raw)}]+bl
    norm=lambda s:re.sub(r'\s|\|','',s)
    joined=norm(''.join(b['text'] for b in (bl[1:] if root else bl))); src=norm(full)
    from collections import Counter
    a,b=Counter(joined),Counter(src); miss=sum((b-a).values()); extra=sum((a-b).values())
    tot=Counter(); ex=[re.escape(n) for n in NAMES.get(sid,[])]
    for x in bl:
        if x.get('cells'):
            for c in x['cells']:
                c['text'],k=mask(c['text'],ex); tot.update(k)
            x['text']=' | '.join(c['text'] for c in x['cells'] if c['text'])
        else: x['text'],k=mask(x['text'],ex); tot.update(k)
    doc={'source_id':sid,'raw_sha256':r['sha256'],'generation':'product-refresh-20261224','edition':EDITION[sid],'profile':prof,'title':title,'admission':'PENDING','human_privacy':'PENDING','blocks':bl}
    data=json.dumps(doc,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode(); (out/f'{sid}.json').write_bytes(data)
    qa.append(dict(source_id=sid,programme=pid,cycle=cyc,url=r['url'],published=(r.get('published_meta') or '')[:10] or None,fetched_at=r['fetched_at'],mime=r['mime'],raw_sha256=r['sha256'],raw_bytes=r['bytes'],pages=pages,sanitized_sha256=hashlib.sha256(data).hexdigest(),bytes=len(data),profile=prof,edition=doc['edition'],title=title,blocks=len(bl),tables_rows=sum(x['kind']=='tr' for x in bl),source_chars=len(src),chars_missing=miss,chars_extra=extra,masked=dict(tot)))
    print(sid,len(bl),'src',len(src),'miss',miss,'extra',extra,dict(tot))
(R/'survey/SANITIZED_BUILD.json').write_text(json.dumps(qa,ensure_ascii=False,indent=1),encoding='utf8')

from parse_lib import SEEN,CAP
names=sorted({' '.join(n) for x in SEEN for n in [re.sub(r"^(?:(?:Asst|Assoc|Associate|Assistant|Distinguished|Chair|Prof(?:essor)?|Dr|Mr|Ms|Mrs|Miss|PGS|GS|TS|ThS|KS|TSKH|[Tt]hầy|[Cc]ô|Ông|Bà|ông|bà|Anh|Chị)\\.?\\s*)+","",x).split()] if n})
(R/'local_test').mkdir(exist_ok=True); (R/'local_test/masked_names.json').write_text(json.dumps(names,ensure_ascii=False),encoding='utf8'); print(len(names),'names kept locally for the check')
